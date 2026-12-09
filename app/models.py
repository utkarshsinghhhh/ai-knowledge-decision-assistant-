from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class RegisterIn(BaseModel):
    org_name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("org_name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("invalid email")
        return v


class LoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=180)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: str) -> str:
        return v.strip().lower()


class AskIn(BaseModel):
    token: str = Field(min_length=8, max_length=200)
    question: str = Field(min_length=0, max_length=2000)
