import csv
from datetime import date, datetime, time, timedelta
from html.parser import HTMLParser
import io
import re
from sqlalchemy import and_, func, or_, text
from sqlalchemy.orm import Session

from app.features.schedules.models import Reservation
from app.features.schedules.schemas import normalize_subject_code
from app.features.users.models import RequestStatus, User, UserRole


class _HTMLTableParser(HTMLParser):
    """Extracts rows from HTML tables (including EVSU portal saves and HTML-disguised .xls exports)."""

    def __init__(self):
        super().__init__()
        self.in_row = False
        self.in_cell = False
        self.rows: list[list[str]] = []
        self.current_row: list[str] = []
        self.current_cell: list[str] = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "tr":
            self.in_row = True
            self.current_row = []
        elif t in ("td", "th") and self.in_row:
            self.in_cell = True
            self.current_cell = []

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("td", "th") and self.in_cell:
            self.in_cell = False
            cell_text = re.sub(r"\s+", " ", "".join(self.current_cell)).strip()
            self.current_row.append(cell_text)
        elif t == "tr" and self.in_row:
            self.in_row = False
            if any(c.strip() for c in self.current_row):
                self.rows.append(self.current_row)

    def handle_data(self, data):
        if self.in_cell:
            self.current_cell.append(data)


def _normalize_header(text_val: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text_val or "").strip().lower())


def parse_evsu_days(raw_days: str) -> list[int]:
    """Converts EVSU day strings into Python weekday integers (Mon=0 .. Sun=6)."""
    cleaned = re.sub(r"[^A-Z/,&\s-]", "", (raw_days or "").upper()).strip()
    if not cleaned:
        return []

    day_map = {
        "MONDAY": 0, "MON": 0, "M": 0,
        "TUESDAY": 1, "TUES": 1, "TUE": 1, "T": 1,
        "WEDNESDAY": 2, "WED": 2, "W": 2,
        "THURSDAY": 3, "THURS": 3, "THUR": 3, "THU": 3, "TH": 3,
        "FRIDAY": 4, "FRI": 4, "F": 4,
        "SATURDAY": 5, "SAT": 5, "S": 5,
        "SUNDAY": 6, "SUN": 6,
    }

    result: list[int] = []
    parts = [p.strip() for p in re.split(r"[/,&\s-]+", cleaned) if p.strip()]

    for part in parts:
        if part in day_map:
            if day_map[part] not in result:
                result.append(day_map[part])
            continue

        idx = 0
        while idx < len(part):
            matched = False
            for token in (
                "THURS", "THUR", "TUES", "MON", "TUE", "WED",
                "THU", "FRI", "SAT", "SUN", "TH", "M", "T", "W", "F", "S",
            ):
                if part.startswith(token, idx):
                    wd = day_map[token]
                    if wd not in result:
                        result.append(wd)
                    idx += len(token)
                    matched = True
                    break
            if not matched:
                idx += 1

    return sorted(result)


def _parse_single_evsu_time(raw_token: str) -> time | None:
    """Parses time tokens like '7:00 AM', '10AM', '12NN', '12:30PM', '13:00'."""
    token = re.sub(r"\s+", "", (raw_token or "").upper()).replace(".", "")
    if not token:
        return None

    if token in ("12NN", "12:00NN", "NN"):
        return time(12, 0)
    if token in ("12MN", "12:00MN", "MN"):
        return time(0, 0)

    match = re.match(r"^(\d{1,2})(?::(\d{2}))?(AM|PM|NN|MN)?$", token)
    if not match:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3)

    if meridiem == "NN":
        hour = 12
    elif meridiem == "MN":
        hour = 0
    elif meridiem == "PM":
        if hour != 12:
            hour += 12
    elif meridiem == "AM":
        if hour == 12:
            hour = 0

    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return time(hour, minute)


def parse_evsu_time_range(raw_time: str) -> tuple[time, time] | None:
    """Parses time ranges like '10AM-12NN' or '7:30AM-9:30AM'."""
    cleaned = (raw_time or "").strip().replace("–", "-").replace("—", "-")
    if "-" not in cleaned:
        return None
    left, right = cleaned.split("-", 1)
    start_t = _parse_single_evsu_time(left)
    end_t = _parse_single_evsu_time(right)
    if not start_t or not end_t or end_t <= start_t:
        return None
    return start_t, end_t


def _minutes_to_time(total_mins: int) -> time:
    total_mins = max(0, min(23 * 60 + 59, total_mins))
    return time(total_mins // 60, total_mins % 60)


def _normalize_evsu_class_mins(s_mins: int, e_mins: int) -> tuple[int, int]:
    """
    Ensures afternoon classes never start inside the 12:01 PM - 12:59 PM lunch window
    due to PDF/DOCX cell-border rounding; snaps 12:01 PM..12:59 PM starts to 1:00 PM (780).
    """
    if 12 * 60 < s_mins < 13 * 60:
        s_mins = 13 * 60
    if e_mins <= s_mins:
        e_mins = s_mins + 60
    return s_mins, e_mins


def _clean_utilization_room_name(raw_line: str) -> str:
    """Preserves the exact room title from the Dept. Head Rooms Utilization file."""
    cleaned = re.split(r"\bbuilding\s*:", raw_line or "", maxsplit=1, flags=re.IGNORECASE)[0]
    cleaned = re.sub(r"[–—]", "-", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


_SUBJECT_CODE_RE = re.compile(
    r"^[A-Z]{2,}(?:\s+[A-Z]{2,})*\s*-?\s*\d{1,4}[A-Z]?$",
    flags=re.IGNORECASE,
)

_SECTION_RE = re.compile(
    r"^(?:(?:BSIT|BSIS|BSCS|SEC(?:TION)?\.?)\s*)?[1-5]\s*[-–—]\s*[A-Z0-9]{1,3}$",
    flags=re.IGNORECASE,
)


def _classify_cell_role(raw_text: str) -> str:
    """
    Classifies a timetable line inside a colored box as 'subject', 'section', or 'instructor'.
- Subject Code: IT 133, IT 253, IT 313, CCNA 313, NET 01, GEN EL 003
- Section: 1-A, 2 - D, 3 - A, 3 - B, 3 - C
- Instructor: J. Condes, S. Arcenal, E. Bertulfo, F. Aseo
    """
    txt = re.sub(r"\s+", " ", (raw_text or "").strip())
    if not txt:
        return "empty"
    if _SECTION_RE.match(txt) or re.match(r"^SEC(?:TION)?\.?\s*[A-Z0-9-]+$", txt, flags=re.IGNORECASE):
        return "section"
    if _SUBJECT_CODE_RE.match(txt):
        return "subject"
    return "instructor"


def _format_section_label(raw_sec: str) -> str:
    cleaned = re.sub(r"\s*[-–—]\s*", "-", (raw_sec or "").strip().upper())
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return ""
    if cleaned.lower().startswith("sec"):
        return cleaned.title()
    return f"Section {cleaned}"


def _clean_instructor_name(raw_prof: str) -> str:
    prof = re.sub(r"\s+", " ", (raw_prof or "").strip())
    prof = re.sub(r"^[A-Z]\s+([A-Z]\.\s*.+)$", r"\1", prof)
    prof = re.sub(r"^([A-Z])([A-Z]\.\s*.+)$", r"\2", prof)
    return prof.strip()


def _parse_lines_into_class_tuple(lines: list[str]) -> tuple[str, str, str]:
    """
    Given the visual lines inside a colored schedule box (e.g. ['IT 253', '2 - D', 'S. Arcenal']),
    returns (subject_code, section_label, prof_name).
    """
    expanded: list[str] = []
    for raw_ln in lines:
        ln = re.sub(r"\s+", " ", (raw_ln or "").strip())
        if not ln:
            continue
        if len(ln) == 1 and ln.isalpha() and expanded:
            continue
        expanded.append(ln)

    if len(expanded) == 1:
        parts = [p.strip() for p in re.split(r"\s*[-–—]\s*", expanded[0]) if p.strip()]
        if len(parts) >= 3 and _classify_cell_role(parts[0]) == "subject":
            expanded = [parts[0], parts[1], " ".join(parts[2:])]
        elif len(parts) == 2 and _classify_cell_role(parts[0]) == "subject":
            expanded = [parts[0], parts[1]]

    subj_raw = ""
    sec_raw = ""
    prof_raw = ""

    for idx, piece in enumerate(expanded):
        role = _classify_cell_role(piece)
        if idx == 0 and role == "subject":
            subj_raw = piece
        elif role == "section" and not sec_raw:
            sec_raw = piece
        elif role == "subject" and not subj_raw:
            subj_raw = piece
        else:
            prof_raw = f"{prof_raw} {piece}".strip() if prof_raw else piece

    if not subj_raw and expanded:
        subj_raw = expanded[0]

    if not sec_raw and prof_raw:
        sec_prefix = re.match(r"^([A-Z])([A-Z]\.\s*.+)$", prof_raw)
        if sec_prefix:
            sec_raw = f"Sec. {sec_prefix.group(1)}"
            prof_raw = sec_prefix.group(2).strip()

    subj_code = normalize_subject_code(subj_raw)
    section_label = _format_section_label(sec_raw) if sec_raw else ""
    prof_name = _clean_instructor_name(prof_raw)
    return subj_code, section_label, prof_name


def _compute_per_hour_row_bounds(row_time_tokens: list[tuple[int, time | None]]) -> dict[int, tuple[int, int]]:
    """
    Computes exact (start_mins, end_mins) for every table row by grouping rows
    under each hour label in the Time/Day column.
    """
    if not row_time_tokens:
        return {}

    groups: list[dict] = []
    for r_idx, parsed_t in row_time_tokens:
        if parsed_t is not None or not groups:
            base_mins = (parsed_t.hour * 60 + parsed_t.minute) if parsed_t is not None else (7 * 60)
            groups.append({"base_mins": base_mins, "rows": [r_idx]})
        else:
            groups[-1]["rows"].append(r_idx)

    bounds: dict[int, tuple[int, int]] = {}
    for g_idx, grp in enumerate(groups):
        start_m = grp["base_mins"]
        r_list = grp["rows"]
        if g_idx + 1 < len(groups):
            next_m = groups[g_idx + 1]["base_mins"]
            span_m = max(15, next_m - start_m)
        else:
            span_m = 0 if len(r_list) == 1 else 60

        n = len(r_list)
        for i, r_idx in enumerate(r_list):
            if span_m == 0:
                bounds[r_idx] = (start_m, start_m)
            else:
                s_i = start_m + round(i * span_m / n)
                e_i = start_m + round((i + 1) * span_m / n)
                bounds[r_idx] = (s_i, max(s_i + 15, e_i))

    return bounds


def _group_column_blocks_into_entries(
    raw_blocks: list[dict],
    weekday_int: int,
    room_name: str,
    building_name: str,
) -> list[dict]:
    """
    Combines stacked sub-cells inside a class schedule box into a single
    unified schedule entry (Subject Code | Section | Instructor).
    """
    if not raw_blocks:
        return []

    raw_blocks.sort(key=lambda b: b["s_mins"])
    entries: list[dict] = []
    idx = 0
    total = len(raw_blocks)

    while idx < total:
        blk = raw_blocks[idx]
        collected_lines = [ln for ln in blk["text"].splitlines() if ln.strip()]
        s_mins = blk["s_mins"]
        e_mins = blk["e_mins"]

        subj_code, section_label, prof_name = _parse_lines_into_class_tuple(collected_lines)

        while (not section_label or not prof_name) and idx + 1 < total:
            nxt = raw_blocks[idx + 1]
            if nxt["s_mins"] > e_mins + 5:
                break
            nxt_lines = [ln.strip() for ln in nxt["text"].splitlines() if ln.strip()]
            if not nxt_lines:
                idx += 1
                continue
            if _classify_cell_role(nxt_lines[0]) == "subject":
                break

            collected_lines.extend(nxt_lines)
            e_mins = max(e_mins, nxt["e_mins"])
            idx += 1
            subj_code, section_label, prof_name = _parse_lines_into_class_tuple(collected_lines)

        s_mins, e_mins = _normalize_evsu_class_mins(s_mins, e_mins)

        final_prof = prof_name or "EVSU Faculty"
        subject_label = section_label if section_label else subj_code

        entries.append(
            {
                "subject_code": subj_code,
                "subject_name": subject_label,
                "weekdays": [weekday_int],
                "start_time": _minutes_to_time(s_mins),
                "end_time": _minutes_to_time(e_mins),
                "room_name": room_name,
                "building": building_name,
                "prof_name": final_prof,
            }
        )
        idx += 1

    return entries


def _parse_rooms_utilization_docx(raw_bytes: bytes) -> list[dict]:
    """
    Parses the EVSU IT Department 'Rooms Utilization' .docx format where each room
    has a heading above a 7-day timetable grid (Time/Day | Sunday .. Saturday).
    """
    try:
        import docx
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise ValueError(
            "python-docx is required to read .docx files. Install it with: pip install python-docx"
        ) from exc

    doc = docx.Document(io.BytesIO(raw_bytes))
    entries: list[dict] = []
    recent_lines: list[str] = []
    table_counter = 0

    day_header_map = {
        "sunday": 6, "sun": 6,
        "monday": 0, "mon": 0,
        "tuesday": 1, "tue": 1, "tues": 1,
        "wednesday": 2, "wed": 2,
        "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
        "friday": 4, "fri": 4,
        "saturday": 5, "sat": 5,
    }

    for child in doc.element.body.iterchildren():
        tag_name = child.tag.rsplit("}", 1)[-1]
        if tag_name == "p":
            para = Paragraph(child, doc)
            txt = re.sub(r"\s+", " ", para.text or "").strip()
            if txt:
                recent_lines.append(txt)
                if len(recent_lines) > 10:
                    recent_lines.pop(0)
        elif tag_name == "tbl":
            tbl = Table(child, doc)
            if not tbl.rows or len(tbl.columns) < 6:
                continue

            header_cells = [re.sub(r"\s+", " ", c.text or "").strip().lower() for c in tbl.rows[0].cells]
            col_to_weekday: dict[int, int] = {}
            for c_idx, h_txt in enumerate(header_cells):
                norm_h = re.sub(r"[^a-z]", "", h_txt)
                if norm_h in day_header_map:
                    col_to_weekday[c_idx] = day_header_map[norm_h]

            if len(col_to_weekday) < 5:
                continue

            table_counter += 1
            room_name = f"Official Room {table_counter}"
            building_name = "EVSU Campus"

            for line in reversed(recent_lines):
                low = line.lower()
                if "building:" in low:
                    b_val = re.split(r"building\s*:", line, maxsplit=1, flags=re.IGNORECASE)[1].strip()
                    if b_val:
                        building_name = b_val
                if (
                    "information technology department" not in low
                    and "rooms utilization" not in low
                    and not low.startswith("s.y.")
                    and not low.startswith("prepared by")
                    and not low.startswith("building:")
                ):
                    candidate = _clean_utilization_room_name(line)
                    if candidate:
                        room_name = candidate
                        break

            row_time_tokens: list[tuple[int, time | None]] = []
            last_time_tc = None
            for r_idx in range(1, len(tbl.rows)):
                t_cell = tbl.rows[r_idx].cells[0]
                if t_cell._tc is not last_time_tc:
                    last_time_tc = t_cell._tc
                    parsed_t = _parse_single_evsu_time(t_cell.text or "")
                    row_time_tokens.append((r_idx, parsed_t))
                else:
                    row_time_tokens.append((r_idx, None))

            row_bounds = _compute_per_hour_row_bounds(row_time_tokens)

            seen_tcs: set = set()
            num_rows = len(tbl.rows)
            col_blocks: dict[int, list[dict]] = {wd: [] for wd in col_to_weekday.values()}

            for r_idx in range(1, num_rows):
                row_cells = tbl.rows[r_idx].cells
                for c_idx, weekday_int in col_to_weekday.items():
                    if c_idx >= len(row_cells):
                        continue
                    cell = row_cells[c_idx]
                    if cell._tc in seen_tcs:
                        continue
                    seen_tcs.add(cell._tc)

                    raw_lines = [
                        re.sub(r"\s+", " ", ln).strip()
                        for ln in (cell.text or "").splitlines()
                        if ln.strip()
                    ]
                    cell_text = "\n".join(raw_lines)
                    if not cell_text:
                        continue

                    end_r_idx = r_idx
                    for next_r in range(r_idx + 1, num_rows):
                        if c_idx < len(tbl.rows[next_r].cells) and tbl.rows[next_r].cells[c_idx]._tc is cell._tc:
                            end_r_idx = next_r
                        else:
                            break

                    s_mins = row_bounds[r_idx][0]
                    e_mins = row_bounds[end_r_idx][1]
                    if e_mins <= s_mins:
                        e_mins = s_mins + 30

                    col_blocks[weekday_int].append(
                        {"s_mins": s_mins, "e_mins": e_mins, "text": cell_text}
                    )

            for weekday_int, blocks in col_blocks.items():
                entries.extend(
                    _group_column_blocks_into_entries(blocks, weekday_int, room_name, building_name)
                )

            recent_lines.clear()

    return entries


def _rect_color_key(rect: dict) -> tuple | None:
    """Returns a normalized color key if the PDF shape is a colored schedule box."""
    fill = rect.get("non_stroking_color")
    if fill is None:
        return None

    if isinstance(fill, (int, float)):
        v = round(float(fill), 2)
        return (v,) if 0.22 < v < 0.92 else None

    if isinstance(fill, (list, tuple)):
        vals = tuple(round(float(x), 2) for x in fill)
        if len(vals) == 1:
            return vals if 0.22 < vals[0] < 0.92 else None
        if len(vals) == 3:
            r, g, b = vals
            if r > 0.92 and g > 0.92 and b > 0.92:
                return None
            if r < 0.22 and g < 0.22 and b < 0.22:
                return None
            return vals
        if len(vals) == 4:
            c, m, y, k = vals
            if c < 0.05 and m < 0.05 and y < 0.05 and k < 0.08:
                return None
            if k > 0.78:
                return None
            return vals

    return None


def _is_colored_schedule_box(shape: dict, header_bottom: float) -> bool:
    """Returns True if a PDF vector rect/curve is a colored class schedule box."""
    w = shape["x1"] - shape["x0"]
    h = shape["bottom"] - shape["top"]
    if w < 30 or h < 12:
        return False
    if shape["top"] < header_bottom - 2:
        return False
    return _rect_color_key(shape) is not None


def _extract_box_text_lines(words: list[dict], box: dict) -> list[str]:
    """Extracts visual lines of text strictly inside the given colored box."""
    box_words = [
        w for w in words
        if (box["x0"] - 1.5) <= ((w["x0"] + w["x1"]) / 2.0) <= (box["x1"] + 1.5)
        and (box["top"] - 1.5) <= ((w["top"] + w["bottom"]) / 2.0) <= (box["bottom"] + 1.5)
    ]
    if not box_words:
        return []

    box_words.sort(key=lambda w: (w["top"], w["x0"]))
    text_lines: list[str] = []
    cur_y = None
    cur_tokens: list[str] = []
    for w in box_words:
        if cur_y is None or abs(w["top"] - cur_y) <= 3.5:
            if cur_y is None:
                cur_y = w["top"]
            cur_tokens.append(w["text"])
        else:
            text_lines.append(" ".join(cur_tokens))
            cur_y = w["top"]
            cur_tokens = [w["text"]]
    if cur_tokens:
        text_lines.append(" ".join(cur_tokens))
    return text_lines


def _consolidate_column_colored_boxes(boxes: list[dict], words: list[dict]) -> list[dict]:
    """
    Within a single weekday column:
1. Merges stacked sub-cells of the same colored box (when the lower sub-cell has no
       Subject Code of its own, e.g., Section or Instructor row).
2. Eliminates duplicate inner text-shading boxes that overlap with the outer colored
       cell box, keeping only the true outer colored schedule box.
    """
    if not boxes:
        return []

    for b in boxes:
        lines = _extract_box_text_lines(words, b)
        b["lines"] = lines
        b["has_subject"] = bool(lines and _classify_cell_role(lines[0]) == "subject")

    boxes.sort(key=lambda b: (b["top"], -(b["bottom"] - b["top"])))

    merged: list[dict] = []
    for b in boxes:
        if not merged:
            merged.append(dict(b))
            continue
        prev = merged[-1]
        same_color = b["color_key"] == prev["color_key"]
        touching = abs(b["top"] - prev["bottom"]) <= 3.0
        if same_color and touching and not b["has_subject"]:
            prev["x0"] = min(prev["x0"], b["x0"])
            prev["x1"] = max(prev["x1"], b["x1"])
            prev["bottom"] = max(prev["bottom"], b["bottom"])
            prev["lines"] = _extract_box_text_lines(words, prev)
            prev["has_subject"] = bool(prev["lines"] and _classify_cell_role(prev["lines"][0]) == "subject")
        else:
            merged.append(dict(b))

    consolidated: list[dict] = []
    for b in sorted(merged, key=lambda item: (item["top"], -(item["bottom"] - item["top"]))):
        if not consolidated:
            consolidated.append(dict(b))
            continue

        prev = consolidated[-1]
        overlap_top = max(prev["top"], b["top"])
        overlap_bot = min(prev["bottom"], b["bottom"])
        overlap_h = overlap_bot - overlap_top
        min_h = max(1.0, min(prev["bottom"] - prev["top"], b["bottom"] - b["top"]))

        if overlap_h > 0.25 * min_h:
            prev["x0"] = min(prev["x0"], b["x0"])
            prev["x1"] = max(prev["x1"], b["x1"])
            prev["top"] = min(prev["top"], b["top"])
            prev["bottom"] = max(prev["bottom"], b["bottom"])
            prev["lines"] = _extract_box_text_lines(words, prev)
            prev["has_subject"] = bool(prev["lines"] and _classify_cell_role(prev["lines"][0]) == "subject")
        else:
            consolidated.append(dict(b))

    return consolidated


def _parse_rooms_utilization_pdf_visual(page, page_idx: int) -> list[dict]:
    """
    Extracts class schedule entries directly from each colored box in the Rooms Utilization
    PDF timetable and maps its top/bottom edges to the Time/Day column.
    """
    day_header_map = {
        "sunday": 6, "sun": 6,
        "monday": 0, "mon": 0,
        "tuesday": 1, "tue": 1, "tues": 1,
        "wednesday": 2, "wed": 2,
        "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
        "friday": 4, "fri": 4,
        "saturday": 5, "sat": 5,
    }

    words = page.extract_words(keep_blank_chars=False, use_text_flow=False) or []
    if not words:
        return []

    day_words = []
    for w in words:
        norm = re.sub(r"[^a-z]", "", w["text"].lower())
        if norm in day_header_map:
            day_words.append({**w, "weekday": day_header_map[norm]})

    if len(day_words) < 5:
        return []

    best_band: list[dict] = []
    for dw in day_words:
        band = [other for other in day_words if abs(other["top"] - dw["top"]) <= 6]
        unique_wds = {b["weekday"] for b in band}
        if len(unique_wds) > len({b["weekday"] for b in best_band}):
            best_band = band

    if len({b["weekday"] for b in best_band}) < 5:
        return []

    best_band.sort(key=lambda w: w["x0"])
    day_cols: list[dict] = []
    seen_wds: set[int] = set()
    for b in best_band:
        if b["weekday"] not in seen_wds:
            seen_wds.add(b["weekday"])
            day_cols.append(
                {
                    "weekday": b["weekday"],
                    "cx": (b["x0"] + b["x1"]) / 2.0,
                    "x0": b["x0"],
                    "x1": b["x1"],
                    "top": b["top"],
                    "bottom": b["bottom"],
                }
            )

    header_top = min(d["top"] for d in day_cols)
    header_bottom = max(d["bottom"] for d in day_cols) + 3.0

    for i, col in enumerate(day_cols):
        if i == 0:
            col["col_x0"] = col["x0"] - 14.0
        else:
            col["col_x0"] = (day_cols[i - 1]["cx"] + col["cx"]) / 2.0

        if i == len(day_cols) - 1:
            col["col_x1"] = max(col["x1"] + 24.0, float(page.width) - 8.0)
        else:
            col["col_x1"] = (col["cx"] + day_cols[i + 1]["cx"]) / 2.0

    first_day_x0 = day_cols[0]["col_x0"]

    room_name = f"Official Room {page_idx}"
    building_name = "EVSU Campus"
    header_lines_by_y: list[tuple[float, str]] = []
    top_words = [w for w in words if w["bottom"] <= header_top - 2]
    top_words.sort(key=lambda w: (round(w["top"] / 4.0), w["x0"]))
    cur_line_y = None
    cur_line_tokens: list[str] = []
    for w in top_words:
        if cur_line_y is None or abs(w["top"] - cur_line_y) <= 4.0:
            if cur_line_y is None:
                cur_line_y = w["top"]
            cur_line_tokens.append(w["text"])
        else:
            header_lines_by_y.append((cur_line_y, " ".join(cur_line_tokens)))
            cur_line_y = w["top"]
            cur_line_tokens = [w["text"]]
    if cur_line_tokens and cur_line_y is not None:
        header_lines_by_y.append((cur_line_y, " ".join(cur_line_tokens)))

    for _, ln in header_lines_by_y:
        low = ln.lower()
        if "building:" in low:
            b_val = re.split(r"building\s*:", ln, maxsplit=1, flags=re.IGNORECASE)[1].strip()
            if b_val:
                building_name = b_val
        if (
            "information technology department" not in low
            and "rooms utilization" not in low
            and not low.startswith("s.y.")
            and not low.startswith("building:")
        ):
            candidate = _clean_utilization_room_name(ln)
            if candidate:
                room_name = candidate

    time_words = [
        w for w in words
        if w["top"] >= header_bottom - 2 and ((w["x0"] + w["x1"]) / 2.0) < first_day_x0
    ]
    time_words.sort(key=lambda w: (w["top"], w["x0"]))

    time_line_groups: list[dict] = []
    for w in time_words:
        if not time_line_groups or abs(w["top"] - time_line_groups[-1]["top"]) > 4.0:
            time_line_groups.append(
                {"top": w["top"], "bottom": w["bottom"], "tokens": [w["text"]]}
            )
        else:
            time_line_groups[-1]["bottom"] = max(time_line_groups[-1]["bottom"], w["bottom"])
            time_line_groups[-1]["tokens"].append(w["text"])

    hour_anchors: list[tuple[float, int]] = []
    for grp in time_line_groups:
        raw_lbl = " ".join(grp["tokens"])
        parsed_t = _parse_single_evsu_time(raw_lbl)
        if parsed_t is None:
            continue
        base_mins = parsed_t.hour * 60 + parsed_t.minute
        center_mins = base_mins + (30 if parsed_t.hour == 12 and parsed_t.minute == 0 else 15)
        y_center = float((grp["top"] + grp["bottom"]) / 2.0)

        if not hour_anchors or center_mins > hour_anchors[-1][1]:
            hour_anchors.append((y_center, center_mins))

    if len(hour_anchors) < 2:
        return []

    def _y_to_snapped_minutes(y_val: float) -> int:
        if y_val <= hour_anchors[0][0]:
            y0, m0 = hour_anchors[0]
            y1, m1 = hour_anchors[1]
            frac = (y_val - y0) / max(1.0, (y1 - y0))
            raw_m = m0 + frac * (m1 - m0)
        elif y_val >= hour_anchors[-1][0]:
            y0, m0 = hour_anchors[-2]
            y1, m1 = hour_anchors[-1]
            frac = (y_val - y1) / max(1.0, (y1 - y0))
            raw_m = m1 + frac * (m1 - m0)
        else:
            raw_m = float(hour_anchors[0][1])
            for idx_a in range(len(hour_anchors) - 1):
                y0, m0 = hour_anchors[idx_a]
                y1, m1 = hour_anchors[idx_a + 1]
                if y0 <= y_val <= y1:
                    frac = (y_val - y0) / max(1.0, (y1 - y0))
                    raw_m = m0 + frac * (m1 - m0)
                    break
        return int(round(raw_m / 15.0) * 15)

    candidate_shapes = (page.rects or []) + (page.curves or [])
    raw_colored_boxes = [
        s for s in candidate_shapes
        if _is_colored_schedule_box(s, header_bottom)
    ]
    if not raw_colored_boxes:
        return []

    boxes_by_weekday: dict[int, list[dict]] = {c["weekday"]: [] for c in day_cols}
    for s in raw_colored_boxes:
        scx = (s["x0"] + s["x1"]) / 2.0
        for col in day_cols:
            if col["col_x0"] <= scx <= col["col_x1"]:
                boxes_by_weekday[col["weekday"]].append(
                    {
                        "x0": float(s["x0"]),
                        "x1": float(s["x1"]),
                        "top": float(s["top"]),
                        "bottom": float(s["bottom"]),
                        "color_key": _rect_color_key(s),
                    }
                )
                break

    entries: list[dict] = []
    for weekday_int, raw_list in boxes_by_weekday.items():
        if not raw_list:
            continue

        final_boxes = _consolidate_column_colored_boxes(raw_list, words)
        for box in final_boxes:
            text_lines = box.get("lines") or _extract_box_text_lines(words, box)
            if not text_lines:
                continue

            subj_code, section_label, prof_name = _parse_lines_into_class_tuple(text_lines)
            if not subj_code:
                continue

            s_mins = _y_to_snapped_minutes(box["top"])
            e_mins = _y_to_snapped_minutes(box["bottom"])
            s_mins, e_mins = _normalize_evsu_class_mins(s_mins, e_mins)

            entries.append(
                {
                    "subject_code": subj_code,
                    "subject_name": section_label if section_label else subj_code,
                    "weekdays": [weekday_int],
                    "start_time": _minutes_to_time(s_mins),
                    "end_time": _minutes_to_time(e_mins),
                    "room_name": room_name,
                    "building": building_name,
                    "prof_name": prof_name or "EVSU Faculty",
                }
            )

    return entries


def _parse_rooms_utilization_pdf(raw_bytes: bytes) -> list[dict]:
    """
    Parses the EVSU IT Department 'Rooms Utilization' format when exported as a .pdf.
    Uses colored box + Time/Day geometry first, falling back to table grid extraction.
    """
    try:
        import pdfplumber
    except ImportError:
        return []

    entries: list[dict] = []
    day_header_map = {
        "sunday": 6, "sun": 6,
        "monday": 0, "mon": 0,
        "tuesday": 1, "tue": 1, "tues": 1,
        "wednesday": 2, "wed": 2,
        "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
        "friday": 4, "fri": 4,
        "saturday": 5, "sat": 5,
    }

    with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
        for page_idx, page in enumerate(pdf.pages, start=1):
            visual_entries = _parse_rooms_utilization_pdf_visual(page, page_idx)
            if visual_entries:
                entries.extend(visual_entries)
                continue

            tables = page.extract_tables() or []
            if not tables:
                continue

            page_lines = [
                re.sub(r"\s+", " ", ln).strip()
                for ln in (page.extract_text() or "").splitlines()
                if ln.strip()
            ]
            room_name = f"Official Room {page_idx}"
            building_name = "EVSU Campus"

            for ln in page_lines:
                low = ln.lower()
                if low.startswith("time/day") or "sunday" in low:
                    break
                if "building:" in low:
                    b_val = re.split(r"building\s*:", ln, maxsplit=1, flags=re.IGNORECASE)[1].strip()
                    if b_val:
                        building_name = b_val
                if (
                    "information technology department" not in low
                    and "rooms utilization" not in low
                    and not low.startswith("s.y.")
                    and not low.startswith("building:")
                ):
                    candidate = _clean_utilization_room_name(ln)
                    if candidate:
                        room_name = candidate

            for tbl in tables:
                if not tbl or len(tbl[0]) < 6:
                    continue
                col_to_weekday: dict[int, int] = {}
                for c_idx, h_txt in enumerate(tbl[0]):
                    norm_h = re.sub(r"[^a-z]", "", (h_txt or "").lower())
                    if norm_h in day_header_map:
                        col_to_weekday[c_idx] = day_header_map[norm_h]
                if len(col_to_weekday) < 5:
                    continue

                row_time_tokens: list[tuple[int, time | None]] = []
                for r_idx in range(1, len(tbl)):
                    raw_t = (tbl[r_idx][0] or "").strip()
                    parsed_t = _parse_single_evsu_time(raw_t) if raw_t else None
                    row_time_tokens.append((r_idx, parsed_t))

                row_bounds = _compute_per_hour_row_bounds(row_time_tokens)

                num_rows = len(tbl)
                col_blocks: dict[int, list[dict]] = {wd: [] for wd in col_to_weekday.values()}

                for r_idx in range(1, num_rows):
                    for c_idx, weekday_int in col_to_weekday.items():
                        if c_idx >= len(tbl[r_idx]):
                            continue
                        raw_val = tbl[r_idx][c_idx]
                        if raw_val is None or not raw_val.strip():
                            continue

                        raw_lines = [
                            re.sub(r"\s+", " ", ln).strip()
                            for ln in raw_val.splitlines()
                            if ln.strip()
                        ]
                        cell_text = "\n".join(raw_lines)
                        end_r_idx = r_idx
                        for next_r in range(r_idx + 1, num_rows):
                            if c_idx < len(tbl[next_r]) and tbl[next_r][c_idx] is None:
                                end_r_idx = next_r
                            else:
                                break

                        s_mins = row_bounds[r_idx][0]
                        e_mins = row_bounds[end_r_idx][1]
                        if e_mins <= s_mins:
                            e_mins = s_mins + 30

                        col_blocks[weekday_int].append(
                            {"s_mins": s_mins, "e_mins": e_mins, "text": cell_text}
                        )

                for weekday_int, blocks in col_blocks.items():
                    entries.extend(
                        _group_column_blocks_into_entries(blocks, weekday_int, room_name, building_name)
                    )

    return entries


def _extract_rows_from_file(filename: str, raw_bytes: bytes) -> list[list[str]]:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if ext in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError as exc:
            raise ValueError(
                "openpyxl is required to read .xlsx files. Install it with: pip install openpyxl"
            ) from exc

        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
        rows: list[list[str]] = []
        for sheet in wb.worksheets:
            for row in sheet.iter_rows(values_only=True):
                str_row = [str(cell).strip() if cell is not None else "" for cell in row]
                if any(str_row):
                    rows.append(str_row)
        return rows

    if ext == ".xls":
        head_sample = raw_bytes[:2048].lower()
        if b"<table" in head_sample or b"<html" in head_sample or b"<tr" in head_sample:
            parser = _HTMLTableParser()
            parser.feed(raw_bytes.decode("utf-8", errors="ignore"))
            return parser.rows
        try:
            import xlrd

            book = xlrd.open_workbook(file_contents=raw_bytes)
            rows = []
            for sheet in book.sheets():
                for r_idx in range(sheet.nrows):
                    str_row = [str(sheet.cell_value(r_idx, c_idx)).strip() for c_idx in range(sheet.ncols)]
                    if any(str_row):
                        rows.append(str_row)
            return rows
        except ImportError as exc:
            raise ValueError(
                "Legacy binary .xls file detected. Please save it as .xlsx or .csv in Excel and upload again."
            ) from exc

    if ext in (".html", ".htm"):
        parser = _HTMLTableParser()
        parser.feed(raw_bytes.decode("utf-8", errors="ignore"))
        return parser.rows

    if ext in (".csv", ".tsv", ".txt"):
        text_data = raw_bytes.decode("utf-8-sig", errors="ignore")
        sample = text_data[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        except csv.Error:
            dialect = csv.excel
        reader = csv.reader(io.StringIO(text_data), dialect)
        return [[cell.strip() for cell in row] for row in reader if any(cell.strip() for cell in row)]

    if ext == ".pdf":
        rows = []
        try:
            import pdfplumber

            with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
                for page in pdf.pages:
                    tables = page.extract_tables() or []
                    for tbl in tables:
                        for row in tbl:
                            str_row = [re.sub(r"\s+", " ", (c or "")).strip() for c in row]
                            if any(str_row):
                                rows.append(str_row)
            if rows:
                return rows
        except ImportError:
            pass
        raise ValueError("Could not extract table rows from the PDF. Please upload the .docx or .xlsx file.")

    if ext == ".docx":
        try:
            import docx
        except ImportError as exc:
            raise ValueError(
                "python-docx is required to read .docx files. Install it with: pip install python-docx"
            ) from exc

        document = docx.Document(io.BytesIO(raw_bytes))
        rows = []
        for table in document.tables:
            for row in table.rows:
                str_row = [re.sub(r"\s+", " ", cell.text or "").strip() for cell in row.cells]
                if any(str_row):
                    rows.append(str_row)
        if rows:
            return rows
        raise ValueError("No readable schedule table found inside the .docx file.")

    raise ValueError("Unsupported file format. Please upload a .docx, .xlsx, .xls, .csv, .html, or .pdf file.")


def parse_evsu_schedule_entries(filename: str, raw_bytes: bytes) -> list[dict]:
    """
    Extracts clean schedule items from either:
      1) EVSU IT 'Rooms Utilization' .docx or .pdf weekly grid timetables, or
      2) Tabular EVSU schedule exports (Subjcode, Description, Days, Time, Room, Prof.).
    """
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext == ".docx":
        utilization_entries = _parse_rooms_utilization_docx(raw_bytes)
        if utilization_entries:
            return utilization_entries
    if ext == ".pdf":
        utilization_entries = _parse_rooms_utilization_pdf(raw_bytes)
        if utilization_entries:
            return utilization_entries

    rows = _extract_rows_from_file(filename, raw_bytes)
    if not rows:
        raise ValueError("The uploaded file appears to be empty or has no readable schedule rows.")

    col_map: dict[str, int] = {}
    header_row_idx: int | None = None

    header_aliases = {
        "subjcode": {"subjcode", "subjectcode", "coursecode", "code"},
        "description": {"description", "subjectname", "subjecttitle", "coursetitle", "title", "subject"},
        "days": {"days", "day"},
        "time": {"time", "schedule", "timeperiod"},
        "room": {"room", "classroom", "rm"},
        "prof": {"prof", "professor", "instructor", "faculty", "teacher"},
    }

    for idx, row in enumerate(rows):
        norm_cells = [_normalize_header(c) for c in row]
        found: dict[str, int] = {}
        for col_idx, cell_key in enumerate(norm_cells):
            for canonical, aliases in header_aliases.items():
                if cell_key in aliases and canonical not in found:
                    found[canonical] = col_idx
        if {"subjcode", "days", "time", "room"}.issubset(found.keys()):
            col_map = found
            header_row_idx = idx
            break

    if header_row_idx is None:
        raise ValueError(
            "Could not find the EVSU schedule header row (expected Rooms Utilization timetable or Subjcode, Description, Days, Time, Room, Prof.)."
        )

    entries: list[dict] = []
    last_subj_code = ""
    last_description = ""
    last_prof = ""

    for row in rows[header_row_idx + 1 :]:
        def _cell(key: str) -> str:
            c_idx = col_map.get(key)
            if c_idx is None or c_idx >= len(row):
                return ""
            return (row[c_idx] or "").strip()

        raw_subj = _cell("subjcode")
        raw_desc = _cell("description")
        raw_days = _cell("days")
        raw_time = _cell("time")
        raw_room = _cell("room")
        raw_prof = _cell("prof")

        if _normalize_header(raw_subj) in header_aliases["subjcode"]:
            continue

        if not raw_days and not raw_time and not raw_room:
            continue

        is_lab_continuation = (
            not raw_subj
            and ("lab schedule" in raw_desc.lower() or raw_desc.startswith("--"))
        )

        if raw_subj:
            subj_code = normalize_subject_code(raw_subj)
            clean_desc = re.sub(r"\(\*\)", "", raw_desc).strip()
            clean_desc = re.sub(r"\s+", " ", clean_desc) or subj_code
            last_subj_code = subj_code
            last_description = clean_desc
        elif is_lab_continuation and last_subj_code:
            subj_code = last_subj_code
            clean_desc = f"{last_description} (Lab)" if last_description else f"{subj_code} (Lab)"
        elif last_subj_code and not raw_subj:
            subj_code = last_subj_code
            clean_desc = re.sub(r"\(\*\)", "", raw_desc).strip() or last_description
        else:
            continue

        prof_name = re.sub(r"\s+", " ", raw_prof).strip() or last_prof or "EVSU Faculty"
        if raw_prof:
            last_prof = prof_name

        weekdays = parse_evsu_days(raw_days)
        time_pair = parse_evsu_time_range(raw_time)
        room_label = re.sub(r"\s+", " ", raw_room).strip()

        if not weekdays or not time_pair or not room_label:
            continue

        start_t, end_t = time_pair
        if time(12, 0) < start_t < time(13, 0):
            start_t = time(13, 0)

        entries.append(
            {
                "subject_code": subj_code,
                "subject_name": clean_desc,
                "weekdays": weekdays,
                "start_time": start_t,
                "end_time": end_t,
                "room_name": room_label,
                "building": "EVSU Campus",
                "prof_name": prof_name,
            }
        )

    if not entries:
        raise ValueError("No valid class schedule rows could be parsed from the uploaded file.")

    return entries


def _extract_surname_and_initials(name: str) -> tuple[set[str], set[str]]:
    cleaned = re.sub(r"\b(prof|engr|dr|mr|ms|mrs|sir|maam)\b\.?", "", (name or "").lower())
    surnames = {t for t in re.findall(r"[a-z]{2,}", cleaned)}
    initials = {t[0] for t in re.findall(r"[a-z]+", cleaned)}
    return surnames, initials


def _cleanup_auto_generated_instructors(db: Session) -> int:
    """
    Removes previously auto-created dummy instructor accounts (*.evsu@evsu.edu.ph / EVSU-FAC-*)
    so Account Manager only displays instructors who actually submitted an account request.
    """
    filters = [func.lower(User.email).like("%.evsu@evsu.edu.ph")]
    if hasattr(User, "employee_id"):
        filters.append(User.employee_id.like("EVSU-FAC-%"))

    dummy_users = (
        db.query(User)
        .filter(User.role == UserRole.INSTRUCTOR, or_(*filters))
        .all()
    )
    removed = 0
    for u in dummy_users:
        db.query(Reservation).filter(Reservation.instructor_id == u.id).delete(synchronize_session=False)
        db.delete(u)
        removed += 1

    if removed:
        db.flush()
    return removed


def _ensure_reservation_instructor_name_column(db: Session) -> None:
    """Ensures reservations.instructor_name exists so PDF instructor names display without dummy accounts."""
    cols = {row[1] for row in db.execute(text("PRAGMA table_info(reservations)")).fetchall()}
    if "instructor_name" not in cols:
        db.execute(text("ALTER TABLE reservations ADD COLUMN instructor_name VARCHAR(255)"))
        db.flush()


def _get_fallback_system_user_id(db: Session) -> int | None:
    """
    Returns None if reservations.instructor_id is nullable, or an existing Master Admin ID
    if NOT NULL—never creates an Instructor account.
    """
    col_info = db.execute(text("PRAGMA table_info(reservations)")).fetchall()
    is_notnull = any(row[1] == "instructor_id" and row[3] == 1 for row in col_info)
    if not is_notnull:
        return None

    admin_user = db.query(User).filter(User.role == UserRole.MASTER_ADMIN).first()
    if admin_user:
        return admin_user.id

    any_user = db.query(User).first()
    return any_user.id if any_user else None


def _match_existing_approved_instructor(
    db: Session, raw_prof: str, cache: dict[str, int | None]
) -> int | None:
    """
    Matches against genuine approved Instructor accounts only.
    Never creates new accounts; instructors must request an account from Admin.
    """
    cleaned_prof = _clean_instructor_name(raw_prof)
    key = cleaned_prof.upper()
    if key in cache:
        return cache[key]

    target_surnames, target_initials = _extract_surname_and_initials(cleaned_prof)
    q = db.query(User).filter(User.role == UserRole.INSTRUCTOR)
    if hasattr(User, "status"):
        q = q.filter(User.status == RequestStatus.APPROVED)

    instructors = q.all()
    for inst in instructors:
        if (inst.email or "").lower().endswith(".evsu@evsu.edu.ph"):
            continue
        inst_surnames, inst_initials = _extract_surname_and_initials(inst.full_name)
        if (
            target_surnames
            and inst_surnames
            and target_surnames.issubset(inst_surnames)
            and target_initials.issubset(inst_initials)
        ):
            cache[key] = inst.id
            return inst.id

    cache[key] = None
    return None


def _resolve_or_create_classroom(
    db: Session, raw_room: str, cache: dict[str, int], location: str = "EVSU Campus"
) -> int:
    display_room = re.sub(r"\s+", " ", (raw_room or "").strip())
    key = display_room.upper()
    if key in cache:
        return cache[key]

    alnum_key = re.sub(r"[^a-z0-9]", "", key.lower())
    col_info = db.execute(text("PRAGMA table_info(classrooms)")).fetchall()
    col_names = {row[1] for row in col_info}

    select_cols = ["id"]
    if "room_name" in col_names:
        select_cols.append("room_name")
    if "room_code" in col_names:
        select_cols.append("room_code")

    rows = db.execute(text(f"SELECT {', '.join(select_cols)} FROM classrooms")).fetchall()
    for r in rows:
        mapping = r._mapping
        for col in ("room_name", "room_code"):
            val = (mapping.get(col) or "").strip()
            if val and (val.upper() == key or re.sub(r"[^a-z0-9]", "", val.lower()) == alnum_key):
                cache[key] = mapping["id"]
                return mapping["id"]

    insert_data: dict[str, object] = {}
    if "room_code" in col_names:
        insert_data["room_code"] = display_room
    if "room_name" in col_names:
        insert_data["room_name"] = display_room
    if "capacity" in col_names:
        insert_data["capacity"] = 40
    if "location" in col_names:
        insert_data["location"] = location or "EVSU Campus"
    if "building" in col_names:
        insert_data["building"] = location or "EVSU Campus"
    if "is_active" in col_names:
        insert_data["is_active"] = 1

    for row in col_info:
        c_name, c_type, c_notnull, c_default, c_pk = (
            row[1],
            (row[2] or "").upper(),
            row[3],
            row[4],
            row[5],
        )
        if c_pk or c_name in insert_data:
            continue
        if c_notnull and c_default is None:
            if "INT" in c_type or "BOOL" in c_type:
                insert_data[c_name] = 1
            elif "DATE" in c_type or "TIME" in c_type:
                insert_data[c_name] = datetime.utcnow().isoformat()
            else:
                insert_data[c_name] = display_room

    cols_sql = ", ".join(insert_data.keys())
    params_sql = ", ".join(f":{k}" for k in insert_data.keys())
    db.execute(text(f"INSERT INTO classrooms ({cols_sql}) VALUES ({params_sql})"), insert_data)
    db.flush()

    match_col = "room_code" if "room_code" in insert_data else "room_name"
    created = db.execute(
        text(f"SELECT id FROM classrooms WHERE UPPER({match_col}) = :rval LIMIT 1"),
        {"rval": key},
    ).fetchone()
    cache[key] = created[0]
    return created[0]


def _cleanup_obsolete_classrooms(db: Session, active_room_ids: set[int]) -> int:
    """
    Removes only empty placeholder rooms (0 reservations) that are not in the
    uploaded file. Never deletes classrooms that hold past semester schedules
    or instructor reservations.
    """
    if not active_room_ids:
        return 0

    all_rooms = db.execute(text("SELECT id FROM classrooms")).fetchall()
    removed_count = 0

    for r in all_rooms:
        r_id = r[0]
        if r_id not in active_room_ids:
            has_reservations = db.execute(
                text("SELECT 1 FROM reservations WHERE classroom_id = :cid LIMIT 1"),
                {"cid": r_id},
            ).fetchone()
            if not has_reservations:
                db.execute(text("DELETE FROM classrooms WHERE id = :cid"), {"cid": r_id})
                removed_count += 1

    return removed_count


def import_evsu_semester_schedules(
    db: Session,
    filename: str,
    raw_bytes: bytes,
    semester: str,
    school_year: str,
    start_date: date,
    end_date: date | None = None,
) -> dict:
    """
    Parses an EVSU schedule file and inserts locked (non-voidable) APPROVED schedules
    across every matching weekday from start_date through end_date (defaults to 18 weeks),
    preserving previous semester batches and existing instructor reservations.
    """
    if end_date is None:
        end_date = start_date + timedelta(weeks=18)
    if end_date < start_date:
        raise ValueError("Semester end date cannot be earlier than the semester start date.")

    clean_sem = semester.strip() or "1st Semester"
    clean_sy = school_year.strip() or f"{start_date.year}-{start_date.year + 1}"
    semester_label = f"{clean_sem} SY {clean_sy}"

    entries = parse_evsu_schedule_entries(filename, raw_bytes)

    # Only replace official EVSU rows for the exact same Semester + School Year batch.
    # Never delete other semesters or instructor-scheduled reservations (is_evsu_official == False).
    db.query(Reservation).filter(
        Reservation.is_evsu_official.is_(True),
        Reservation.semester_label == semester_label,
    ).delete(synchronize_session=False)
    _cleanup_auto_generated_instructors(db)
    _ensure_reservation_instructor_name_column(db)
    db.flush()

    room_cache: dict[str, int] = {}
    prof_cache: dict[str, int | None] = {}
    fallback_user_id = _get_fallback_system_user_id(db)

    inserted_count = 0
    skipped_duplicates = 0
    rejected_conflicts = 0
    matched_prof_ids: set[int] = set()
    now_utc = datetime.utcnow()

    for entry in entries:
        classroom_id = _resolve_or_create_classroom(
            db, entry["room_name"], room_cache, entry.get("building", "EVSU Campus")
        )
        matched_inst_id = _match_existing_approved_instructor(db, entry["prof_name"], prof_cache)
        if matched_inst_id is not None:
            matched_prof_ids.add(matched_inst_id)

        assigned_instructor_id = matched_inst_id if matched_inst_id is not None else fallback_user_id
        clean_prof_label = _clean_instructor_name(entry["prof_name"]) or "EVSU Faculty"
        purpose_text = (entry["subject_name"] or "")[:255]

        current_day = start_date
        while current_day <= end_date:
            if current_day.weekday() in entry["weekdays"]:
                existing_approved = (
                    db.query(Reservation)
                    .filter(
                        Reservation.classroom_id == classroom_id,
                        Reservation.reservation_date == current_day,
                        Reservation.status == RequestStatus.APPROVED,
                        and_(
                            Reservation.start_time < entry["end_time"],
                            Reservation.end_time > entry["start_time"],
                        ),
                    )
                    .first()
                )
                if existing_approved:
                    skipped_duplicates += 1
                    current_day += timedelta(days=1)
                    continue

                colliding_pending = (
                    db.query(Reservation)
                    .filter(
                        Reservation.classroom_id == classroom_id,
                        Reservation.reservation_date == current_day,
                        Reservation.status == RequestStatus.PENDING,
                        and_(
                            Reservation.start_time < entry["end_time"],
                            Reservation.end_time > entry["start_time"],
                        ),
                    )
                    .all()
                )
                for pend in colliding_pending:
                    pend.status = RequestStatus.REJECTED
                    pend.rejection_reason = f"Reserved for official EVSU schedule ({semester_label})"
                    pend.decided_at = now_utc
                    rejected_conflicts += 1

                res_row = Reservation(
                    classroom_id=classroom_id,
                    instructor_id=assigned_instructor_id,
                    reservation_date=current_day,
                    start_time=entry["start_time"],
                    end_time=entry["end_time"],
                    subject_code=entry["subject_code"],
                    purpose=purpose_text,
                    status=RequestStatus.APPROVED,
                    is_evsu_official=True,
                    semester_label=semester_label,
                    decided_at=now_utc,
                )
                if hasattr(res_row, "instructor_name"):
                    res_row.instructor_name = clean_prof_label
                db.add(res_row)
                db.flush()
                db.execute(
                    text("UPDATE reservations SET instructor_name = :pname WHERE id = :rid"),
                    {"pname": clean_prof_label, "rid": res_row.id},
                )
                inserted_count += 1

            current_day += timedelta(days=1)

    _cleanup_obsolete_classrooms(db, set(room_cache.values()))
    db.commit()

    return {
        "semester_label": semester_label,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "parsed_subjects": len(entries),
        "rooms_matched": len(room_cache),
        "professors_matched": len(matched_prof_ids),
        "inserted_sessions": inserted_count,
        "skipped_duplicates": skipped_duplicates,
        "rejected_conflicts": rejected_conflicts,
    }