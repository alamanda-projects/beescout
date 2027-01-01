"""#188 — kegagalan DB saat update tidak boleh dijawab 200."""

import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = json.loads(
    (ROOT / "repository/app/addons/sample_contracts/default.json").read_text()
)[0]


def _client_body():
    """Body seperti yang dikirim form: tanpa field milik server."""
    return {
        k: v for k, v in SAMPLE.items() if k not in ("created_by", "approval_status")
    }


@pytest.fixture
def admin_user(client):
    from app.main import app
    from app.core.verificator import token_verification

    _, _ = client

    async def fake_admin():
        return {"usr": "admin", "lvl": "admin", "sts": True}

    app.dependency_overrides[token_verification] = fake_admin
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_update_db_failure_is_not_200(client, admin_user):
    """DB gagal saat menyimpan → error HTTP, bukan 200 berisi {"error": ...}."""
    from app.main import app

    _, mocks = client
    mocks["dgr"].find_one.return_value = {**SAMPLE, "created_by": "pembuat"}
    mocks["dgr"].update_one.side_effect = RuntimeError("db down")

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://test",
    ) as ac:
        res = await ac.put(
            "/datacontract/update",
            params={"contract_number": SAMPLE["contract_number"]},
            json=_client_body(),
        )

    assert res.status_code >= 500, res.text
    mocks["dgr"].update_one.assert_awaited_once()
