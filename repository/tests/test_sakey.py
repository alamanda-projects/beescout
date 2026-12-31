"""
Tests for SA Key creation role gating.
Regression for issue #31 — role `user` must NOT be able to create SA keys,
only `developer`, `admin`, and `root`.
"""

from datetime import datetime, timedelta, timezone

import pytest
from unittest.mock import AsyncMock, patch


def _utc_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _payload(level: str) -> dict:
    return {
        "usr": f"someone_{level}",
        "typ": "user",
        "lvl": level,
        "sts": True,
        "tim": "platform",
    }


@pytest.fixture
def override_token(monkeypatch):
    from app.main import app
    from app.core.verificator import token_verification

    def _set(level: str):
        app.dependency_overrides[token_verification] = lambda: _payload(level)

    yield _set
    app.dependency_overrides.pop(token_verification, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["developer", "admin", "root"])
async def test_sakey_create_allowed_for_privileged_roles(client, override_token, level):
    ac, mocks = client
    mocks["usr"].find_one.return_value = {"username": _payload(level)["usr"], "is_active": True}
    mocks["usr"].insert_one.return_value = None
    override_token(level)
    response = await ac.post("/sakey/create")
    assert response.status_code == 200, response.text
    assert "client_id" in response.json()


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["user", "business_user"])
async def test_sakey_create_forbidden_for_business_roles(client, override_token, level):
    """Business role tidak diizinkan generate SA key (grplvldev tidak
    include-nya). `user` dipertahankan di parametrize sebagai regression:
    setelah #91 alias itu bukan role valid, token lama tetap harus 403."""
    ac, mocks = client
    mocks["usr"].find_one.return_value = {"username": "biz_user", "is_active": True}
    mocks["usr"].insert_one.reset_mock()
    override_token(level)
    response = await ac.post("/sakey/create")
    assert response.status_code == 403
    mocks["usr"].insert_one.assert_not_called()


@pytest.mark.asyncio
async def test_sakey_create_get_not_allowed(client, override_token):
    ac, _ = client
    override_token("developer")
    response = await ac.get("/sakey/create")
    assert response.status_code == 405


@pytest.mark.asyncio
async def test_sakey_create_response_has_no_store(client, override_token):
    ac, mocks = client
    mocks["usr"].find_one.return_value = {"username": "dev", "is_active": True}
    mocks["usr"].insert_one.return_value = None
    override_token("developer")
    response = await ac.post("/sakey/create")
    assert response.status_code == 200, response.text
    assert response.headers.get("cache-control") == "no-store"


@pytest.mark.asyncio
async def test_sakey_create_timestamps_are_utc_z(client, override_token):
    from app.core.generator import sa_exp

    ac, mocks = client
    mocks["usr"].find_one.return_value = {"username": "dev", "is_active": True}
    mocks["usr"].insert_one.return_value = None
    override_token("developer")
    before = _utc_naive()

    response = await ac.post("/sakey/create")
    after = _utc_naive()

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["generated_at"].endswith("Z")
    parsed = datetime.fromisoformat(body["generated_at"].replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    assert parsed.replace(tzinfo=None) >= before - timedelta(seconds=1)

    stored = mocks["usr"].insert_one.await_args.args[0]
    assert stored["generated_at"].tzinfo is None
    assert before - timedelta(seconds=1) <= stored["generated_at"] <= after + timedelta(seconds=1)
    assert stored["created_at"].tzinfo is None
    assert before - timedelta(seconds=1) <= stored["created_at"] <= after + timedelta(seconds=1)
    expected_expire = stored["generated_at"] + timedelta(days=sa_exp)
    assert abs((stored["expire_at"] - expected_expire).total_seconds()) < 1
