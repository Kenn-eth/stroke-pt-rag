"""Database repositories using supabase-py.

All operations go through a user-scoped Supabase client so RLS is enforced.
The service-role client is used only for admin/ingestion operations.
"""

from typing import Any
from uuid import UUID

from supabase import Client

from ..core.config import get_settings

_settings = get_settings()


def user_client(access_token: str) -> Client:
    """Create a user-scoped Supabase client (RLS enforced)."""
    from supabase import create_client

    return create_client(
        _settings.supabase_url,
        _settings.supabase_anon_key,
        headers={"Authorization": f"Bearer {access_token}"},
    )


def service_client() -> Client:
    """Create a service-role Supabase client (bypasses RLS). Backend only."""
    from supabase import create_client

    return create_client(
        _settings.supabase_url,
        _settings.supabase_service_role_key,
    )


class PatientRepository:
    def __init__(self, supabase: Client):
        self._db = supabase

    def create(self, site_id: UUID, data: dict[str, Any], actor_id: UUID | None = None) -> dict[str, Any]:
        payload = {
            "site_id": str(site_id),
            "created_by": str(actor_id) if actor_id else None,
            **data,
        }
        result = self._db.table("patients").insert(payload).execute()
        if not result.data:
            raise RuntimeError("Failed to create patient")
        return result.data[0]

    def get(self, patient_id: UUID) -> dict[str, Any] | None:
        result = (
            self._db.table("patients").select("*").eq("id", str(patient_id)).single().execute()
        )
        return result.data if result.data else None

    def list_by_site(self, site_id: UUID, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        result = (
            self._db.table("patients")
            .select("*")
            .eq("site_id", str(site_id))
            .range(offset, offset + limit - 1)
            .execute()
        )
        return result.data or []

    def update(self, patient_id: UUID, data: dict[str, Any]) -> dict[str, Any]:
        data["updated_at"] = "now()"
        result = (
            self._db.table("patients")
            .update(data)
            .eq("id", str(patient_id))
            .single()
            .execute()
        )
        if not result.data:
            raise RuntimeError("Failed to update patient")
        return result.data[0]


class AssessmentRepository:
    def __init__(self, supabase: Client):
        self._db = supabase

    def create(self, patient_id: UUID, data: dict[str, Any], assessor_id: UUID | None = None) -> dict[str, Any]:
        payload = {
            "patient_id": str(patient_id),
            "assessor_id": str(assessor_id) if assessor_id else None,
            **data,
        }
        result = self._db.table("assessments").insert(payload).execute()
        if not result.data:
            raise RuntimeError("Failed to create assessment")
        return result.data[0]

    def list_for_patient(
        self, patient_id: UUID, measure_type: str | None = None, limit: int = 100, offset: int = 0
    ) -> list[dict[str, Any]]:
        query = self._db.table("assessments").select("*").eq("patient_id", str(patient_id))
        if measure_type:
            query = query.eq("measure_type", measure_type)
        result = query.order("assessed_at", desc=True).range(offset, offset + limit - 1).execute()
        return result.data or []

    def get_trend(self, patient_id: UUID, measure_type: str) -> list[dict[str, Any]]:
        result = (
            self._db.table("assessments")
            .select("assessed_at, value")
            .eq("patient_id", str(patient_id))
            .eq("measure_type", measure_type)
            .order("assessed_at")
            .execute()
        )
        return result.data or []
