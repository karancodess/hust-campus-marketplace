"""Input contracts. Money is in RMB cents to avoid floating point rounding."""
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

class AccountCreate(BaseModel):
    student_id: str = Field(min_length=4, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    display_name: str = Field(min_length=2, max_length=80)
    dorm: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=128)

class Login(BaseModel):
    student_id: str = Field(min_length=4, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    password: str = Field(min_length=1, max_length=128)

class ListingCreate(BaseModel):
    mode: Literal["sale", "rent"]
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=2000)
    category: str = Field(min_length=2, max_length=50)
    condition: Literal["new", "like_new", "good", "used"]
    price_cents: int = Field(gt=0, le=100000000)
    deposit_cents: int = Field(default=0, ge=0, le=100000000)
    rules: str = Field(default="", max_length=1000)
    daily_start: str = "00:00"
    daily_end: str = "23:59"
    image_url: str | None = Field(default=None, max_length=512)
    receipt_url: str | None = Field(default=None, max_length=512)

    @field_validator("image_url", "receipt_url")
    @classmethod
    def local_upload_only(cls, value):
        import re
        if value is not None and not re.fullmatch(r"/(uploads|api/receipts)/[a-f0-9]{32}\.(jpg|png|webp)", value):
            raise ValueError("Use an uploaded image URL")
        return value

    @field_validator("daily_start", "daily_end")
    @classmethod
    def valid_time(cls, value: str):
        import re
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("Expected HH:MM (24-hour time)")
        return value

    @model_validator(mode="after")
    def valid_rental(self):
        if self.mode == "rent":
            if not self.rules.strip():
                raise ValueError("Rental owner rules are required")
            if self.daily_start >= self.daily_end:
                raise ValueError("Rental available end must follow start")
        elif self.deposit_cents:
            raise ValueError("Sale listings cannot have a rental deposit")
        return self

class ListingView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    seller_id: int
    seller_name: str
    mode: str
    title: str
    description: str
    category: str
    condition: str
    dorm: str
    status: str
    price_cents: int
    deposit_cents: int
    rules: str
    daily_start: str
    daily_end: str
    image_url: str | None
    receipt_url: str | None
    created_at: datetime

class BidCreate(BaseModel):
    amount_cents: int = Field(gt=0, le=100000000)

class BookingCreate(BaseModel):
    start: datetime
    end: datetime
    accept_rules: bool

class InquiryCreate(BaseModel):
    message: str = Field(min_length=1, max_length=1000)

class CheckinCreate(BaseModel):
    note: str = Field(min_length=1, max_length=1000)
