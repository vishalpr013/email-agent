from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, model_validator


class MeetingRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    attendees: list[EmailStr] = Field(min_length=1, max_length=25)
    start_at: datetime
    end_at: datetime

    @model_validator(mode="after")
    def validate_times(self) -> "MeetingRequest":
        if self.start_at.tzinfo is None or self.end_at.tzinfo is None:
            raise ValueError("start_at and end_at must include a timezone")
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be later than start_at")
        if self.start_at <= datetime.now(self.start_at.tzinfo):
            raise ValueError("start_at must be in the future")
        return self
