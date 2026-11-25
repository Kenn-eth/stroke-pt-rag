"""Pydantic schemas for patients and assessments.

All patient-facing fields are de-identified by construction. No names, MRN,
phone numbers, or addresses enter this schema.
"""

from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict


class PatientBase(BaseModel):
    date_of_birth: date | None = None
    sex: str | None = Field(None, pattern="^(male|female|other|unknown)$")
    caregiver_availability: str | None = Field(
        None, pattern="^(none|part_time|full_time|unknown)$"
    )
    home_environment: dict[str, Any] = Field(default_factory=dict)
    consent_flags: dict[str, Any] = Field(default_factory=dict)


class PatientCreate(PatientBase):
    site_id: UUID


class PatientUpdate(PatientBase):
    pass


class PatientRead(PatientBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    site_id: UUID
    created_by: UUID | None = None
    created_at: str
    updated_at: str


class PatientList(BaseModel):
    items: list[PatientRead]
    total: int
