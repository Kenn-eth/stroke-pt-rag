"""Assessment entry endpoints.

Phase 1: standardized assessment entry with trend queries. No AI.
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..core.auth import get_current_user, require_role
from ..core.config import get_settings
from ..db.repositories import AssessmentRepository, user_client
from ..schemas.assessments import AssessmentCreate, AssessmentRead, AssessmentList, AssessmentTrend

router = APIRouter(prefix="/assessments", tags=["assessments"])
settings = get_settings()


@router.post("", response_model=AssessmentRead, status_code=status.HTTP_201_CREATED)
async def create_assessment(
    payload: AssessmentCreate,
    user: dict[str, Any] = Depends(require_role(["clinician", "curator", "admin"])),
) -> Any:
    client = user_client(user["access_token"])
    repo = AssessmentRepository(client)
    return repo.create(
        patient_id=payload.patient_id,
        data=payload.model_dump(exclude={"patient_id"}),
        assessor_id=UUID(user["user_id"]),
    )


@router.get("", response_model=AssessmentList)
async def list_assessments(
    patient_id: UUID,
    measure_type: str | None = Query(None),
    user: dict[str, Any] = Depends(
        require_role(["clinician", "curator", "admin", "viewer"])
    ),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Any:
    client = user_client(user["access_token"])
    repo = AssessmentRepository(client)
    items = repo.list_for_patient(patient_id, measure_type=measure_type, limit=limit, offset=offset)
    return {"items": items, "total": len(items)}


@router.get("/trend", response_model=AssessmentTrend)
async def get_assessment_trend(
    patient_id: UUID,
    measure_type: str,
    user: dict[str, Any] = Depends(
        require_role(["clinician", "curator", "admin", "viewer"])
    ),
) -> Any:
    client = user_client(user["access_token"])
    repo = AssessmentRepository(client)
    values = repo.get_trend(patient_id, measure_type)
    return {"measure_type": measure_type, "values": values}
