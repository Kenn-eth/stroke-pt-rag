"""Tests for auth middleware and health endpoint (Phase 1: no AI)."""

from uuid import uuid4


class TestHealth:
    def test_health_endpoint(self, test_client):
        test_client_app, _, _ = test_client
        test_client_app.dependency_overrides.clear()

        response = test_client_app.get("/v1/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert data["phase"] == "1"
        assert data["ai_enabled"] is False


class TestAuthMiddleware:
    def test_missing_token_returns_none(self):
        """get_current_user returns None when no Authorization header."""
        import asyncio

        from app.main import get_current_user

        result = asyncio.run(get_current_user(None))
        assert result is None

    def test_extract_user_context(self):
        """extract_user_context pulls role and site_id from claims."""
        from app.core.auth import extract_user_context

        claims = {
            "sub": str(uuid4()),
            "email": "pt@clinic.example",
            "role": "clinician",
            "site_id": str(uuid4()),
        }
        context = extract_user_context(claims)
        assert context["user_id"] == claims["sub"]
        assert context["email"] == claims["email"]
        assert context["role"] == "clinician"
        assert context["site_id"] == claims["site_id"]

    def test_extract_user_context_defaults_to_viewer(self):
        """Missing role defaults to viewer."""
        from app.core.auth import extract_user_context

        claims = {"sub": str(uuid4()), "email": "pt@clinic.example"}
        context = extract_user_context(claims)
        assert context["role"] == "viewer"
