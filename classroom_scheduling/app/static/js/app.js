document.addEventListener("DOMContentLoaded", () => {
  // 1. Mobile Navigation Toggle
  const navToggle = document.getElementById("navToggle");
  const navLinks = document.getElementById("navLinks");
  if (navToggle && navLinks) {
    navToggle.addEventListener("click", () => {
      navLinks.classList.toggle("open");
    });
  }

  // 2. Profile Popup Dropdown Toggle
  const profileDropdown = document.getElementById("profileDropdown");
  const profileTrigger = document.getElementById("profileDropdownTrigger");
  const profilePopup = document.getElementById("profilePopupMenu");

  if (profileDropdown && profileTrigger && profilePopup) {
    profileTrigger.addEventListener("click", (e) => {
      e.stopPropagation();
      const isOpen = profileDropdown.classList.toggle("open");
      profileTrigger.setAttribute("aria-expanded", String(isOpen));
    });

    document.addEventListener("click", (e) => {
      if (!profileDropdown.contains(e.target)) {
        profileDropdown.classList.remove("open");
        profileTrigger.setAttribute("aria-expanded", "false");
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        profileDropdown.classList.remove("open");
        profileTrigger.setAttribute("aria-expanded", "false");
      }
    });
  }

  // 3. Universal Show / Hide Password Toggle (Log In, Request Account, Change Password)
  function initPasswordToggles() {
    if (!document.getElementById("passwordToggleStyles")) {
      const style = document.createElement("style");
      style.id = "passwordToggleStyles";
      style.textContent = `
        .pw-toggle-wrapper {
          position: relative;
          display: flex;
          align-items: center;
          width: 100%;
        }
        .pw-toggle-wrapper input {
          width: 100%;
          padding-right: 2.75rem !important;
          box-sizing: border-box;
        }
        .pw-toggle-btn {
          position: absolute;
          right: 0.65rem;
          top: 50%;
          transform: translateY(-50%);
          background: transparent;
          border: none;
          padding: 0.25rem;
          margin: 0;
          color: #64748b;
          cursor: pointer;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          border-radius: 6px;
          line-height: 1;
          transition: color 0.15s ease, background-color 0.15s ease;
        }
        .pw-toggle-btn:hover {
          color: var(--maroon, #7b1113);
          background-color: rgba(123, 17, 19, 0.08);
        }
        .pw-toggle-btn:focus-visible {
          outline: 2px solid var(--maroon, #7b1113);
          outline-offset: 1px;
        }
      `;
      document.head.appendChild(style);
    }

    const passwordInputs = document.querySelectorAll('input[type="password"]');
    passwordInputs.forEach((input) => {
      if (input.dataset.pwToggleAttached === "true") return;
      input.dataset.pwToggleAttached = "true";

      const wrapper = document.createElement("div");
      wrapper.className = "pw-toggle-wrapper";

      input.parentNode.insertBefore(wrapper, input);
      wrapper.appendChild(input);

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "pw-toggle-btn";
      toggleBtn.setAttribute("aria-label", "Show password");
      toggleBtn.setAttribute("aria-pressed", "false");
      toggleBtn.title = "Show password";
      toggleBtn.innerHTML = `<iconify-icon icon="mdi:eye-outline" width="20"></iconify-icon>`;

      toggleBtn.addEventListener("click", () => {
        const isHidden = input.type === "password";
        input.type = isHidden ? "text" : "password";
        toggleBtn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
        toggleBtn.setAttribute("aria-pressed", String(isHidden));
        toggleBtn.title = isHidden ? "Hide password" : "Show password";
        toggleBtn.innerHTML = `<iconify-icon icon="${isHidden ? "mdi:eye-off-outline" : "mdi:eye-outline"}" width="20"></iconify-icon>`;
      });

      wrapper.appendChild(toggleBtn);
    });
  }

  initPasswordToggles();

  // 4. Password Match Validation (Account Request & Change Password)
  function bindPasswordMatcher(pwId, confirmId, msgId) {
    const pw = document.getElementById(pwId);
    const confirm = document.getElementById(confirmId);
    const msg = document.getElementById(msgId);
    if (!pw || !confirm || !msg) return;

    const checkMatch = () => {
      if (!confirm.value) {
        msg.textContent = "";
        return;
      }
      if (pw.value === confirm.value) {
        msg.textContent = "Passwords match.";
        msg.style.color = "#15803d";
      } else {
        msg.textContent = "Passwords do not match.";
        msg.style.color = "#b91c1c";
      }
    };

    pw.addEventListener("input", checkMatch);
    confirm.addEventListener("input", checkMatch);
  }

  bindPasswordMatcher("new_password", "confirm_new_password", "profilePwMatchMsg");
  bindPasswordMatcher("password", "confirm_password", "pwMatchMsg");

  // 5. Subject Code Auto-Formatter ("IT- 213", "IT -213", "IT-213", "it 213" -> "IT - 213")
  function formatSubjectCode(raw) {
    if (!raw) return "";
    let cleaned = raw.replace(/[<>"';]/g, "").trim().replace(/\s+/g, " ").toUpperCase();
    if (cleaned.includes("-")) {
      cleaned = cleaned.replace(/^([A-Z0-9]+)\s*-\s*(.+)$/, "$1 - $2");
    } else {
      cleaned = cleaned.replace(/^([A-Z]{2,10})\s*(\d+[A-Z0-9]*)$/, "$1 - $2");
    }
    return cleaned;
  }

  const subjectInput = document.getElementById("subject_code");
  const reserveForm = document.getElementById("instructorReserveForm");
  if (subjectInput) {
    subjectInput.addEventListener("blur", () => {
      subjectInput.value = formatSubjectCode(subjectInput.value);
    });
  }

  // 6. Authoritative Philippine Time Helper (API + Fallback)
  let serverClockAnchor = null;

  function getBrowserManilaNow() {
    const now = new Date();
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Manila",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(now);

    const map = {};
    parts.forEach((p) => {
      map[p.type] = p.value;
    });

    return {
      date: `${map.year}-${map.month}-${map.day}`,
      hour: parseInt(map.hour, 10),
      minute: parseInt(map.minute, 10),
    };
  }

  function syncServerClock(serverNowObj) {
    if (serverNowObj && serverNowObj.date && typeof serverNowObj.hour === "number") {
      serverClockAnchor = {
        date: serverNowObj.date,
        hour: serverNowObj.hour,
        minute: serverNowObj.minute || 0,
        syncedAtMs: Date.now(),
      };
    }
  }

  function getEffectiveNow() {
    if (!serverClockAnchor) {
      return getBrowserManilaNow();
    }
    const elapsedMins = Math.floor((Date.now() - serverClockAnchor.syncedAtMs) / 60000);
    if (elapsedMins <= 0) {
      return {
        date: serverClockAnchor.date,
        hour: serverClockAnchor.hour,
        minute: serverClockAnchor.minute,
      };
    }
    const [y, m, d] = serverClockAnchor.date.split("-").map(Number);
    const dt = new Date(Date.UTC(y, m - 1, d, serverClockAnchor.hour, serverClockAnchor.minute + elapsedMins));
    const yyyy = dt.getUTCFullYear();
    const mm = String(dt.getUTCMonth() + 1).padStart(2, "0");
    const dd = String(dt.getUTCDate()).padStart(2, "0");
    return {
      date: `${yyyy}-${mm}-${dd}`,
      hour: dt.getUTCHours(),
      minute: dt.getUTCMinutes(),
    };
  }

  function timeStrToMins(hhmm) {
    const [h, m] = (hhmm || "00:00").split(":").map(Number);
    return (h || 0) * 60 + (m || 0);
  }

  function minsToTimeStr(totalMins) {
    const clamped = Math.max(0, Math.min(23 * 60 + 59, totalMins));
    const h = Math.floor(clamped / 60);
    const m = clamped % 60;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
  }

  function formatTimeLabel12h(hhmm) {
    const totalMins = timeStrToMins(hhmm);
    const h24 = Math.floor(totalMins / 60);
    const mins = totalMins % 60;
    const period = h24 >= 12 ? "PM" : "AM";
    const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
    return `${h12}:${String(mins).padStart(2, "0")} ${period}`;
  }

  function split24hTo12hParts(hhmm) {
    const totalMins = timeStrToMins(hhmm || "07:00");
    const h24 = Math.floor(totalMins / 60);
    const mins = totalMins % 60;
    const period = h24 >= 12 ? "PM" : "AM";
    const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
    return {
      hour: String(h12).padStart(2, "0"),
      minute: String(mins).padStart(2, "0"),
      period,
    };
  }

  function parts12hTo24h(hourStr, minStr, periodStr) {
    const h12 = parseInt(hourStr, 10);
    const m = parseInt(minStr, 10);
    if (Number.isNaN(h12) || h12 < 1 || h12 > 12 || Number.isNaN(m) || m < 0 || m > 59) {
      return null;
    }
    const per = (periodStr || "AM").toUpperCase();
    let h24 = h12;
    if (per === "PM") {
      if (h24 !== 12) h24 += 12;
    } else {
      if (h24 === 12) h24 = 0;
    }
    return `${String(h24).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
  }

  function isTimeSlotPassed(targetDateStr, startTimeStr) {
    const now = getEffectiveNow();
    if (targetDateStr < now.date) return true;
    if (targetDateStr > now.date) return false;

    const slotTotalMins = timeStrToMins(startTimeStr);
    const nowTotalMins = now.hour * 60 + now.minute;
    return slotTotalMins <= nowTotalMins;
  }

  // 7. Interactive Monthly Calendar & Room Availability Modal
  const calendarGrid = document.getElementById("calendarGrid");
  if (!calendarGrid) return;

  function ensureUniformCalendarGridStyles() {
    if (document.getElementById("uniformCalendarGridStyles")) return;
    const style = document.createElement("style");
    style.id = "uniformCalendarGridStyles";
    style.textContent = `
      #calendarGrid {
        display: grid !important;
        grid-template-columns: repeat(7, minmax(0, 1fr)) !important;
        gap: 0 !important;
        border-top: 1px solid #d1d5db !important;
        border-left: 1px solid #d1d5db !important;
        border-right: none !important;
        border-bottom: none !important;
        background: #ffffff !important;
      }
      #calendarGrid .calendar-day,
      #calendarGrid .calendar-day.empty {
        box-sizing: border-box !important;
        width: 100% !important;
        min-height: 84px !important;
        margin: 0 !important;
        border-top: none !important;
        border-left: none !important;
        border-right: 1px solid #d1d5db !important;
        border-bottom: 1px solid #d1d5db !important;
        border-radius: 0 !important;
        box-shadow: none !important;
        outline: none !important;
      }
      #calendarGrid .calendar-day.empty {
        background: #f9fafb !important;
        cursor: default !important;
      }
      #calendarGrid .calendar-day:not(.empty) {
        background: #ffffff !important;
        transition: background-color 0.15s ease;
      }
      #calendarGrid .calendar-day:not(.empty):hover {
        background: #fef2f2 !important;
      }
      #calendarGrid .calendar-day.today:not(.empty) {
        background: #fff8f8 !important;
      }
      .calendar-title-group {
        display: flex !important;
        align-items: flex-start !important;
        gap: 0.65rem !important;
      }
      .calendar-title-group > iconify-icon {
        margin-top: 3px !important;
        flex-shrink: 0 !important;
      }
      .calendar-title-group p.muted {
        margin: 0.15rem 0 0 0 !important;
      }
      #calendarMonthLabel {
        display: inline-flex !important;
        align-items: center !important;
        margin: 0 !important;
        line-height: 1.2 !important;
      }
      .cal-title-picker-btn {
        display: inline-flex;
        align-items: center;
        gap: 0.4rem;
        background: transparent;
        border: 1.5px solid transparent;
        border-radius: 8px;
        padding: 0.15rem 0.5rem;
        margin-left: -0.5rem;
        font-family: inherit;
        font-size: 1.35rem;
        font-weight: 800;
        color: var(--maroon, #7b1113);
        cursor: pointer;
        line-height: 1.2;
        transition: background-color 0.15s ease, border-color 0.15s ease;
      }
      .cal-title-picker-btn:hover,
      .cal-title-picker-btn[aria-expanded="true"] {
        background: #fef2f2;
        border-color: #f3c6c7;
      }
      .cal-month-popover {
        position: absolute;
        top: calc(100% + 6px);
        left: 0;
        z-index: 1000;
        width: 280px;
        background: #ffffff;
        border: 1px solid #e5e7eb;
        border-radius: 12px;
        box-shadow: 0 12px 28px rgba(15, 23, 42, 0.16);
        padding: 0.85rem;
      }
      .cal-popover-year-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.4rem;
        margin-bottom: 0.7rem;
        padding-bottom: 0.55rem;
        border-bottom: 1px solid #f1f5f9;
      }
      .cal-popover-year-nav {
        width: 30px;
        height: 30px;
        border: 1px solid #e2e8f0;
        background: #f8fafc;
        color: #1e293b;
        border-radius: 7px;
        font-weight: 700;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        justify-content: center;
      }
      .cal-popover-year-nav:hover {
        background: #fef2f2;
        border-color: var(--maroon, #7b1113);
        color: var(--maroon, #7b1113);
      }
      .cal-popover-year-select {
        flex: 1;
        text-align: center;
        font-family: inherit;
        font-size: 0.98rem;
        font-weight: 800;
        color: var(--maroon, #7b1113);
        background: #fff8f8;
        border: 1px solid #f3c6c7;
        border-radius: 7px;
        padding: 0.25rem 0.4rem;
        cursor: pointer;
      }
      .cal-popover-month-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 0.4rem;
      }
      .cal-popover-month-btn {
        border: 1px solid #e5e7eb;
        background: #ffffff;
        color: #1f2937;
        font-family: inherit;
        font-size: 0.84rem;
        font-weight: 700;
        padding: 0.48rem 0.25rem;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.14s ease;
      }
      .cal-popover-month-btn:hover {
        background: #fef2f2;
        border-color: var(--maroon, #7b1113);
        color: var(--maroon, #7b1113);
      }
      .cal-popover-month-btn.active {
        background: var(--maroon, #7b1113);
        border-color: var(--maroon, #7b1113);
        color: #ffffff;
      }
      .cal-popover-month-btn.current-real:not(.active) {
        border-color: var(--maroon, #7b1113);
        color: var(--maroon, #7b1113);
      }

      /* 3-Segment Time Picker ([ HH ] : [ MM ] [ AM/PM ]) */
      .seg-time-wrapper {
        width: 100%;
      }
      .seg-time-box {
        display: flex;
        align-items: center;
        gap: 0.35rem;
        background: #f3f4f6;
        border: 1px solid #d1d5db;
        border-radius: 10px;
        padding: 0.35rem 0.45rem;
        width: 100%;
        box-sizing: border-box;
        transition: border-color 0.15s ease, box-shadow 0.15s ease;
      }
      .seg-time-box:focus-within {
        border-color: var(--maroon, #7b1113);
        box-shadow: 0 0 0 3px rgba(123, 17, 19, 0.1);
      }
      .seg-time-box.is-invalid {
        border-color: #dc2626;
        background: #fef2f2;
      }
      .seg-part {
        position: relative;
        flex: 1;
        min-width: 0;
      }
      .seg-part-input {
        width: 100% !important;
        height: 36px !important;
        padding: 0 0.25rem !important;
        border: 1px solid #e5e7eb !important;
        border-radius: 7px !important;
        background: #ffffff !important;
        color: #1f2937 !important;
        font-family: inherit !important;
        font-size: 0.98rem !important;
        font-weight: 700 !important;
        text-align: center !important;
        cursor: pointer;
        box-sizing: border-box !important;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04) !important;
        transition: border-color 0.15s ease, box-shadow 0.15s ease;
      }
      .seg-part-input:focus {
        outline: none !important;
        border-color: var(--maroon, #7b1113) !important;
        box-shadow: 0 0 0 2px rgba(123, 17, 19, 0.15) !important;
      }
      .seg-part-period .seg-part-input {
        letter-spacing: 0.03em;
      }
      .seg-colon {
        font-weight: 800;
        font-size: 1.05rem;
        color: #374151;
        user-select: none;
        padding: 0 0.05rem;
      }
      .seg-dropdown {
        position: absolute;
        top: calc(100% + 4px);
        left: 0;
        right: 0;
        min-width: 56px;
        max-height: 185px;
        overflow-y: auto;
        background: #ffffff;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        box-shadow: 0 10px 22px rgba(15, 23, 42, 0.16);
        z-index: 1300;
        padding: 2px;
        display: none;
      }
      .seg-dropdown.open {
        display: block;
      }
      .seg-opt {
        width: 100%;
        border: none;
        background: transparent;
        color: #1f2937;
        font-family: inherit;
        font-size: 0.92rem;
        font-weight: 700;
        text-align: center;
        padding: 0.34rem 0.2rem;
        border-radius: 4px;
        cursor: pointer;
        display: block;
      }
      .seg-opt:hover {
        background: #fef2f2;
        color: var(--maroon, #7b1113);
      }
      .seg-opt.selected {
        background: var(--maroon, #7b1113);
        color: #ffffff;
      }
      .seg-time-hint {
        font-size: 0.78rem;
        font-weight: 600;
        color: #b91c1c;
        margin-top: 0.25rem;
        display: none;
      }
      .seg-time-hint.visible {
        display: block;
      }
    `;
    document.head.appendChild(style);
  }

  const mode = calendarGrid.dataset.mode || "public";
  const canReserve = calendarGrid.dataset.canReserve !== "false";
  const isAdmin = calendarGrid.dataset.isAdmin === "true";
  let currentYear = parseInt(calendarGrid.dataset.year, 10);
  let currentMonth = parseInt(calendarGrid.dataset.month, 10);
  let bookedDates = new Set();

  try {
    const parsedBooked = JSON.parse(calendarGrid.dataset.booked || "[]");
    bookedDates = new Set(parsedBooked);
  } catch (_) {
    bookedDates = new Set();
  }

  try {
    const initialServerNow = JSON.parse(calendarGrid.dataset.serverNow || "{}");
    syncServerClock(initialServerNow);
  } catch (_) {}

  fetch("/api/time/now")
    .then((res) => (res.ok ? res.json() : null))
    .then((data) => {
      if (data) {
        syncServerClock(data);
        renderCalendar();
      }
    })
    .catch(() => {});

  const monthLabel = document.getElementById("calendarMonthLabel");
  const prevMonthBtn = document.getElementById("prevMonthBtn");
  const nextMonthBtn = document.getElementById("nextMonthBtn");
  const todayBtn = document.getElementById("todayBtn");

  const modalBackdrop = document.getElementById("dayScheduleModal");
  const modalDateHeading = document.getElementById("modalDateHeading");
  const closeModalBtn = document.getElementById("closeModalBtn");
  const roomAccordionContainer = document.getElementById("roomAccordionContainer");

  const bookingDrawer = document.getElementById("instructorBookingDrawer");
  const bookingDrawerTitle = document.getElementById("bookingDrawerTitle");
  const cancelBookingDrawerBtn = document.getElementById("cancelBookingDrawerBtn");
  const bookClassroomId = document.getElementById("bookClassroomId");
  const bookReservationDate = document.getElementById("bookReservationDate");

  // Builds [ HH ] : [ MM ] [ AM/PM ] segmented dropdown + typeable time picker
  function createSegmentedTimePicker(originalEl) {
    if (!originalEl) return null;

    const hiddenInput = document.createElement("input");
    hiddenInput.type = "hidden";
    hiddenInput.id = originalEl.id;
    hiddenInput.name = originalEl.name || (originalEl.id === "bookStartTime" ? "start_time" : "end_time");

    const hourInputId = `${originalEl.id}Hour`;
    const associatedLabel = document.querySelector(`label[for="${originalEl.id}"]`);
    if (associatedLabel) {
      associatedLabel.setAttribute("for", hourInputId);
    }

    const wrapper = document.createElement("div");
    wrapper.className = "seg-time-wrapper";

    const box = document.createElement("div");
    box.className = "seg-time-box";

    const hintEl = document.createElement("div");
    hintEl.className = "seg-time-hint";

    const HOUR_OPTIONS = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"];
    const MINUTE_OPTIONS = ["00", "05", "10", "15", "20", "25", "30", "35", "40", "45", "50", "55"];
    const PERIOD_OPTIONS = ["AM", "PM"];

    let currentHour = "08";
    let currentMinute = "00";
    let currentPeriod = "AM";
    let changeCallback = null;

    function closeAllSegmentDropdowns(exceptMenu = null) {
      document.querySelectorAll(".seg-dropdown.open").forEach((m) => {
        if (m !== exceptMenu) m.classList.remove("open");
      });
    }

    function buildSegment(optionsList, defaultVal, extraClass, inputIdAttr = null, maxLen = 2, isReadonly = false) {
      const part = document.createElement("div");
      part.className = `seg-part ${extraClass}`;

      const inp = document.createElement("input");
      inp.type = "text";
      inp.className = "seg-part-input";
      if (inputIdAttr) inp.id = inputIdAttr;
      inp.value = defaultVal;
      inp.maxLength = maxLen;
      inp.autocomplete = "off";
      if (isReadonly) {
        inp.readOnly = true;
      } else {
        inp.inputMode = "numeric";
      }

      const menu = document.createElement("div");
      menu.className = "seg-dropdown";

      function refreshMenuSelection(activeVal) {
        menu.innerHTML = "";
        optionsList.forEach((optVal) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "seg-opt" + (optVal === activeVal ? " selected" : "");
          btn.textContent = optVal;
          btn.addEventListener("mousedown", (e) => {
            e.preventDefault();
            inp.value = optVal;
            menu.classList.remove("open");
            onSegmentSelected(optVal);
          });
          menu.appendChild(btn);
        });
      }

      function openMenu() {
        closeAllSegmentDropdowns(menu);
        refreshMenuSelection(inp.value);
        menu.classList.add("open");
        const sel = menu.querySelector(".seg-opt.selected");
        if (sel) sel.scrollIntoView({ block: "nearest" });
      }

      let onSegmentSelected = () => {};

      inp.addEventListener("click", (e) => {
        e.stopPropagation();
        if (!isReadonly) inp.select();
        openMenu();
      });

      inp.addEventListener("focus", () => {
        if (!isReadonly) inp.select();
        openMenu();
      });

      part.appendChild(inp);
      part.appendChild(menu);

      return {
        part,
        inp,
        menu,
        openMenu,
        setOnSelected(fn) {
          onSegmentSelected = fn;
        },
      };
    }

    const hourSeg = buildSegment(HOUR_OPTIONS, currentHour, "seg-part-hour", hourInputId, 2, false);
    const minSeg = buildSegment(MINUTE_OPTIONS, currentMinute, "seg-part-min", null, 2, false);
    const periodSeg = buildSegment(PERIOD_OPTIONS, currentPeriod, "seg-part-period", null, 2, true);

    const colonSpan = document.createElement("span");
    colonSpan.className = "seg-colon";
    colonSpan.textContent = ":";

    box.appendChild(hourSeg.part);
    box.appendChild(colonSpan);
    box.appendChild(minSeg.part);
    box.appendChild(periodSeg.part);

    wrapper.appendChild(box);
    wrapper.appendChild(hintEl);

    originalEl.parentNode.insertBefore(hiddenInput, originalEl);
    originalEl.parentNode.insertBefore(wrapper, originalEl);
    originalEl.remove();

    function syncHiddenAndNotify(triggerCallback = true) {
      const hhmm = parts12hTo24h(currentHour, currentMinute, currentPeriod);
      if (hhmm) {
        hiddenInput.value = hhmm;
      }
      if (triggerCallback && changeCallback) {
        changeCallback(hiddenInput.value);
      }
    }

    // Hour typing & selection
    hourSeg.setOnSelected((val) => {
      currentHour = val;
      syncHiddenAndNotify(true);
    });

    hourSeg.inp.addEventListener("input", () => {
      const digits = hourSeg.inp.value.replace(/\D/g, "").slice(0, 2);
      hourSeg.inp.value = digits;
      if (digits.length === 2) {
        let num = parseInt(digits, 10);
        if (num >= 1 && num <= 12) {
          currentHour = String(num).padStart(2, "0");
          hourSeg.inp.value = currentHour;
          hourSeg.menu.classList.remove("open");
          syncHiddenAndNotify(true);
          minSeg.inp.focus();
        }
      }
    });

    hourSeg.inp.addEventListener("blur", () => {
      setTimeout(() => {
        hourSeg.menu.classList.remove("open");
        const digits = hourSeg.inp.value.replace(/\D/g, "");
        let num = parseInt(digits, 10);
        if (!Number.isNaN(num) && num >= 1 && num <= 12) {
          currentHour = String(num).padStart(2, "0");
        }
        hourSeg.inp.value = currentHour;
        syncHiddenAndNotify(true);
      }, 120);
    });

    hourSeg.inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === ":") {
        e.preventDefault();
        hourSeg.menu.classList.remove("open");
        minSeg.inp.focus();
      } else if (e.key === "Escape") {
        hourSeg.menu.classList.remove("open");
      }
    });

    // Minute typing & selection
    minSeg.setOnSelected((val) => {
      currentMinute = val;
      syncHiddenAndNotify(true);
    });

    minSeg.inp.addEventListener("input", () => {
      const digits = minSeg.inp.value.replace(/\D/g, "").slice(0, 2);
      minSeg.inp.value = digits;
      if (digits.length === 2) {
        let num = parseInt(digits, 10);
        if (num >= 0 && num <= 59) {
          currentMinute = String(num).padStart(2, "0");
          minSeg.inp.value = currentMinute;
          minSeg.menu.classList.remove("open");
          syncHiddenAndNotify(true);
          periodSeg.inp.focus();
        }
      }
    });

    minSeg.inp.addEventListener("blur", () => {
      setTimeout(() => {
        minSeg.menu.classList.remove("open");
        const digits = minSeg.inp.value.replace(/\D/g, "");
        let num = parseInt(digits, 10);
        if (!Number.isNaN(num) && num >= 0 && num <= 59) {
          currentMinute = String(num).padStart(2, "0");
        }
        minSeg.inp.value = currentMinute;
        syncHiddenAndNotify(true);
      }, 120);
    });

    minSeg.inp.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        minSeg.menu.classList.remove("open");
        periodSeg.inp.focus();
      } else if (e.key === "Escape") {
        minSeg.menu.classList.remove("open");
      }
    });

    // AM / PM selection & keyboard shortcut ('a' / 'p')
    periodSeg.setOnSelected((val) => {
      currentPeriod = val;
      syncHiddenAndNotify(true);
    });

    periodSeg.inp.addEventListener("blur", () => {
      setTimeout(() => {
        periodSeg.menu.classList.remove("open");
      }, 120);
    });

    periodSeg.inp.addEventListener("keydown", (e) => {
      const k = e.key.toUpperCase();
      if (k === "A") {
        e.preventDefault();
        currentPeriod = "AM";
        periodSeg.inp.value = "AM";
        periodSeg.menu.classList.remove("open");
        syncHiddenAndNotify(true);
      } else if (k === "P") {
        e.preventDefault();
        currentPeriod = "PM";
        periodSeg.inp.value = "PM";
        periodSeg.menu.classList.remove("open");
        syncHiddenAndNotify(true);
      } else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        e.preventDefault();
        currentPeriod = currentPeriod === "AM" ? "PM" : "AM";
        periodSeg.inp.value = currentPeriod;
        syncHiddenAndNotify(true);
      } else if (e.key === "Escape" || e.key === "Enter") {
        e.preventDefault();
        periodSeg.menu.classList.remove("open");
      }
    });

    document.addEventListener("click", (e) => {
      if (!wrapper.contains(e.target)) {
        closeAllSegmentDropdowns();
      }
    });

    return {
      hiddenInput,
      focus() {
        hourSeg.inp.focus();
      },
      setValue(hhmm) {
        const parts = split24hTo12hParts(hhmm || "07:00");
        currentHour = parts.hour;
        currentMinute = parts.minute;
        currentPeriod = parts.period;
        hourSeg.inp.value = currentHour;
        minSeg.inp.value = currentMinute;
        periodSeg.inp.value = currentPeriod;
        hiddenInput.value = hhmm || "07:00";
        this.setError("");
      },
      getValue() {
        return hiddenInput.value;
      },
      setError(msg) {
        if (msg) {
          hintEl.textContent = msg;
          hintEl.classList.add("visible");
          box.classList.add("is-invalid");
        } else {
          hintEl.textContent = "";
          hintEl.classList.remove("visible");
          box.classList.remove("is-invalid");
        }
      },
      onChange(fn) {
        changeCallback = fn;
      },
    };
  }

  const startTimePicker = createSegmentedTimePicker(document.getElementById("bookStartTime"));
  const endTimePicker = createSegmentedTimePicker(document.getElementById("bookEndTime"));

  let activeModalDate = null;
  let activeModalRooms = [];
  let activeBookingRoom = null;
  let activeBookingDate = null;

  function getOpenIntervalsForRoom(room, targetDateStr) {
    if (!room || !Array.isArray(room.slots)) return [];
    const intervals = [];
    room.slots.forEach((s) => {
      const passed = s.is_passed || isTimeSlotPassed(targetDateStr, s.start_time);
      if (!s.is_available || passed) return;
      intervals.push([timeStrToMins(s.start_time), timeStrToMins(s.end_time)]);
    });
    return intervals;
  }

  function updateBookingDrawerHeader() {
    if (!bookingDrawerTitle || !activeBookingRoom || !startTimePicker || !endTimePicker) return;
    const sVal = startTimePicker.getValue();
    const eVal = endTimePicker.getValue();
    if (sVal && eVal && timeStrToMins(eVal) > timeStrToMins(sVal)) {
      bookingDrawerTitle.innerHTML = `<iconify-icon icon="mdi:bookmark-plus"></iconify-icon> Request ${activeBookingRoom.room_name} (${formatTimeLabel12h(sVal)} – ${formatTimeLabel12h(eVal)})`;
    }
  }

  function validateStartAndSyncEnd(autoAdjustEnd = true) {
    if (!startTimePicker || !activeBookingRoom || !activeBookingDate) return false;
    const startStr = startTimePicker.getValue();
    if (!startStr) {
      startTimePicker.setError("Select a valid Start Time.");
      return false;
    }

    const startMins = timeStrToMins(startStr);
    if (startMins < 7 * 60 || startMins >= 21 * 60) {
      startTimePicker.setError("Start time must be between 7:00 AM and 8:59 PM.");
      return false;
    }

    if (isTimeSlotPassed(activeBookingDate, startStr)) {
      startTimePicker.setError("That time has already passed.");
      return false;
    }

    const intervals = getOpenIntervalsForRoom(activeBookingRoom, activeBookingDate);
    const matchingInterval = intervals.find(([sM, eM]) => sM <= startMins && startMins < eM);
    if (!matchingInterval) {
      startTimePicker.setError("That time conflicts with a scheduled class.");
      return false;
    }

    startTimePicker.setError("");

    if (autoAdjustEnd && endTimePicker) {
      const curEndStr = endTimePicker.getValue();
      const curEndMins = curEndStr ? timeStrToMins(curEndStr) : -1;
      if (curEndMins <= startMins || curEndMins > matchingInterval[1]) {
        endTimePicker.setValue(minsToTimeStr(matchingInterval[1]));
      }
    }

    updateBookingDrawerHeader();
    return true;
  }

  function validateEndTime() {
    if (!endTimePicker || !startTimePicker || !activeBookingRoom || !activeBookingDate) return false;
    const startStr = startTimePicker.getValue();
    const endStr = endTimePicker.getValue();
    if (!startStr || !endStr) return false;

    const startMins = timeStrToMins(startStr);
    const endMins = timeStrToMins(endStr);

    const intervals = getOpenIntervalsForRoom(activeBookingRoom, activeBookingDate);
    const containingInterval = intervals.find(([sM, eM]) => sM <= startMins && startMins < eM);
    if (!containingInterval) {
      endTimePicker.setError("Select a valid open Start Time first.");
      return false;
    }

    if (endMins <= startMins) {
      endTimePicker.setError("End time must be later than Start Time.");
      return false;
    }

    if (endMins > 21 * 60) {
      endTimePicker.setError("End time cannot be later than 9:00 PM.");
      return false;
    }

    if (endMins > containingInterval[1]) {
      endTimePicker.setError(
        `Must end on or before ${formatTimeLabel12h(minsToTimeStr(containingInterval[1]))}.`
      );
      return false;
    }

    endTimePicker.setError("");
    updateBookingDrawerHeader();
    return true;
  }

  if (startTimePicker) {
    startTimePicker.onChange(() => {
      if (validateStartAndSyncEnd(true)) {
        validateEndTime();
      }
    });
  }

  if (endTimePicker) {
    endTimePicker.onChange(() => {
      validateEndTime();
    });
  }

  if (reserveForm) {
    reserveForm.addEventListener("submit", (e) => {
      if (subjectInput && subjectInput.value.trim()) {
        subjectInput.value = formatSubjectCode(subjectInput.value);
      }
      if (startTimePicker && !validateStartAndSyncEnd(false)) {
        e.preventDefault();
        startTimePicker.focus();
        return;
      }
      if (endTimePicker && !validateEndTime()) {
        e.preventDefault();
        endTimePicker.focus();
      }
    });
  }

  const MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
  ];
  const MONTH_SHORT = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
  ];

  function renderCalendarTitlePicker() {
    if (!monthLabel) return;

    monthLabel.style.position = "relative";

    const nowParts = getEffectiveNow().date.split("-").map(Number);
    const realYear = nowParts[0] || currentYear;
    const realMonth = nowParts[1] || currentMonth;
    let pickerYear = currentYear;

    const triggerBtn = document.createElement("button");
    triggerBtn.type = "button";
    triggerBtn.className = "cal-title-picker-btn";
    triggerBtn.setAttribute("aria-expanded", "false");
    triggerBtn.title = "Click to jump to any month or year";
    triggerBtn.innerHTML = `
      <span>${MONTH_NAMES[currentMonth - 1]} ${currentYear}</span>
      <iconify-icon icon="mdi:chevron-down" width="22"></iconify-icon>
    `;

    const popover = document.createElement("div");
    popover.className = "cal-month-popover";
    popover.style.display = "none";

    const minYear = Math.min(2020, currentYear);
    const maxYear = Math.max(2036, realYear + 10, currentYear + 5);

    function buildPopoverContent() {
      popover.innerHTML = "";

      const yearBar = document.createElement("div");
      yearBar.className = "cal-popover-year-bar";

      const prevYrBtn = document.createElement("button");
      prevYrBtn.type = "button";
      prevYrBtn.className = "cal-popover-year-nav";
      prevYrBtn.textContent = "‹";
      prevYrBtn.title = "Previous Year";
      prevYrBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (pickerYear > minYear) {
          pickerYear -= 1;
          buildPopoverContent();
        }
      });

      const yearSelect = document.createElement("select");
      yearSelect.className = "cal-popover-year-select";
      yearSelect.setAttribute("aria-label", "Select Year");
      for (let y = minYear; y <= maxYear; y++) {
        const opt = document.createElement("option");
        opt.value = String(y);
        opt.textContent = String(y);
        if (y === pickerYear) opt.selected = true;
        yearSelect.appendChild(opt);
      }
      yearSelect.addEventListener("click", (e) => e.stopPropagation());
      yearSelect.addEventListener("change", (e) => {
        e.stopPropagation();
        pickerYear = parseInt(yearSelect.value, 10);
        buildPopoverContent();
      });

      const nextYrBtn = document.createElement("button");
      nextYrBtn.type = "button";
      nextYrBtn.className = "cal-popover-year-nav";
      nextYrBtn.textContent = "›";
      nextYrBtn.title = "Next Year";
      nextYrBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (pickerYear < maxYear) {
          pickerYear += 1;
          buildPopoverContent();
        }
      });

      yearBar.appendChild(prevYrBtn);
      yearBar.appendChild(yearSelect);
      yearBar.appendChild(nextYrBtn);
      popover.appendChild(yearBar);

      const mGrid = document.createElement("div");
      mGrid.className = "cal-popover-month-grid";

      MONTH_SHORT.forEach((shortLabel, idx) => {
        const mNum = idx + 1;
        const mBtn = document.createElement("button");
        mBtn.type = "button";
        mBtn.className = "cal-popover-month-btn";
        if (pickerYear === currentYear && mNum === currentMonth) {
          mBtn.classList.add("active");
        }
        if (pickerYear === realYear && mNum === realMonth) {
          mBtn.classList.add("current-real");
        }
        mBtn.textContent = shortLabel;

        mBtn.addEventListener("click", async (e) => {
          e.stopPropagation();
          currentYear = pickerYear;
          currentMonth = mNum;
          popover.style.display = "none";
          triggerBtn.setAttribute("aria-expanded", "false");
          await fetchBookedDatesForMonth(currentYear, currentMonth);
          renderCalendar();
        });

        mGrid.appendChild(mBtn);
      });

      popover.appendChild(mGrid);
    }

    buildPopoverContent();

    triggerBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = popover.style.display === "none";
      if (willOpen) {
        pickerYear = currentYear;
        buildPopoverContent();
        popover.style.display = "block";
        triggerBtn.setAttribute("aria-expanded", "true");
      } else {
        popover.style.display = "none";
        triggerBtn.setAttribute("aria-expanded", "false");
      }
    });

    popover.addEventListener("click", (e) => e.stopPropagation());

    monthLabel.innerHTML = "";
    monthLabel.appendChild(triggerBtn);
    monthLabel.appendChild(popover);
  }

  document.addEventListener("click", () => {
    const pop = document.querySelector(".cal-month-popover");
    const btn = document.querySelector(".cal-title-picker-btn");
    if (pop) pop.style.display = "none";
    if (btn) btn.setAttribute("aria-expanded", "false");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const pop = document.querySelector(".cal-month-popover");
      const btn = document.querySelector(".cal-title-picker-btn");
      if (pop) pop.style.display = "none";
      if (btn) btn.setAttribute("aria-expanded", "false");
    }
  });

  function renderCalendar() {
    ensureUniformCalendarGridStyles();
    renderCalendarTitlePicker();
    const effectiveTodayStr = getEffectiveNow().date;

    const firstWeekday = new Date(currentYear, currentMonth - 1, 1).getDay();
    const daysInMonth = new Date(currentYear, currentMonth, 0).getDate();

    calendarGrid.innerHTML = "";

    for (let i = 0; i < firstWeekday; i++) {
      const emptyCell = document.createElement("div");
      emptyCell.className = "calendar-day empty";
      emptyCell.setAttribute("aria-hidden", "true");
      calendarGrid.appendChild(emptyCell);
    }

    for (let day = 1; day <= daysInMonth; day++) {
      const mm = String(currentMonth).padStart(2, "0");
      const dd = String(day).padStart(2, "0");
      const isoDate = `${currentYear}-${mm}-${dd}`;
      const isToday = isoDate === effectiveTodayStr;

      const cell = document.createElement("button");
      cell.type = "button";
      cell.className = "calendar-day" + (isToday ? " today" : "");
      cell.style.cssText =
        "display:flex;flex-direction:column;justify-content:space-between;align-items:flex-start;min-height:84px;padding:0.55rem 0.65rem;text-align:left;cursor:pointer;";

      const numSpan = document.createElement("span");
      numSpan.className = "calendar-day-num";
      numSpan.textContent = String(day);
      if (isToday) {
        numSpan.style.cssText =
          "width:28px;height:28px;border-radius:50%;background:var(--maroon,#7b1113);color:#ffffff;display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:0.9rem;";
      } else {
        numSpan.style.cssText = "color:#1f2937;font-weight:700;font-size:0.95rem;";
      }
      cell.appendChild(numSpan);

      if (bookedDates.has(isoDate)) {
        const badge = document.createElement("span");
        badge.className = "booked-pill";
        badge.textContent = "Scheduled";
        badge.style.cssText =
          "align-self:center;background:#dcfce7;color:#15803d;font-size:0.72rem;font-weight:700;padding:0.18rem 0.65rem;border-radius:999px;";
        cell.appendChild(badge);
      }

      cell.addEventListener("click", () => openDateModal(isoDate));
      calendarGrid.appendChild(cell);
    }

    const totalRenderedSoFar = firstWeekday + daysInMonth;
    const trailingEmpty = (7 - (totalRenderedSoFar % 7)) % 7;
    for (let i = 0; i < trailingEmpty; i++) {
      const emptyCell = document.createElement("div");
      emptyCell.className = "calendar-day empty";
      emptyCell.setAttribute("aria-hidden", "true");
      calendarGrid.appendChild(emptyCell);
    }
  }

  async function fetchBookedDatesForMonth(year, month) {
    try {
      const res = await fetch(`/api/schedules/booked-dates?year=${year}&month=${month}`);
      if (!res.ok) return;
      const data = await res.json();
      bookedDates = new Set(data.booked_dates || []);
    } catch (_) {}
  }

  if (prevMonthBtn) {
    prevMonthBtn.addEventListener("click", async () => {
      currentMonth -= 1;
      if (currentMonth < 1) {
        currentMonth = 12;
        currentYear -= 1;
      }
      await fetchBookedDatesForMonth(currentYear, currentMonth);
      renderCalendar();
    });
  }

  if (nextMonthBtn) {
    nextMonthBtn.addEventListener("click", async () => {
      currentMonth += 1;
      if (currentMonth > 12) {
        currentMonth = 1;
        currentYear += 1;
      }
      await fetchBookedDatesForMonth(currentYear, currentMonth);
      renderCalendar();
    });
  }

  if (todayBtn) {
    todayBtn.addEventListener("click", async () => {
      const [y, m] = getEffectiveNow().date.split("-").map(Number);
      currentYear = y;
      currentMonth = m;
      await fetchBookedDatesForMonth(currentYear, currentMonth);
      renderCalendar();
    });
  }

  function closeModal() {
    if (!modalBackdrop) return;
    modalBackdrop.classList.remove("open");
    modalBackdrop.setAttribute("aria-hidden", "true");
    activeModalDate = null;
    activeBookingRoom = null;
    activeBookingDate = null;
    if (bookingDrawer) {
      bookingDrawer.style.display = "none";
    }
  }

  if (closeModalBtn) {
    closeModalBtn.addEventListener("click", closeModal);
  }
  if (modalBackdrop) {
    modalBackdrop.addEventListener("click", (e) => {
      if (e.target === modalBackdrop) closeModal();
    });
  }
  if (cancelBookingDrawerBtn && bookingDrawer) {
    cancelBookingDrawerBtn.addEventListener("click", () => {
      bookingDrawer.style.display = "none";
      activeBookingRoom = null;
      activeBookingDate = null;
    });
  }

  function openBookingDrawer(room, targetDateStr, clickedStartTimeStr) {
    if (!canReserve) return;
    if (!bookingDrawer || !bookClassroomId || !bookReservationDate || !startTimePicker || !endTimePicker) return;
    const clickedSlot = room.slots.find((s) => s.start_time === clickedStartTimeStr);
    if (!clickedSlot || !clickedSlot.is_available || isTimeSlotPassed(targetDateStr, clickedStartTimeStr)) {
      return;
    }

    activeBookingRoom = room;
    activeBookingDate = targetDateStr;

    bookClassroomId.value = String(room.id);
    bookReservationDate.value = targetDateStr;

    startTimePicker.setValue(clickedStartTimeStr);
    endTimePicker.setValue(clickedSlot.end_time);
    updateBookingDrawerHeader();

    bookingDrawer.style.display = "block";
    bookingDrawer.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function createRoomAccordionHeader(roomName, badgeText, badgeStyle, isOpen) {
    const headerBtn = document.createElement("button");
    headerBtn.type = "button";
    headerBtn.className = "room-accordion-trigger";
    headerBtn.style.cssText =
      "width:100%;background:var(--maroon,#7b1113);color:#ffffff;border:none;padding:0.85rem 1.15rem;display:flex;align-items:center;justify-content:space-between;cursor:pointer;font-size:1rem;font-weight:700;text-align:left;";

    headerBtn.innerHTML = `
      <span style="display:flex;align-items:center;gap:0.55rem;color:#ffffff;">
        <iconify-icon icon="mdi:door" width="20"></iconify-icon>
        <span>${roomName}</span>
      </span>
      <span style="display:flex;align-items:center;gap:0.65rem;">
        <span style="${badgeStyle}">${badgeText}</span>
        <iconify-icon icon="mdi:chevron-down" width="20" class="accordion-chevron" style="transition:transform 0.2s;transform:${isOpen ? "rotate(180deg)" : "rotate(0deg)"};"></iconify-icon>
      </span>
    `;
    return headerBtn;
  }

  function formatScheduleDisplayHtml(item) {
    const rawPurpose = item.purpose || "";
    const bracketMatch = rawPurpose.match(/\[([^\]]+)\]/);
    const semesterText = (item.semester_label || (bracketMatch ? bracketMatch[1] : "")).trim();
    const cleanSection = rawPurpose.replace(/\s*\[.*?\]\s*/g, "").trim();
    const subjText = formatSubjectCode(item.subject_code || "");

    const detailParts = [];
    if (subjText) detailParts.push(subjText);
    if (cleanSection && cleanSection.toUpperCase() !== subjText.toUpperCase()) {
      detailParts.push(cleanSection);
    }
    if (item.instructor_name) {
      detailParts.push(item.instructor_name);
    }

    const semHtml = semesterText
      ? `<div style="font-size:0.72rem;font-weight:800;letter-spacing:0.04em;text-transform:uppercase;color:#7f1d1d;line-height:1.25;">${semesterText}</div>`
      : "";
    const lineHtml = `<div style="font-size:0.9rem;font-weight:700;color:#991b1b;margin-top:${semesterText ? "2px" : "0"};">${detailParts.join(" | ")}</div>`;
    return `${semHtml}${lineHtml}`;
  }

  function createOfficialEvsuBadge() {
    const evsuBadge = document.createElement("span");
    evsuBadge.style.cssText =
      "flex-shrink:0;white-space:nowrap;background:#fef3c7;color:#92400e;border:1px solid #fcd34d;padding:0.35rem 0.75rem;border-radius:6px;font-weight:700;font-size:0.8rem;display:inline-flex;align-items:center;gap:0.3rem;";
    evsuBadge.title = "Official EVSU system-generated semester schedule (non-voidable)";
    evsuBadge.innerHTML = `<iconify-icon icon="mdi:shield-lock-outline"></iconify-icon> Official EVSU`;
    return evsuBadge;
  }

  function renderInstructorRooms(rooms, targetDateStr) {
    if (!roomAccordionContainer) return;
    roomAccordionContainer.innerHTML = "";

    rooms.forEach((room) => {
      const isOpen = false;
      const openSlots = room.slots.filter(
        (s) => s.is_available && !(s.is_passed || isTimeSlotPassed(targetDateStr, s.start_time))
      );
      const totalOpenMins = openSlots.reduce((sum, s) => {
        const diff = timeStrToMins(s.end_time) - timeStrToMins(s.start_time);
        return sum + Math.max(0, diff);
      }, 0);
      const openHrsRoundedUp = Math.ceil(totalOpenMins / 60);
      const isFullDayOpen =
        room.slots.length === 1 &&
        openSlots.length === 1 &&
        openSlots[0].start_time === "07:00" &&
        openSlots[0].end_time === "21:00";

      const item = document.createElement("div");
      item.className = "room-accordion-item" + (isOpen ? " open" : "");
      item.style.cssText =
        "border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;margin-bottom:0.75rem;background:#ffffff;";

      const pillStyle =
        "background:rgba(255,255,255,0.18);color:#ffffff;padding:0.24rem 0.75rem;border-radius:999px;font-size:0.78rem;font-weight:700;";
      const headerBadgeText = isFullDayOpen
        ? "Open All Day"
        : `${openHrsRoundedUp}/14 Hrs Open`;
      const headerBtn = createRoomAccordionHeader(
        room.room_name,
        headerBadgeText,
        pillStyle,
        isOpen
      );

      const bodyDiv = document.createElement("div");
      bodyDiv.className = "room-accordion-body";
      bodyDiv.style.cssText = `padding:0.85rem;display:${isOpen ? "flex" : "none"};flex-direction:column;gap:0.55rem;background:#ffffff;`;

      room.slots.forEach((slot) => {
        const passed = slot.is_passed || isTimeSlotPassed(targetDateStr, slot.start_time);
        const row = document.createElement("div");

        if (!slot.is_available && slot.booking_status === "own_pending") {
          row.className = "hourly-slot-row pending";
          row.style.cssText =
            "display:flex;align-items:center;justify-content:space-between;gap:1rem;padding:0.72rem 1rem;border:1px solid #fde68a;border-left:4px solid #d97706;border-radius:8px;background:#fffbeb;";
          row.innerHTML = `
            <div style="display:flex;flex-direction:column;gap:4px;flex:1;min-width:0;">
              <span style="color:#111827;font-weight:700;">${slot.label}</span>
              <span style="color:#b45309;font-weight:600;font-size:0.9rem;">
                Your Pending Request: ${formatSubjectCode(slot.subject_code || "")}
              </span>
            </div>
          `;
        } else if (!slot.is_available) {
          row.className = "hourly-slot-row booked";
          row.style.cssText =
            "display:flex;align-items:center;justify-content:space-between;gap:1rem;padding:0.72rem 1rem;border:1px solid #fecaca;border-left:4px solid var(--maroon,#7b1113);border-radius:8px;background:#fef2f2;";

          const leftCol = document.createElement("div");
          leftCol.style.cssText = "display:flex;flex-direction:column;gap:4px;flex:1;min-width:0;";
          leftCol.innerHTML = `
            <span style="color:#111827;font-weight:700;">${slot.label}</span>
            <div style="min-width:0;">${formatScheduleDisplayHtml(slot)}</div>
          `;
          row.appendChild(leftCol);

          if (slot.is_evsu_official) {
            row.appendChild(createOfficialEvsuBadge());
          }
        } else if (passed) {
          row.className = "hourly-slot-row passed";
          row.style.cssText =
            "display:flex;align-items:center;justify-content:space-between;gap:1rem;padding:0.72rem 1rem;border:1px solid #e5e7eb;border-radius:8px;background:#f9fafb;opacity:0.75;";
          row.innerHTML = `
            <div style="display:flex;flex-direction:column;gap:4px;flex:1;min-width:0;">
              <span style="color:#6b7280;font-weight:700;">${slot.label}</span>
              <span style="color:#9ca3af;font-size:0.88rem;">Time Passed</span>
            </div>
          `;
        } else {
          row.className = "hourly-slot-row available";
          row.style.cssText =
            "display:flex;align-items:center;justify-content:space-between;gap:1rem;padding:0.72rem 1rem;border:1px solid #d1fae5;border-left:4px solid #15803d;border-radius:8px;background:#ffffff;";

          const isWholeDaySlot = slot.start_time === "07:00" && slot.end_time === "21:00";
          const baseStatusText = isWholeDaySlot
            ? "Open All Day · No classes scheduled"
            : "Vacant · Available to Request";
          const competingNote =
            slot.pending_count && slot.pending_count > 0
              ? `${baseStatusText} (${slot.pending_count} competing request${slot.pending_count > 1 ? "s" : ""})`
              : baseStatusText;

          const leftGroup = document.createElement("div");
          leftGroup.style.cssText = "display:flex;flex-direction:column;gap:4px;flex:1;min-width:0;";
          leftGroup.innerHTML = `
            <span style="color:#111827;font-weight:700;">${slot.label}</span>
            <span style="color:#15803d;font-weight:600;font-size:0.88rem;">${competingNote}</span>
          `;

          const reqBtn = document.createElement("button");
          reqBtn.type = "button";
          reqBtn.style.whiteSpace = "nowrap";

          if (canReserve) {
            reqBtn.className = "btn btn-primary btn-sm";
            reqBtn.innerHTML = `<iconify-icon icon="mdi:plus-circle-outline"></iconify-icon> Request Schedule`;
            reqBtn.addEventListener("click", () => openBookingDrawer(room, targetDateStr, slot.start_time));
          } else {
            reqBtn.className = "btn btn-sm";
            reqBtn.disabled = true;
            reqBtn.setAttribute("aria-disabled", "true");
            reqBtn.title = "Reservation requests are disabled by the Master Administrator.";
            reqBtn.style.cssText =
              "white-space:nowrap;background-color:#cbd5e1;color:#64748b;border:1px solid #cbd5e1;cursor:not-allowed;opacity:0.75;";
            reqBtn.innerHTML = `<iconify-icon icon="mdi:calendar-remove"></iconify-icon> Request Disabled`;
          }

          row.appendChild(leftGroup);
          row.appendChild(reqBtn);
        }

        bodyDiv.appendChild(row);
      });

      headerBtn.addEventListener("click", () => {
        const nowOpen = item.classList.toggle("open");
        bodyDiv.style.display = nowOpen ? "flex" : "none";
        const chev = headerBtn.querySelector(".accordion-chevron");
        if (chev) {
          chev.style.transform = nowOpen ? "rotate(180deg)" : "rotate(0deg)";
        }
      });

      item.appendChild(headerBtn);
      item.appendChild(bodyDiv);
      roomAccordionContainer.appendChild(item);
    });
  }

  async function voidReservationFromModal(reservationId, targetDateStr, roomNameToKeepOpen) {
    if (!reservationId) return;
    const confirmed = window.confirm("Void this approved reservation and free the room slot?");
    if (!confirmed) return;

    try {
      const res = await fetch(`/api/admin/reservations/${encodeURIComponent(reservationId)}/void`, {
        method: "POST",
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.ok === false) {
        window.alert(data.detail || "Unable to void reservation.");
        return;
      }

      try {
        localStorage.setItem("evsu_reservation_sync", String(Date.now()));
      } catch (_) {}

      await fetchBookedDatesForMonth(currentYear, currentMonth);
      renderCalendar();
      if (targetDateStr) {
        await openDateModal(targetDateStr, roomNameToKeepOpen);
      }
    } catch (_) {
      window.alert("Network error while voiding reservation.");
    }
  }

  function renderPublicRooms(rooms, targetDateStr = activeModalDate, openRoomName = null) {
    if (!roomAccordionContainer) return;
    roomAccordionContainer.innerHTML = "";

    rooms.forEach((room) => {
      const isOpen = openRoomName !== null && room.room_name === openRoomName;
      const schedules = room.schedules || [];
      const item = document.createElement("div");
      item.className = "room-accordion-item" + (isOpen ? " open" : "");
      item.style.cssText =
        "border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;margin-bottom:0.75rem;background:#ffffff;";

      const pillStyle =
        "background:rgba(255,255,255,0.18);color:#ffffff;padding:0.24rem 0.75rem;border-radius:999px;font-size:0.78rem;font-weight:700;";
      const badgeLabel =
        schedules.length > 0 ? `${schedules.length} Class${schedules.length > 1 ? "es" : ""}` : "Open All Day";
      const headerBtn = createRoomAccordionHeader(room.room_name, badgeLabel, pillStyle, isOpen);

      const bodyDiv = document.createElement("div");
      bodyDiv.className = "room-accordion-body";
      bodyDiv.style.cssText = `padding:0.85rem;display:${isOpen ? "flex" : "none"};flex-direction:column;gap:0.55rem;background:#ffffff;`;

      if (schedules.length === 0) {
        bodyDiv.innerHTML = `<p class="muted" style="padding:0.4rem 0;margin:0;">No classes scheduled for this room on this date.</p>`;
      } else {
        schedules.forEach((s) => {
          const row = document.createElement("div");
          row.className = "hourly-slot-row booked";
          row.style.cssText =
            "display:flex;align-items:center;justify-content:space-between;gap:1rem;padding:0.72rem 1rem;border:1px solid #fecaca;border-left:4px solid var(--maroon,#7b1113);border-radius:8px;background:#fef2f2;";

          const leftGroup = document.createElement("div");
          leftGroup.style.cssText = "display:flex;flex-direction:column;gap:4px;flex:1;min-width:0;";
          leftGroup.innerHTML = `
            <span style="color:#111827;font-weight:700;">${s.time_label || `${s.start_time} – ${s.end_time}`}</span>
            <div style="min-width:0;">${formatScheduleDisplayHtml(s)}</div>
          `;
          row.appendChild(leftGroup);

          const reservationId = s.id ?? s.reservation_id;
          if (s.is_evsu_official) {
            row.appendChild(createOfficialEvsuBadge());
          } else if (isAdmin && reservationId) {
            const voidBtn = document.createElement("button");
            voidBtn.type = "button";
            voidBtn.className = "btn btn-danger btn-sm";
            voidBtn.style.cssText =
              "flex-shrink:0;white-space:nowrap;background:#dc2626;color:#ffffff;border:none;padding:0.42rem 0.85rem;border-radius:6px;font-weight:700;font-size:0.84rem;cursor:pointer;display:inline-flex;align-items:center;gap:0.3rem;";
            voidBtn.innerHTML = `<iconify-icon icon="mdi:cancel"></iconify-icon> Void`;
            voidBtn.addEventListener("click", () =>
              voidReservationFromModal(reservationId, targetDateStr, room.room_name)
            );
            row.appendChild(voidBtn);
          }

          bodyDiv.appendChild(row);
        });
      }

      headerBtn.addEventListener("click", () => {
        const nowOpen = item.classList.toggle("open");
        bodyDiv.style.display = nowOpen ? "flex" : "none";
        const chev = headerBtn.querySelector(".accordion-chevron");
        if (chev) {
          chev.style.transform = nowOpen ? "rotate(180deg)" : "rotate(0deg)";
        }
      });

      item.appendChild(headerBtn);
      item.appendChild(bodyDiv);
      roomAccordionContainer.appendChild(item);
    });
  }

  async function openDateModal(isoDate, openRoomName = null) {
    if (!modalBackdrop || !roomAccordionContainer) return;
    activeModalDate = isoDate;
    activeBookingRoom = null;
    activeBookingDate = null;
    if (bookingDrawer) bookingDrawer.style.display = "none";

    if (modalDateHeading) {
      modalDateHeading.textContent = "Loading schedules...";
    }
    roomAccordionContainer.innerHTML = `<p class="muted">Fetching room availability...</p>`;
    modalBackdrop.classList.add("open");
    modalBackdrop.setAttribute("aria-hidden", "false");

    const endpoint =
      mode === "instructor"
        ? `/api/instructor/schedules/hourly?target_date=${encodeURIComponent(isoDate)}`
        : `/api/schedules/by-date?target_date=${encodeURIComponent(isoDate)}`;

    try {
      const res = await fetch(endpoint);
      if (!res.ok) throw new Error("Failed to load schedules");
      const data = await res.json();

      if (data.server_now) {
        syncServerClock(data.server_now);
      }
      if (modalDateHeading) {
        modalDateHeading.textContent = data.formatted_date || isoDate;
      }

      activeModalRooms = data.rooms || [];
      if (mode === "instructor") {
        renderInstructorRooms(activeModalRooms, isoDate);
      } else {
        renderPublicRooms(activeModalRooms, isoDate, openRoomName);
      }
    } catch (_) {
      roomAccordionContainer.innerHTML = `<div class="alert alert-danger">Unable to load room availability right now.</div>`;
    }
  }

  // Keep calendar in sync if a reservation is voided/approved in another tab (e.g. /admin/requests)
  window.addEventListener("storage", async (e) => {
    if (e.key === "evsu_reservation_sync") {
      await fetchBookedDatesForMonth(currentYear, currentMonth);
      renderCalendar();
      if (activeModalDate && modalBackdrop && modalBackdrop.classList.contains("open")) {
        await openDateModal(activeModalDate);
      }
    }
  });

  setInterval(() => {
    if (
      mode === "instructor" &&
      activeModalDate &&
      modalBackdrop &&
      modalBackdrop.classList.contains("open") &&
      activeModalRooms.length > 0
    ) {
      renderInstructorRooms(activeModalRooms, activeModalDate);
    }
  }, 30000);

  renderCalendar();
});