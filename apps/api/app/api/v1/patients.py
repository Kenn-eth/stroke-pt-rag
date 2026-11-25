"""Patient CRUD endpoints.

Phase 1: patient intake (create, list, get). No AI.
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..core.auth import get_current_user, require_role
from ..core.config import get_settings
from ..db.repositories import PatientRepository, user_client
from ..schemas.patients import PatientCreate, PatientRead, PatientList

router = APIRouter(prefix="/patients", tags=["patients"])
settings = get_settings()


@router.post("", response_model=PatientRead, status_code=status.HTTP_201_CREATED)
async def create_patient(
    payload: PatientCreate,
    user: dict[str, Any] = Depends(require_role(["clinician", "curator", "admin"])),
) -> Any:
    client = user_client(user["access_token"])
    repo = PatientRepository(client)
    return repo.create(
        site_id=payload.site_id,
        data=payload.model_dump(exclude={"site_id"}),
        actor_id=UUID(user["user_id"]),
    )


@router.get("", response_model=PatientList)
async def list_patients(
    user: dict[str, Any] = Depends(
        require_role(["clinician", "curator", "admin", "viewer"])
    ),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Any:
    client = user_client(user["access_token"])
    repo = PatientRepository(client)
    site_id = UUID(user["site_id"]) if user.get("site_id") else None
    items = repo.list_by_site(site_id, limit=limit, offset=offset)
    return {"items": items, "total": len(items)}


@router.get("/{patient_id}", response_model=PatientRead)
async def get_patient(
    patient_id: UUID,
    user: dict[str, Any] = Depends(
        require_role(["clinician", "curator", "admin", "viewer"])
    ),
) -> Any:
    client = user_client(user["access_token"])
    repo = PatientRepository(client)
    patient = repo.get(patient_id)
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    return patient
