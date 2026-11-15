"""通过 HTTP 验证后台建号、登录和超级管理员边界。"""

from collections.abc import Iterator
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1.api import api_router
from app.contexts.access_control.infrastructure.persistence import User
from app.contexts.access_control.infrastructure.security import security_manager
from app.core.system.exceptions import validation_exception_handler
from app.core.system.logger import logger
from app.shared.database import get_db

pytestmark = pytest.mark.api

CREATE = "/api/v1/permissions/users/create"
LIST = "/api/v1/permissions/users/list"
ACCOUNT = {
    "username": "new_doctor",
    "full_name": "测试医生",
    "email": "new@example.com",
    "password": "Example123",
    "confirm_password": "Example123",
}


@pytest.fixture()
def admin_api(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Session, dict[str, str]]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    User.__table__.create(engine)
    app = FastAPI()
    app.include_router(api_router, prefix="/api/v1")
    app.add_exception_handler(RequestValidationError, validation_exception_handler)

    def session_override() -> Iterator[Session]:
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = session_override
    cache = AsyncMock()
    cache.exists.return_value = False
    monkeypatch.setattr(security_manager, "state_store", cache)
    with Session(engine) as db, TestClient(app) as client:
        db.add(
            User(
                id=1,
                username="admin",
                real_name="管理员",
                email="admin@example.com",
                password_hash="unused",
                salt="",
                status="active",
                is_superuser=True,
            )
        )
        db.commit()
        token = security_manager.create_access_token(
            {"user_id": 1, "username": "admin", "is_superuser": True}
        )
        yield client, db, {"Authorization": f"Bearer {token}"}
    engine.dispose()


def test_admin_provisions_an_account_that_can_log_in(admin_api):
    client, _, admin = admin_api
    assert client.post("/api/v1/auth/register", json=ACCOUNT).status_code == 404
    assert client.post(CREATE, json=ACCOUNT).status_code == 401
    assert client.post(LIST, json={}).status_code == 401
    assert (
        client.post(
            CREATE, headers=admin, json={**ACCOUNT, "is_superuser": True}
        ).status_code
        == 422
    )
    assert (
        client.post(
            CREATE, headers=admin, json={**ACCOUNT, "confirm_password": "different"}
        ).status_code
        == 400
    )

    created = client.post(CREATE, headers=admin, json=ACCOUNT)
    assert created.status_code == 200
    assert set(created.json()["data"]) == {"id", "username"}
    listed = client.post(LIST, json={}, headers=admin).json()["data"]["users"]
    assert [row["username"] for row in listed].count(ACCOUNT["username"]) == 1
    assert client.post(CREATE, headers=admin, json=ACCOUNT).status_code == 400

    login = client.post(
        "/api/v1/auth/login",
        json={"username": ACCOUNT["email"], "password": ACCOUNT["password"]},
    )
    data = login.json()["data"]
    assert data["user"]["id"] == created.json()["data"]["id"]
    assert data["user"]["is_superuser"] is False
    assert data["user"]["is_system_admin"] is False
    normal = {"Authorization": f"Bearer {data['access_token']}"}
    assert client.post(CREATE, json=ACCOUNT, headers=normal).status_code == 403
    assert client.post(LIST, json={}, headers=normal).status_code == 403


def test_demotion_revokes_management_even_with_an_unexpired_token(admin_api):
    client, db, headers = admin_api
    admin = db.get(User, 1)
    admin.is_superuser = False
    admin.is_system_admin = True
    db.commit()
    assert client.post(CREATE, json=ACCOUNT, headers=headers).status_code == 403
    assert client.post(LIST, json={}, headers=headers).status_code == 403


def test_existing_phone_does_not_leave_a_partial_account(admin_api):
    client, _, admin = admin_api
    account = {**ACCOUNT, "phone": "13800138000"}
    assert client.post(CREATE, json=account, headers=admin).status_code == 200
    other = {**account, "username": "other", "email": "other@example.com"}
    assert client.post(CREATE, json=other, headers=admin).status_code == 400
    assert (
        client.post(CREATE, json={**other, "phone": None}, headers=admin).status_code
        == 200
    )


def test_invalid_account_request_keeps_password_out_of_logs(admin_api, monkeypatch):
    client, _, headers = admin_api
    emit_event = Mock()
    monkeypatch.setattr(logger, "emit_event", emit_event)
    incomplete = {key: value for key, value in ACCOUNT.items() if key != "email"}
    response = client.post(CREATE, json=incomplete, headers=headers)
    assert response.status_code == 422
    assert ACCOUNT["password"] not in response.text
    assert ACCOUNT["password"] not in str(emit_event.call_args_list)
