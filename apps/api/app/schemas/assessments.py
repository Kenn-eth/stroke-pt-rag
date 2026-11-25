"""Pydantic schemas for assessments."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict


class AssessmentBase(BaseModel):
    measure_type: str = Field(
        ...,
        pattern="^(nihss|mrs|barthel|fma_ue|fma_le|bbs|tug|mwt_10m|mwt_6m|mas|moca|arat)$",
    )
    value: float | None = None
    subscores: dict[str, Any] = Field(default_factory=dict)
    assessed_at: datetime


class AssessmentCreate(AssessmentBase):
    patient_id: UUID


class AssessmentUpdate(AssessmentBase):
    pass


class AssessmentRead(AssessmentBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    assessor_id: UUID | None = None
    created_at: datetime


class AssessmentList(BaseModel):
    items: list[AssessmentRead]
    total: int


class AssessmentTrend(BaseModel):
    measure_type: str
    values: list[dict[str, Any]]  # [{assessed_at, value}]
