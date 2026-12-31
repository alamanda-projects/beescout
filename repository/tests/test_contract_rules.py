"""Tests untuk validasi nilai kontrak saat tulis (#184 / ADR-0008).

- Fungsi murni `contract_value_errors` mengumpulkan semua pelanggaran aturan.
- Empat jalur tulis menerapkan aturan yang sama: /datacontract/add,
  /datacontract/update, /contracts/validate-yaml, /contracts/import-yaml.
- Kontrak lama yang tidak valid tetap bisa dibaca, tetapi update harus
  memperbaikinya lebih dulu.
"""

import copy
import io
import re
from pathlib import Path

import pytest
import yaml
from unittest.mock import AsyncMock, MagicMock

from app.core.contract_rules import (
    CONTRACT_TYPES,
    LEGACY_STAKEHOLDER_ROLES,
    STAKEHOLDER_ROLES,
    contract_value_errors,
)
from app.model.all import All

ROOT = Path(__file__).resolve().parents[2]

BASE = {
    "standard_version": "0.5.0",
    "contract_number": "CN-RULES-1",
    "metadata": {
        "version": "1.0.0",
        "type": "CSV",
        "name": "Kontrak Aturan",
        "owner": "tim_data",
        "consumption_mode": "Analytical",
        "effective_date": "2024-01-01",
        "expiry_date": "2025-12-31",
        "description": {"purpose": "Analisis", "usage": "private"},
        "stakeholders": [
            {
                "name": "Tim Sales",
                "email": "sales@example.com",
                "role": "consumer",
                "date_in": "2024-01-01",
                "date_out": None,
            }
        ],
        "quality": [
            {
                "code": "count_check",
                "dimension": "completeness",
                "severity": "medium",
                "impact": "operational",
            }
        ],
        "sla": {
            "availability_start": 6,
            "availability_end": 18,
            "availability_unit": "h",
            "frequency": 4,
            "frequency_unit": "h",
            "retention": 1,
            "retention_unit": "tahun",
        },
    },
    "model": [
        {
            "column": "id",
            "logical_type": "UUID",
            "physical_type": "VARCHAR(36)",
            "description": "Identifier unik",
            "quality": [
                {
                    "code": "null_check",
                    "dimension": "completeness",
                    "severity": "high",
                    "impact": "operational",
                }
            ],
        }
    ],
    "ports": [],
    "examples": {"type": None, "data": None},
}


def _valid_dict() -> dict:
    return copy.deepcopy(BASE)


def _contract(data: dict) -> All:
    return All(**data)


def _set(path, value):
    """Mutator kecil untuk TestCase parametrize."""
    def mutate(data):
        target = data
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = value
    return mutate


def _both(*mutators):
    def mutate(data):
        for fn in mutators:
            fn(data)
    return mutate


def _with_column(column: dict):
    return _set(("model",), [column])


def _column(name: str) -> dict:
    return {
        "column": name,
        "logical_type": "UUID",
        "physical_type": "VARCHAR(36)",
        "description": "Kolom",
    }


# ── Fungsi murni: kontrak valid & nilai opsional kosong ─────────────────────


def test_valid_contract_has_no_errors():
    assert contract_value_errors(_contract(_valid_dict())) == []


def test_optional_blank_values_are_accepted():
    data = _valid_dict()
    data["metadata"]["consumption_mode"] = None
    data["metadata"]["effective_date"] = ""
    data["metadata"]["expiry_date"] = None
    data["metadata"]["quality"][0]["dimension"] = None
    data["metadata"]["quality"][0]["severity"] = ""
    data["metadata"]["quality"][0]["impact"] = None
    data["metadata"]["sla"]["availability_unit"] = None
    data["metadata"]["sla"]["frequency_unit"] = ""
    data["metadata"]["sla"]["retention_unit"] = None
    data["metadata"]["sla"]["retention"] = None
    data["metadata"]["stakeholders"][0]["date_out"] = ""
    data["model"][0]["quality"][0]["dimension"] = ""
    data["model"][0]["quality"][0]["severity"] = None
    data["model"][0]["quality"][0]["impact"] = ""
    assert contract_value_errors(_contract(data)) == []


# ── Fungsi murni: aturan enum & nilai ───────────────────────────────────────


INVALID_CASES = [
    (
        "dataset_quality_dimension",
        _set(("metadata", "quality", 0, "dimension"), "unknown"),
        "metadata.quality[0].dimension",
        "completeness",
    ),
    (
        "dataset_quality_severity",
        _set(("metadata", "quality", 0, "severity"), "critical"),
        "metadata.quality[0].severity",
        "low",
    ),
    (
        "dataset_quality_impact",
        _set(("metadata", "quality", 0, "impact"), "reputasi"),
        "metadata.quality[0].impact",
        "operational",
    ),
    (
        "column_quality_dimension",
        _set(("model", 0, "quality", 0, "dimension"), "unknown"),
        "model[0].quality[0].dimension",
        "completeness",
    ),
    (
        "column_quality_severity",
        _set(("model", 0, "quality", 0, "severity"), "urgent"),
        "model[0].quality[0].severity",
        "high",
    ),
    (
        "column_quality_impact",
        _set(("model", 0, "quality", 0, "impact"), "unknown"),
        "model[0].quality[0].impact",
        "financial",
    ),
    (
        "type",
        _set(("metadata", "type"), "XML"),
        "metadata.type",
        "CSV",
    ),
    (
        "consumption_mode",
        _set(("metadata", "consumption_mode"), "Batch"),
        "metadata.consumption_mode",
        "Analytical",
    ),
    (
        "availability_unit",
        _set(("metadata", "sla", "availability_unit"), "m"),
        "metadata.sla.availability_unit",
        "h",
    ),
    (
        "frequency_unit",
        _set(("metadata", "sla", "frequency_unit"), "w"),
        "metadata.sla.frequency_unit",
        "m",
    ),
    (
        "availability_start_negative",
        _set(("metadata", "sla", "availability_start"), -1),
        "metadata.sla.availability_start",
        "negatif",
    ),
    (
        "availability_end_negative",
        _set(("metadata", "sla", "availability_end"), -2),
        "metadata.sla.availability_end",
        "negatif",
    ),
    (
        "frequency_negative",
        _set(("metadata", "sla", "frequency"), -1),
        "metadata.sla.frequency",
        "negatif",
    ),
    (
        "retention_unit_invalid",
        _set(("metadata", "sla", "retention_unit"), "abad"),
        "metadata.sla.retention_unit",
        "tahun",
    ),
    (
        "effective_date_invalid",
        _set(("metadata", "effective_date"), "2024-02-30"),
        "metadata.effective_date",
        "YYYY-MM-DD",
    ),
    (
        "expiry_date_invalid",
        _set(("metadata", "expiry_date"), "bukan-tanggal"),
        "metadata.expiry_date",
        "YYYY-MM-DD",
    ),
    (
        "expiry_before_effective",
        _both(
            _set(("metadata", "effective_date"), "2024-06-01"),
            _set(("metadata", "expiry_date"), "2024-05-31"),
        ),
        "metadata.expiry_date",
        "tidak boleh sebelum",
    ),
    (
        "date_in_invalid",
        _set(("metadata", "stakeholders", 0, "date_in"), "2024-13-01"),
        "metadata.stakeholders[0].date_in",
        "YYYY-MM-DD",
    ),
    (
        "date_out_invalid",
        _set(("metadata", "stakeholders", 0, "date_out"), "2024-1-1"),
        "metadata.stakeholders[0].date_out",
        "YYYY-MM-DD",
    ),
    (
        "date_out_before_date_in",
        _both(
            _set(("metadata", "stakeholders", 0, "date_in"), "2024-05-02"),
            _set(("metadata", "stakeholders", 0, "date_out"), "2024-05-01"),
        ),
        "metadata.stakeholders[0].date_out",
        "tidak boleh sebelum",
    ),
    (
        "role_invalid",
        _set(("metadata", "stakeholders", 0, "role"), "engineer"),
        "metadata.stakeholders[0].role",
        "owner",
    ),
    (
        "column_empty",
        _with_column(_column("   ")),
        "model[0].column",
        "kosong",
    ),
    (
        "column_duplicate",
        _set(("model",), [_column("id"), _column(" ID ")]),
        "model[1].column",
        "unik",
    ),
]


@pytest.mark.parametrize(
    "name,mutate,field,needle",
    INVALID_CASES,
    ids=[case[0] for case in INVALID_CASES],
)
def test_invalid_values_are_collected(name, mutate, field, needle):
    data = _valid_dict()
    mutate(data)
    errors = contract_value_errors(_contract(data))
    matching = [e for e in errors if e["field"] == field]
    assert matching, errors
    assert needle in matching[0]["message"]


@pytest.mark.parametrize("role", ["owner", "producer", "consumer", "reviewer"])
def test_valid_stakeholder_roles_accepted(role):
    data = _valid_dict()
    data["metadata"]["stakeholders"][0]["role"] = role
    assert contract_value_errors(_contract(data)) == []


@pytest.mark.parametrize("role", ["engineer", "analyst", "architect", "steward"])
def test_legacy_stakeholder_roles_rejected_without_tolerance(role):
    data = _valid_dict()
    data["metadata"]["stakeholders"][0]["role"] = role
    errors = contract_value_errors(_contract(data))
    assert any(e["field"] == "metadata.stakeholders[0].role" for e in errors), errors


@pytest.mark.parametrize("role", ["engineer", "analyst", "architect", "steward"])
def test_legacy_stakeholder_roles_tolerated_when_listed(role):
    data = _valid_dict()
    data["metadata"]["stakeholders"][0]["role"] = role
    assert contract_value_errors(_contract(data), tolerated_roles=(role,)) == []


def test_tolerated_roles_only_allows_same_role():
    data = _valid_dict()
    data["metadata"]["stakeholders"][0]["role"] = "engineer"
    errors = contract_value_errors(_contract(data), tolerated_roles=("analyst",))
    assert any(e["field"] == "metadata.stakeholders[0].role" for e in errors), errors


def test_error_messages_do_not_repeat_field_name():
    data = _valid_dict()
    data["metadata"]["type"] = "XML"
    data["metadata"]["stakeholders"][0]["role"] = "engineer"
    for error in contract_value_errors(_contract(data)):
        assert not error["message"].startswith(error["field"]), error


@pytest.mark.parametrize(
    "unit,value",
    [
        ("tahun", 100),
        ("y", 100),
        ("bulan", 1200),
        ("m", 1200),
        ("pekan", 5218),
        ("w", 5218),
        ("hari", 36525),
        ("d", 36525),
        ("jam", 876600),
        ("h", 876600),
        (None, 100),
        ("", 100),
    ],
)
def test_retention_boundary_valid(unit, value):
    data = _valid_dict()
    data["metadata"]["sla"]["retention_unit"] = unit
    data["metadata"]["sla"]["retention"] = value
    assert contract_value_errors(_contract(data)) == []


@pytest.mark.parametrize(
    "unit,value",
    [
        (None, 101),
        ("tahun", 101),
        ("y", 101),
        ("bulan", 1201),
        ("m", 1201),
        ("pekan", 5219),
        ("w", 5219),
        ("hari", 36526),
        ("d", 36526),
        ("jam", 876601),
        ("h", 876601),
        (None, -1),
        ("tahun", -1),
    ],
)
def test_retention_out_of_range_rejected(unit, value):
    data = _valid_dict()
    data["metadata"]["sla"]["retention_unit"] = unit
    data["metadata"]["sla"]["retention"] = value
    errors = contract_value_errors(_contract(data))
    assert any(e["field"] == "metadata.sla.retention" for e in errors), errors


def test_retention_zero_is_valid():
    data = _valid_dict()
    data["metadata"]["sla"]["retention"] = 0
    assert contract_value_errors(_contract(data)) == []


@pytest.mark.parametrize(
    "effective,expiry",
    [
        ("2024-01-01", "2024-01-01"),
        ("2024-01-01", "2025-12-31"),
        ("2024-01-01T23:00:00+07:00", "2024-01-01T01:00:00Z"),
        ("2024-01-01T10:00:00", "2024-01-02"),
    ],
)
def test_valid_iso_dates_and_date_part_comparison(effective, expiry):
    data = _valid_dict()
    data["metadata"]["effective_date"] = effective
    data["metadata"]["expiry_date"] = expiry
    assert contract_value_errors(_contract(data)) == []


def test_all_errors_are_collected():
    data = _valid_dict()
    data["metadata"]["type"] = "XML"
    data["metadata"]["consumption_mode"] = "Batch"
    data["metadata"]["quality"][0]["severity"] = "critical"
    data["metadata"]["stakeholders"][0]["role"] = "engineer"
    data["model"][0]["column"] = ""
    fields = {e["field"] for e in contract_value_errors(_contract(data))}
    assert {
        "metadata.type",
        "metadata.consumption_mode",
        "metadata.quality[0].severity",
        "metadata.stakeholders[0].role",
        "model[0].column",
    }.issubset(fields)


# ── Daftar type sama dengan frontend-admin ──────────────────────────────────


def test_contract_types_match_frontend_admin():
    text = (ROOT / "frontend-admin/src/types/contract.ts").read_text()
    body = re.search(r"export const CONTRACT_TYPES\s*=\s*\[(.*?)\]", text).group(1)
    frontend_types = re.findall(r"'([^']*)'", body)
    assert list(CONTRACT_TYPES) == frontend_types


def test_stakeholder_roles_match_frontend_admin():
    text = (ROOT / "frontend-admin/src/types/contract.ts").read_text()
    groups = re.search(
        r"export const STAKEHOLDER_ROLE_GROUPS[^=]*=\s*\[(.*?)\n\]",
        text,
        re.S,
    ).group(1)
    frontend_roles = re.findall(r"\{\s*value:\s*'([^']*)'", groups)
    legacy_body = re.search(
        r"export const LEGACY_STAKEHOLDER_ROLES\s*=\s*\[(.*?)\]",
        text,
    ).group(1)
    frontend_legacy = re.findall(r"'([^']*)'", legacy_body)
    assert list(STAKEHOLDER_ROLES) == frontend_roles
    assert list(LEGACY_STAKEHOLDER_ROLES) == frontend_legacy


# ── Jalur tulis ─────────────────────────────────────────────────────────────


@pytest.fixture
def admin_auth(client):
    from app.main import app
    from app.core.verificator import token_verification

    _, mocks = client
    mocks["dgr"].reset_mock()

    async def fake_admin():
        return {
            "usr": "admin", "lvl": "admin", "sts": True,
            "tim": "admin", "cln": None,
        }

    app.dependency_overrides[token_verification] = fake_admin
    yield mocks
    app.dependency_overrides.clear()


def _yaml_bytes(data: dict) -> bytes:
    return yaml.dump(data, allow_unicode=True).encode("utf-8")


@pytest.mark.asyncio
async def test_add_rejects_invalid_values_with_all_errors(client, admin_auth):
    ac, mocks = client
    mocks["dgr"].find_one.return_value = None

    data = _valid_dict()
    data["metadata"]["type"] = "XML"
    data["metadata"]["consumption_mode"] = "Batch"
    res = await ac.post("/datacontract/add", json=data)
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert "metadata.type" in detail
    assert "metadata.consumption_mode" in detail
    assert "metadata.type: metadata.type" not in detail
    assert "; " in detail
    mocks["dgr"].insert_one.assert_not_called()


@pytest.mark.asyncio
async def test_add_detail_truncates_after_20_errors(client, admin_auth):
    ac, mocks = client
    mocks["dgr"].find_one.return_value = None

    data = _valid_dict()
    data["model"] = [_column("") for _ in range(25)]
    res = await ac.post("/datacontract/add", json=data)
    assert res.status_code == 422, res.text
    parts = res.json()["detail"].split("; ")
    assert len(parts) == 21
    assert parts[-1] == "dan 5 kesalahan lain"
    assert parts[0].startswith("model[0].column: ")


@pytest.mark.asyncio
async def test_add_accepts_valid_contract(client, admin_auth):
    ac, mocks = client
    mocks["dgr"].find_one.return_value = None
    res = await ac.post("/datacontract/add", json=_valid_dict())
    assert res.status_code == 200, res.text
    mocks["dgr"].insert_one.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_rejects_invalid_value(client, admin_auth):
    ac, mocks = client
    existing = {**_valid_dict(), "created_by": "pembuat", "managers": []}
    mocks["dgr"].find_one.return_value = existing

    data = _valid_dict()
    data["metadata"]["sla"]["retention_unit"] = "hari"
    data["metadata"]["sla"]["retention"] = 36526
    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": data["contract_number"]},
        json=data,
    )
    assert res.status_code == 422, res.text
    assert "metadata.sla.retention" in res.json()["detail"]
    mocks["dgr"].update_one.assert_not_called()


@pytest.mark.asyncio
async def test_update_accepts_valid_contract(client, admin_auth):
    ac, mocks = client
    existing = {**_valid_dict(), "created_by": "pembuat", "managers": []}
    mocks["dgr"].find_one.return_value = existing

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-RULES-1"},
        json=_valid_dict(),
    )
    assert res.status_code == 200, res.text
    mocks["dgr"].update_one.assert_awaited_once()


def _with_roles(data: dict, roles: list[str]) -> dict:
    base = data["metadata"]["stakeholders"][0]
    data["metadata"]["stakeholders"] = [
        {**base, "name": f"Stakeholder {i}", "role": role}
        for i, role in enumerate(roles)
    ]
    return data


@pytest.mark.asyncio
async def test_update_tolerates_legacy_role_already_stored(client, admin_auth):
    ac, mocks = client
    existing = _with_roles(_valid_dict(), ["steward", "consumer"])
    existing = {**existing, "created_by": "pembuat", "managers": []}
    mocks["dgr"].find_one.return_value = existing

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-RULES-1"},
        json=_with_roles(_valid_dict(), ["steward", "consumer"]),
    )
    assert res.status_code == 200, res.text
    mocks["dgr"].update_one.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_rejects_newly_added_legacy_role(client, admin_auth):
    ac, mocks = client
    existing = _with_roles(_valid_dict(), ["steward", "consumer"])
    existing = {**existing, "created_by": "pembuat", "managers": []}
    mocks["dgr"].find_one.return_value = existing

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-RULES-1"},
        json=_with_roles(_valid_dict(), ["steward", "analyst", "consumer"]),
    )
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert "metadata.stakeholders[1].role" in detail
    assert "metadata.stakeholders[0].role" not in detail
    mocks["dgr"].update_one.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "metadata_value",
    [
        "rusak",
        {"stakeholders": "bukan-list"},
        {"stakeholders": ["bukan-dict", None]},
        {"stakeholders": [{"role": ["bukan-str"]}]},
    ],
)
async def test_update_handles_malformed_existing_without_500(
    client, admin_auth, metadata_value
):
    ac, mocks = client
    existing = {
        "contract_number": "CN-RULES-1",
        "created_by": "pembuat",
        "managers": [],
        "metadata": metadata_value,
    }
    mocks["dgr"].find_one.return_value = existing

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-RULES-1"},
        json=_with_roles(_valid_dict(), ["engineer", "consumer"]),
    )
    assert res.status_code == 422, res.text
    mocks["dgr"].update_one.assert_not_called()


@pytest.mark.asyncio
async def test_validate_yaml_rejects_invalid_values_and_accepts_valid(client, admin_auth):
    ac, _ = client
    invalid = _valid_dict()
    invalid["metadata"]["type"] = "XML"
    invalid["metadata"]["consumption_mode"] = "Batch"
    invalid["metadata"]["quality"][0]["severity"] = "critical"
    res = await ac.post(
        "/contracts/validate-yaml",
        files={"file": ("t.yaml", io.BytesIO(_yaml_bytes(invalid)), "text/yaml")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["valid"] is False
    fields = {e["field"] for e in body["errors"]}
    assert {
        "metadata.type",
        "metadata.consumption_mode",
        "metadata.quality[0].severity",
    }.issubset(fields)

    res = await ac.post(
        "/contracts/validate-yaml",
        files={"file": ("t.yaml", io.BytesIO(_yaml_bytes(_valid_dict())), "text/yaml")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["valid"] is True, res.json().get("errors")


@pytest.mark.asyncio
async def test_import_yaml_rejects_invalid_value_and_accepts_valid(client, admin_auth):
    ac, mocks = client
    invalid = _valid_dict()
    invalid["metadata"]["type"] = "XML"
    res = await ac.post(
        "/contracts/import-yaml",
        files={"file": ("t.yaml", io.BytesIO(_yaml_bytes(invalid)), "text/yaml")},
    )
    assert res.status_code == 422, res.text
    assert "metadata.type" in res.json()["detail"]
    mocks["dgr"].insert_one.assert_not_called()

    mocks["dgr"].find_one.side_effect = [
        None,
        {"contract_number": "CN-RULES-1"},
    ]
    res = await ac.post(
        "/contracts/import-yaml",
        files={"file": ("t.yaml", io.BytesIO(_yaml_bytes(_valid_dict())), "text/yaml")},
    )
    assert res.status_code == 201, res.text
    mocks["dgr"].insert_one.assert_awaited_once()


# ── Kontrak lama tidak valid: baca 200, update wajib diperbaiki dulu ────────


def _cursor(docs):
    cur = MagicMock()
    cur.to_list = AsyncMock(return_value=docs)
    return cur


@pytest.mark.asyncio
async def test_old_invalid_contract_readable_but_update_requires_fix(
    client, admin_auth, monkeypatch
):
    from app.core import display

    ac, mocks = client
    old = _valid_dict()
    old["contract_number"] = "CN-OLD-INVALID"
    old["metadata"]["type"] = "TABLE"  # nilai lama di luar daftar baru
    old["created_by"] = "pembuat"
    old["managers"] = []

    # Baca tetap 200 (read path longgar).
    mocks["usr"].find_one.return_value = {"username": "admin", "is_active": True}
    mocks["dgr"].find_one.return_value = old
    mocks["dgr"].find = MagicMock(return_value=_cursor([old]))
    monkeypatch.setattr(display, "dccollection", mocks["dgr"])
    res = await ac.get("/datacontract/filter", params={"contract_number": old["contract_number"]})
    assert res.status_code == 200, res.text
    assert res.json()[0]["contract_number"] == old["contract_number"]

    # Update tanpa memperbaiki → 422.
    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": old["contract_number"]},
        json=old,
    )
    assert res.status_code == 422, res.text
    assert "metadata.type" in res.json()["detail"]
    mocks["dgr"].update_one.assert_not_called()

    # Update setelah nilai diperbaiki → 200.
    fixed = copy.deepcopy(old)
    fixed["metadata"]["type"] = "Table"
    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": old["contract_number"]},
        json=fixed,
    )
    assert res.status_code == 200, res.text
    mocks["dgr"].update_one.assert_awaited_once()
