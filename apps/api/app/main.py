"""FastAPI application entry point."""

from fastapi import FastAPI

from .api.v1 import retrieve as retrieve_router

app = FastAPI(
    title="Stroke PT Clinical Decision Support API",
    version="0.2.0",
    description="Phase 0: corpus retrieval. Phase 1 auth/patient routes load when dependencies are available.",
)

app.include_router(retrieve_router.router)

try:
    from .api.v1 import patients as patients_router
    from .api.v1 import assessments as assessments_router
    app.include_router(patients_router.router)
    app.include_router(assessments_router.router)
except ImportError:
    pass


@app.get("/v1/health")
async def health():
    return {"status": "ok", "phase": "0", "retrieval": True}
