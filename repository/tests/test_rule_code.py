"""
Tests validasi kode modul rule katalog (#187).

Cakupan:
- `RuleCatalogCreate.code` hanya menerima `^[A-Za-z0-9_-]{1,64}$`.
- Nilai di luar pola → 422 dengan pesan Bahasa Indonesia dan tidak disimpan.
- Semua kode di add-on `default.json` cocok pola.
"""

import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError
from httpx import AsyncClient, ASGITransport

CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PATTERN_MESSAGE = "Hanya huruf, angka, garis bawah, dan tanda hubung"


def _valid_payload(code="min_length"):
    return {
        "code": code,
        "label": "Panjang Minimum",
        "description": "Validasi panjang minimum",
        "layer": "column",
        "dimension": "validity",
        "sentence_template": "Minimal {n}",
        "params": [
            {"key": "n", "label": "Minimal", "type": "number", "required": True},
        ],
    }


def test_default_catalog_codes_match_pattern():
    path = Path(__file__).resolve().parents[1] / "app" / "addons" / "catalog_rules" / "default.json"
    rules = json.loads(path.read_text(encoding="utf-8"))
    assert rules
    for rule in rules:
        assert CODE_PATTERN.fullmatch(rule["code"]), rule["code"]


@pytest.mark.parametrize("code", ["a", "min_length", "Kode-1", "a" * 64])
def test_rule_catalog_create_accepts_valid_code(code):
    from app.model.rule_catalog import RuleCatalogCreate
    payload = _valid_payload(code)
    item = RuleCatalogCreate(**payload)
    assert item.code == code


@pytest.mark.parametrize("code", ["", "a" * 65, "bad code", "kode.titik", "kode/slash", "kode$"])
def test_rule_catalog_create_rejects_invalid_code(code):
    from app.model.rule_catalog import RuleCatalogCreate
    with pytest.raises(ValidationError) as exc:
        RuleCatalogCreate(**_valid_payload(code))
    assert PATTERN_MESSAGE.lower() in str(exc.value).lower()


@pytest.fixture
def auth_as(client):
    from app.main import app
    from app.core.verificator import token_verification, access_verification

    async def fake_user():
        return {"usr": "retno", "lvl": "admin", "sts": True}

    async def fake_access(*args, **kwargs):
        return None

    app.dependency_overrides[token_verification] = fake_user
    app.dependency_overrides[access_verification] = fake_access
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_create_rule_invalid_code_returns_422_with_indonesian_message(client, auth_as):
    ac, _ = client
    cat = AsyncMock()
    cat.find_one = AsyncMock(return_value=None)
    with patch("app.main.catalogcollection", cat):
        resp = await ac.post("/catalog/rules", json=_valid_payload("bad code"))

    assert resp.status_code == 422
    detail = resp.json()["detail"]
    text = " ".join(e.get("msg", "") for e in detail)
    assert PATTERN_MESSAGE.lower() in text.lower()
    cat.insert_one.assert_not_called()
