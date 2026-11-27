"""FastAPI application entry point.

Phase 1: Foundation — auth, roles, patient CRUD, assessment entry. No AI.
"""

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from .core.auth import verify_supabase_token, extract_user_context
from .core.config import get_settings
from .api.v1 import patients as patients_router
from .api.v1 import assessments as assessments_router
from .api.v1 import retrieve as retrieve_router

settings = get_settings()
security = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any] | None:
    """Extract and verify the current user from the Supabase JWT.

    Returns the user context dict including the raw access token so endpoints
    can create a user-scoped Supabase client (RLS enforced). Returns None when
    no Authorization header is present.
    """
    if credentials is None:
        return None

    token = credentials.credentials
    claims = await verify_supabase_token(token)
    context = extract_user_context(claims)
    context["access_token"] = token
    return context


def require_role(allowed_roles: list[str]):
    """Dependency factory: require one of the given roles."""

    async def checker(user: dict[str, Any] | None = Depends(get_current_user)) -> dict[str, Any]:
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient role. Required: {allowed_roles}",
            )
        return user

    return checker


app = FastAPI(
    title="Stroke PT Clinical Decision Support API",
    version="0.1.0",
    description="Phase 1: foundation — auth, patient management, assessment entry. No AI.",
)

app.include_router(patients_router.router)
app.include_router(assessments_router.router)
app.include_router(retrieve_router.router)


@app.get("/v1/health")
async def health():
    return {"status": "ok", "phase": "1", "ai_enabled": False}
