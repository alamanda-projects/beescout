"""
Timestamp harus dihitung per request, bukan sekali saat modul di-import —
nilai beku membuat `created_at`/`generated_at` berisi waktu start server.
"""

from datetime import datetime, timezone

import pytest

from app.core.generator import create_jwt_token


def _session(level):
    token = create_jwt_token(
        {"usr": "pembuat", "lvl": level, "sts": True, "tim": "admin"}, 5
    )
    return {"Cookie": f"access_token=Bearer {token}"}


def _active_user_find_one(level, username="pembuat"):
    async def _find_one(query, *args, **kwargs):
        if (
            query.get("username") == username
            and query.get("type") == "user"
            and query.get("is_active") is True
        ):
            return {
                "username": username,
                "type": "user",
                "is_active": True,
                "group_access": level,
                "data_domain": "admin",
            }
        return None

    return _find_one


@pytest.mark.asyncio
async def test_sakey_timestamps_are_taken_at_request_time(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _active_user_find_one("developer")
    before = datetime.now(timezone.utc).replace(tzinfo=None)

    res = await ac.post("/sakey/create", headers=_session("developer"))

    assert res.status_code == 200, res.text
    stored = mocks["usr"].insert_one.await_args.args[0]
    assert stored["generated_at"] >= before
    assert stored["created_at"] >= before
    generated_at = datetime.fromisoformat(
        res.json()["generated_at"].replace("Z", "+00:00")
    ).replace(tzinfo=None)
    assert generated_at >= before


@pytest.mark.asyncio
async def test_new_user_created_at_is_taken_at_request_time(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _active_user_find_one("root")
    before = datetime.now()

    res = await ac.post(
        "/user/create",
        headers=_session("root"),
        json={
            "username": "baru",
            "name": "Baru",
            "password": "Rahasia!123",
            "group_access": "developer",
            "data_domain": "admin",
            "is_active": True,
        },
    )

    assert res.status_code == 200, res.text
    assert mocks["usr"].insert_one.await_args.args[0]["created_at"] >= before


@pytest.mark.asyncio
async def test_contract_number_timestamp_is_taken_at_request_time(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _active_user_find_one("admin")
    before = datetime.now()

    res = await ac.get("/datacontract/gencn", headers=_session("admin"))

    assert res.status_code == 200, res.text
    assert datetime.fromisoformat(res.json()["generated_at"]) >= before
