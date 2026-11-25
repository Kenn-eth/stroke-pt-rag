"""Test configuration and fixtures for Phase 1 API tests."""

from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.auth import get_current_user, require_role


@pytest.fixture
def mock_supabase_client():
    """Mock a user-scoped Supabase client."""
    client = MagicMock(spec=[])
    table_mock = MagicMock()
    client.table.return_value = table_mock
    return client, table_mock


@pytest.fixture
def test_user_context():
    """A typical clinician user context."""
    return {
        "user_id": str(uuid4()),
        "email": "pt@clinic.example",
        "role": "clinician",
        "site_id": str(uuid4()),
        "access_token": "fake.valid.token",
    }


@pytest.fixture
def test_client(mock_supabase_client, monkeypatch, test_user_context):
    """FastAPI TestClient with supabase client mocked at all import sites."""
    client, table_mock = mock_supabase_client

    # Patch user_client wherever it's imported (endpoints import it directly)
    def mock_user_client(access_token: str):
        return client

    monkeypatch.setattr("app.db.repositories.user_client", mock_user_client)
    monkeypatch.setattr("app.api.v1.patients.user_client", mock_user_client)
    monkeypatch.setattr("app.api.v1.assessments.user_client", mock_user_client)

    # Default auth override: authenticated clinician
    async def mock_user():
        return dict(test_user_context)

    return TestClient(app), client, table_mock, mock_user


@pytest.fixture
def authed_client(test_client, monkeypatch):
    """TestClient with authentication override set to a clinician."""
    test_client_app, client, table_mock, mock_user = test_client
    monkeypatch.setattr(app, "dependency_overrides", {})
    test_client_app.dependency_overrides[get_current_user] = mock_user
    test_client_app.dependency_overrides[require_role(["clinician", "curator", "admin"])] = mock_user
    test_client_app.dependency_overrides[require_role(["clinician", "curator", "admin", "viewer"])] = mock_user
    yield test_client_app, client, table_mock
    test_client_app.dependency_overrides.clear()
