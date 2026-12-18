import re
from datetime import date, time
from typing import Optional
from pydantic import BaseModel, Field, field_validator, model_validator


def normalize_subject_code(raw: Optional[str]) -> str:
    """Standardizes subject codes like 'IT- 213', 'CCNA 313', or 'it 353a' into 'CCNA - 313'."""
    if not raw:
        return ""
    cleaned = re.sub(r"[<>\"';]", "", raw).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).upper()
    if not cleaned:
        return ""
    if "-" in cleaned:
        cleaned = re.sub(r"^([A-Z0-9]+)\s*-\s*(.+)$", r"\1 - \2", cleaned)
    else:
        cleaned = re.sub(r"^([A-Z]{2,10})\s*(\d+[A-Z0-9]*)$", r"\1 - \2", cleaned)
    return cleaned


class ReservationCreateSchema(BaseModel):
    classroom_id: int = Field(..., ge=1)
    reservation_date: date
    start_time: time
    end_time: time
    purpose: str = Field(..., min_length=3, max_length=255)
    subject_code: Optional[str] = Field(default="", max_length=50)
    description: Optional[str] = Field(default="", max_length=255)
    supporting_doc: Optional[str] = Field(default=None, max_length=255)

    @field_validator("subject_code")
    @classmethod
    def format_subject_code(cls, value: Optional[str]) -> str:
        return normalize_subject_code(value)

    @field_validator("purpose")
    @classmethod
    def sanitize_purpose(cls, value: str) -> str:
        cleaned = re.sub(r"[<>\"';]", "", value).strip()
        if len(cleaned) < 3:
            raise ValueError("Purpose must be at least 3 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def sanitize_description(cls, value: Optional[str]) -> str:
        if not value:
            return ""
        return re.sub(r"[<>\"';]", "", value).strip()

    @model_validator(mode="after")
    def validate_fields(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be strictly later than start time.")

        p_lower = self.purpose.strip().lower()

        if p_lower == "class":
            if len(self.subject_code or "") < 2:
                raise ValueError("Subject code is required when purpose is Class.")
        elif p_lower == "meeting":
            self.subject_code = ""
            if not self.supporting_doc:
                raise ValueError("Please attach a supporting document for Meeting requests.")
        elif p_lower == "other":
            if len(self.description or "") < 3:
                raise ValueError("Please provide a description when purpose is Other.")
            if not self.supporting_doc:
                raise ValueError("Please attach a supporting document for Other requests.")
            self.purpose = self.description
            self.subject_code = ""

        return self