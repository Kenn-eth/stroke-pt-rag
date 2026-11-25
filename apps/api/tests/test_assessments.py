"""Tests for assessment API endpoints (Phase 1: no AI)."""

from uuid import uuid4

import pytest


class TestAssessmentCreate:
    def test_create_assessment_success(self, test_client):
        test_client_app, client, table_mock = test_client

        insert_mock = MagicMock()
        insert_mock.execute.return_value = MagicMock(
            data=[{
                "id": str(uuid4()),
                "patient_id": str(uuid4()),
                "measure_type": "bbs",
                "value": 42.0,
                "subscores": {},
                "assessed_at": "2026-11-25T10:00:00",
                "assessor_id": None,
                "created_at": "2026-11-25T10:00:00",
            }]
        )
        table_mock.insert.return_value = insert_mock

        from app.core.auth import get_current_user, require_role

        async def mock_user():
            return {
                "user_id": str(uuid4()),
                "email": "pt@clinic.example",
                "role": "clinician",
                "site_id": str(uuid4()),
                "access_token": "fake.token",
            }

        test_client_app.dependency_overrides[get_current_user] = mock_user
        test_client_app.dependency_overrides[require_role(["clinician", "curator", "admin"])] = mock_user

        patient_id = str(uuid4())
        response = test_client_app.post(
            "/v1/assessments",
            json={
                "patient_id": patient_id,
                "measure_type": "bbs",
                "value": 42.0,
                "subscores": {},
                "assessed_at": "2026-11-25T10:00:00",
            },
        )

        assert response.status_code == 201, response.text
        data = response.json()
        assert data["measure_type"] == "bbs"
        assert data["value"] == 42.0

        test_client_app.dependency_overrides.clear()

    def test_create_assessment_invalid_measure_type(self, test_client):
        test_client_app, _, _ = test_client

        from app.core.auth import get_current_user, require_role
        from uuid import uuid4

        async def mock_user():
            return {
                "user_id": str(uuid4()),
                "email": "pt@clinic.example",
                "role": "clinician",
                "site_id": str(uuid4()),
                "access_token": "fake.token",
            }

        test_client_app.dependency_overrides[get_current_user] = mock_user
        test_client_app.dependency_overrides[require_role(["clinician", "curator", "admin"])] = mock_user

        response = test_client_app.post(
            "/v1/assessments",
            json={
                "patient_id": str(uuid4()),
                "measure_type": "not_a_real_measure",
                "value": 10.0,
                "assessed_at": "2026-11-25T10:00:00",
            },
        )
        assert response.status_code == 422, response.text

        test_client_app.dependency_overrides.clear()


class TestAssessmentList:
    def test_list_assessments_success(self, test_client):
        test_client_app, client, table_mock = test_client

        select_mock = MagicMock()
        select_mock.execute.return_value = MagicMock(data=[])
        table_mock.select.return_value = select_mock
        select_mock.eq.return_value = select_mock
        select_mock.order.return_value = select_mock
        select_mock.range.return_value = select_mock

        from app.core.auth import get_current_user, require_role
        from uuid import uuid4

        async def mock_user():
            return {
                "user_id": str(uuid4()),
                "email": "pt@clinic.example",
                "role": "clinician",
                "site_id": str(uuid4()),
                "access_token": "fake.token",
            }

        test_client_app.dependency_overrides[get_current_user] = mock_user
        test_client_app.dependency_overrides[require_role(["clinician", "curator", "admin", "viewer"])] = mock_user

        response = test_client_app.get(f"/v1/assessments?patient_id={uuid4()}")
        assert response.status_code == 200, response.text
        data = response.json()
        assert "items" in data
        assert "total" in data

        test_client_app.dependency_overrides.clear()


class TestAssessmentTrend:
    def test_get_trend_success(self, test_client):
        test_client_app, client, table_mock = test_client

        select_mock = MagicMock()
        select_mock.execute.return_value = MagicMock(
            data=[
                {"assessed_at": "2026-11-01T10:00:00", "value": 40.0},
                {"assessed_at": "2026-11-15T10:00:00", "value": 42.0},
            ]
        )
        table_mock.select.return_value = select_mock
        select_mock.eq.return_value = select_mock
        select_mock.order.return_value = select_mock

        from app.core.auth import get_current_user, require_role
        from uuid import uuid4

        async def mock_user():
            return {
                "user_id": str(uuid4()),
                "email": "pt@clinic.example",
                "role": "clinician",
                "site_id": str(uuid4()),
                "access_token": "fake.token",
            }

        test_client_app.dependency_overrides[get_current_user] = mock_user
        test_client_app.dependency_overrides[require_role(["clinician", "curator", "admin", "viewer"])] = mock_user

        response = test_client_app.get(
            f"/v1/assessments/trend?patient_id={uuid4()}&measure_type=bbs"
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["measure_type"] == "bbs"
        assert len(data["values"]) == 2
        assert data["values"][0]["value"] == 40.0

        test_client_app.dependency_overrides.clear()
