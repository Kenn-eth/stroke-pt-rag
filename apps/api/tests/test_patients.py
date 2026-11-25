"""Tests for patient API endpoints (Phase 1: no AI)."""

from uuid import uuid4

import pytest


class TestPatientCreate:
    def test_create_patient_success(self, test_client):
        test_client_app, client, table_mock = test_client

        # Mock the insert chain: insert().execute() returns data
        insert_mock = MagicMock()
        insert_mock.execute.return_value = MagicMock(
            data=[{
                "id": str(uuid4()),
                "site_id": str(uuid4()),
                "date_of_birth": "1965-01-01",
                "sex": "female",
                "caregiver_availability": "part_time",
                "home_environment": {},
                "consent_flags": {},
                "created_by": None,
                "created_at": "2026-11-25T00:00:00",
                "updated_at": "2026-11-25T00:00:00",
            }]
        )
        table_mock.insert.return_value = insert_mock

        # Mock auth: override get_current_user to return a clinician
        test_client_app.dependency_overrides = {}

        # We need to bypass auth for this test. Use a simpler approach:
        # patch the require_role dependency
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

        response = test_client_app.post(
            "/v1/patients",
            json={
                "site_id": str(uuid4()),
                "date_of_birth": "1965-01-01",
                "sex": "female",
                "caregiver_availability": "part_time",
                "home_environment": {"stairs": True, "flooring": "carpet"},
                "consent_flags": {"data_sharing": True, "llm_processing": True},
            },
        )

        assert response.status_code == 201, response.text
        data = response.json()
        assert data["sex"] == "female"
        assert data["caregiver_availability"] == "part_time"
        table_mock.insert.assert_called_once()

        # Clean up overrides
        test_client_app.dependency_overrides.clear()

    def test_create_patient_unauthenticated(self, test_client):
        test_client_app, _, _ = test_client
        test_client_app.dependency_overrides.clear()

        response = test_client_app.post(
            "/v1/patients",
            json={
                "site_id": str(uuid4()),
                "date_of_birth": "1965-01-01",
                "sex": "female",
            },
        )
        assert response.status_code == 401, response.text

    def test_create_patient_invalid_sex(self, test_client):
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
            "/v1/patients",
            json={
                "site_id": str(uuid4()),
                "date_of_birth": "1965-01-01",
                "sex": "not_a_sex",
            },
        )
        assert response.status_code == 422, response.text

        test_client_app.dependency_overrides.clear()


class TestPatientList:
    def test_list_patients_success(self, test_client):
        test_client_app, client, table_mock = test_client

        select_mock = MagicMock()
        select_mock.execute.return_value = MagicMock(data=[])
        table_mock.select.return_value = select_mock
        select_mock.eq.return_value = select_mock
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

        response = test_client_app.get("/v1/patients?limit=10&offset=0")
        assert response.status_code == 200, response.text
        data = response.json()
        assert "items" in data
        assert "total" in data

        test_client_app.dependency_overrides.clear()

    def test_list_patients_unauthenticated(self, test_client):
        test_client_app, _, _ = test_client
        test_client_app.dependency_overrides.clear()

        response = test_client_app.get("/v1/patients")
        assert response.status_code == 401, response.text


class TestPatientGet:
    def test_get_patient_success(self, test_client):
        test_client_app, client, table_mock = test_client

        single_mock = MagicMock()
        single_mock.execute.return_value = MagicMock(
            data={
                "id": str(uuid4()),
                "site_id": str(uuid4()),
                "date_of_birth": "1965-01-01",
                "sex": "male",
                "caregiver_availability": "full_time",
                "home_environment": {},
                "consent_flags": {},
                "created_by": None,
                "created_at": "2026-11-25T00:00:00",
                "updated_at": "2026-11-25T00:00:00",
            }
        )
        table_mock.select.return_value = single_mock
        single_mock.eq.return_value = single_mock
        single_mock.single.return_value = single_mock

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

        patient_id = str(uuid4())
        response = test_client_app.get(f"/v1/patients/{patient_id}")
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["sex"] == "male"

        test_client_app.dependency_overrides.clear()

    def test_get_patient_not_found(self, test_client):
        test_client_app, client, table_mock = test_client

        single_mock = MagicMock()
        single_mock.execute.return_value = MagicMock(data=None)
        table_mock.select.return_value = single_mock
        single_mock.eq.return_value = single_mock
        single_mock.single.return_value = single_mock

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

        response = test_client_app.get(f"/v1/patients/{uuid4()}")
        assert response.status_code == 404, response.text

        test_client_app.dependency_overrides.clear()
