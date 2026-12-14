"""
#170 — form kontrak, spec, dan kontrak contoh harus selaras, dan menyimpan ulang
tidak boleh menghilangkan data.

- Daftar nilai di form (kedua frontend) cocok dengan spec dan kontrak contoh.
- STANDARD_VERSION di form sama dengan full.yaml.
- Kontrak contoh lolos write-path /datacontract/update apa adanya.
- /datacontract/update tidak menimpa field milik server.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
FRONTENDS = ("frontend-admin", "frontend-user")
SAMPLE = json.loads(
    (ROOT / "repository/app/addons/sample_contracts/default.json").read_text()
)[0]
FULL_YAML = yaml.safe_load((ROOT / "data-contract/examples/full.yaml").read_text())


def _types_ts(app: str) -> str:
    return (ROOT / app / "src/types/contract.ts").read_text()


def _list_const(app: str, name: str) -> list:
    body = re.search(rf"export const {name}\s*=\s*\[(.*?)\]", _types_ts(app)).group(1)
    return re.findall(r"'([^']*)'", body)


@pytest.mark.parametrize("app", FRONTENDS)
def test_form_options_cover_spec_and_sample(app):
    types = _list_const(app, "CONTRACT_TYPES")
    modes = _list_const(app, "CONSUMPTION_MODES")
    units = _list_const(app, "RETENTION_UNITS")

    assert modes == ["Analytical", "Operational"]
    for contract in (SAMPLE, FULL_YAML):
        assert contract["metadata"]["type"] in types
        assert contract["metadata"]["consumption_mode"] in modes
    assert SAMPLE["metadata"]["sla"]["retention_unit"] in units


@pytest.mark.parametrize("app", FRONTENDS)
def test_form_standard_version_matches_full_yaml(app):
    found = re.search(r"export const STANDARD_VERSION = '([^']+)'", _types_ts(app))
    assert found.group(1) == FULL_YAML["standard_version"]
    assert SAMPLE["standard_version"] == FULL_YAML["standard_version"]


@pytest.fixture
def admin_user(client):
    from app.main import app
    from app.core.verificator import token_verification

    _, mocks = client
    mocks["dgr"].reset_mock()

    async def fake_admin():
        return {"usr": "admin", "lvl": "admin", "sts": True}

    app.dependency_overrides[token_verification] = fake_admin
    yield
    app.dependency_overrides.clear()


async def _update(client, body):
    ac, mocks = client
    mocks["dgr"].find_one.return_value = {**SAMPLE, "created_by": "pembuat"}
    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": SAMPLE["contract_number"]},
        json=body,
    )
    assert res.status_code == 200, res.text
    return mocks["dgr"].update_one.await_args.args[1]["$set"]


def _client_body():
    """Body seperti yang dikirim form: tanpa field milik server."""
    return {
        k: v for k, v in SAMPLE.items() if k not in ("created_by", "approval_status")
    }


@pytest.mark.asyncio
async def test_sample_contract_can_be_saved_unchanged(client, admin_user):
    saved = await _update(client, _client_body())

    for key in ("type", "consumption_mode", "effective_date", "expiry_date"):
        assert saved["metadata"][key] == SAMPLE["metadata"][key]
    for saved_col, col in zip(saved["model"], SAMPLE["model"]):
        assert saved_col["tags"] == col["tags"]
        assert saved_col["sample_value"] == col["sample_value"]


@pytest.mark.asyncio
async def test_update_keeps_server_managed_fields(client, admin_user):
    saved = await _update(client, _client_body())

    for key in (
        "created_by",
        "managers",
        "approval_status",
        "pending_changes",
        "pending_by",
    ):
        assert key not in saved


@pytest.mark.asyncio
async def test_update_ignores_server_fields_sent_by_client(client, admin_user):
    saved = await _update(
        client,
        {**_client_body(), "created_by": "orang_lain", "approval_status": "approved"},
    )

    assert "created_by" not in saved
    assert "approval_status" not in saved


@pytest.mark.asyncio
async def test_update_applies_managers_when_sent(client, admin_user):
    saved = await _update(client, {**_client_body(), "managers": ["pengelola"]})

    assert saved["managers"] == ["pengelola"]
