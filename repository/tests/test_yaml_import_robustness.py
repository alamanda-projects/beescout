"""Tests ketahanan validasi & import YAML (#185).

Mencakup:
- batas ukuran file 512 KB (413),
- parsing YAML di threadpool,
- pemeriksaan struktur sebelum validasi isi (validate 200 valid:false, import 422),
- null pada field opsional bukan error struktur,
- penolakan nilai yang tidak dapat disimpan MongoDB dan batas teks/kedalaman,
- normalisasi tanggal pada semua kemunculan alias,
- nilai teks non-string tidak boleh menyebabkan 500,
- konversi format yang gagal karena input rusak tidak boleh 500,
- validasi akhir dengan model Pydantic `All` (termasuk normalisasi tanggal),
- field milik server diabaikan saat import,
- daftar kontrak tahan terhadap satu dokumen rusak,
- contoh kanonik `full.yaml` tetap lolos.
"""

import copy
import io
import logging
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml


# ─── Helpers ────────────────────────────────────────────────────────────────

def _base_contract() -> dict:
    return {
        "standard_version": "1.0.0",
        "contract_number": "CN-ROBUST-1",
        "metadata": {
            "version": "1.0.0",
            "type": "CSV",
            "name": "Kontrak Robust",
            "owner": "Tim Data",
            "effective_date": "2024-01-01",
            "expiry_date": "2025-12-31",
            "description": {"purpose": "Analisis penjualan", "usage": "private"},
            "stakeholders": [
                {
                    "name": "Tim Sales",
                    "role": "consumer",
                    "email": "tim@example.com",
                    "date_in": "2024-01-01",
                }
            ],
            "sla": {
                "availability_start": 6,
                "availability_end": 18,
                "availability_unit": "h",
                "frequency": 4,
                "frequency_unit": "h",
            },
        },
        "model": [
            {
                "column": "id",
                "logical_type": "UUID",
                "physical_type": "VARCHAR(36)",
                "description": "Identifier unik",
            }
        ],
        "ports": [],
    }


def _dump(doc: dict) -> bytes:
    return yaml.dump(doc, allow_unicode=True).encode("utf-8")


@pytest.fixture
def admin_bypass(client):
    from app.main import app, require_admin

    _, mocks = client
    mocks["dgr"].reset_mock()

    async def fake_admin():
        return {"usr": "admin", "lvl": "admin", "sts": True}

    app.dependency_overrides[require_admin] = fake_admin
    yield
    app.dependency_overrides.clear()


async def _validate(ac, body: bytes):
    return await ac.post(
        "/contracts/validate-yaml",
        files={"file": ("t.yaml", io.BytesIO(body), "text/yaml")},
    )


async def _import(ac, body: bytes, params=None):
    return await ac.post(
        "/contracts/import-yaml",
        params=params,
        files={"file": ("t.yaml", io.BytesIO(body), "text/yaml")},
    )


# ─── Struktur salah (poin 2) ────────────────────────────────────────────────

def _structural_bad_docs():
    cases = []

    doc = _base_contract()
    doc["metadata"] = "bukan objek"
    cases.append(("metadata_not_mapping", doc))

    doc = _base_contract()
    doc["metadata"] = None
    cases.append(("metadata_null", doc))

    doc = _base_contract()
    doc["model"] = None
    cases.append(("model_null", doc))

    doc = _base_contract()
    doc["metadata"]["description"] = "bukan objek"
    cases.append(("description_not_mapping", doc))

    doc = _base_contract()
    doc["metadata"]["sla"] = ["bukan objek"]
    cases.append(("sla_not_mapping", doc))

    for field in ("stakeholders", "quality", "consumer"):
        doc = _base_contract()
        doc["metadata"][field] = {"bukan": "list"}
        cases.append((f"{field}_not_list", doc))

        doc = _base_contract()
        doc["metadata"][field] = [None]
        cases.append((f"{field}_item_null", doc))

    for field in ("model", "ports"):
        doc = _base_contract()
        doc[field] = {"bukan": "list"}
        cases.append((f"{field}_not_list", doc))

        doc = _base_contract()
        doc[field] = [None]
        cases.append((f"{field}_item_null", doc))

    doc = _base_contract()
    doc["model"][0]["quality"] = {"bukan": "list"}
    cases.append(("column_quality_not_list", doc))

    doc = _base_contract()
    doc["model"][0]["quality"] = [None]
    cases.append(("column_quality_item_null", doc))

    doc = _base_contract()
    doc["model"][0]["semantic"] = "bukan objek"
    cases.append(("column_semantic_not_mapping", doc))

    return cases


@pytest.mark.asyncio
@pytest.mark.parametrize("name,doc", _structural_bad_docs(), ids=lambda v: v if isinstance(v, str) else "")
async def test_validate_rejects_bad_structure(client, admin_bypass, name, doc):
    ac, _ = client
    res = await _validate(ac, _dump(doc))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["valid"] is False
    assert body["layer"]
    assert body["errors"]
    assert isinstance(body["suggestions"], list)


@pytest.mark.asyncio
@pytest.mark.parametrize("name,doc", _structural_bad_docs(), ids=lambda v: v if isinstance(v, str) else "")
async def test_import_rejects_bad_structure(client, admin_bypass, name, doc):
    ac, mocks = client
    res = await _import(ac, _dump(doc))
    assert res.status_code == 422, res.text
    mocks["dgr"].insert_one.assert_not_called()


@pytest.mark.asyncio
async def test_non_string_text_field_does_not_500(client, admin_bypass):
    """purpose bertipe int tidak boleh menyebabkan 500 (.strip() pada int)."""
    ac, _ = client
    doc = _base_contract()
    doc["metadata"]["description"]["purpose"] = 5
    res = await _validate(ac, _dump(doc))
    assert res.status_code == 200, res.text
    assert res.json()["valid"] is False

    res = await _import(ac, _dump(doc))
    assert res.status_code == 422, res.text


@pytest.mark.asyncio
async def test_converter_failure_on_broken_input_is_not_500(client, admin_bypass):
    ac, _ = client
    doc = {"apiVersion": "v3.0.0", "kind": "DataContract", "id": "x",
           "name": "X", "schema": 5}
    res = await _validate(ac, _dump(doc))
    # format default beescout → tetap file mapping, jadi pakai format=odcs
    res = await ac.post(
        "/contracts/validate-yaml",
        params={"format": "odcs"},
        files={"file": ("t.yaml", io.BytesIO(_dump(doc)), "text/yaml")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["valid"] is False

    res = await _import(ac, _dump(doc), params={"format": "odcs"})
    assert res.status_code == 422, res.text


@pytest.mark.asyncio
async def test_converted_bad_structure_is_reported(client, admin_bypass):
    """Pemeriksaan struktur juga berlaku setelah konversi format."""
    ac, _ = client
    doc = {
        "apiVersion": "v3.0.0",
        "kind": "DataContract",
        "id": "x",
        "name": "X",
        "version": "1.0.0",
        "schema": [{"properties": "bukan-list"}],
    }
    res = await _import(ac, _dump(doc), params={"format": "odcs"})
    assert res.status_code == 422, res.text


# ─── Batas ukuran 512 KB ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_oversize_validate_returns_413(client, admin_bypass):
    ac, _ = client
    payload = b"a: " + b"x" * (512 * 1024 + 10)
    res = await _validate(ac, payload)
    assert res.status_code == 413
    assert "512" in res.json()["detail"]


@pytest.mark.asyncio
async def test_oversize_import_returns_413(client, admin_bypass):
    ac, _ = client
    payload = b"a: " + b"x" * (512 * 1024 + 10)
    res = await _import(ac, payload)
    assert res.status_code == 413
    assert "512" in res.json()["detail"]


# ─── Alias berlebihan ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_excessive_alias_is_rejected(client, admin_bypass):
    ac, _ = client
    # Dokumen kecil dengan alias bertingkat yang meledak saat dihitung.
    payload = (
        "a0: &a0 [x, x, x, x, x, x, x, x, x, x]\n"
        "a1: &a1 [*a0, *a0, *a0, *a0, *a0, *a0, *a0, *a0, *a0, *a0]\n"
        "a2: &a2 [*a1, *a1, *a1, *a1, *a1, *a1, *a1, *a1, *a1, *a1]\n"
        "a3: &a3 [*a2, *a2, *a2, *a2, *a2, *a2, *a2, *a2, *a2, *a2]\n"
        "a4: &a4 [*a3, *a3, *a3, *a3, *a3, *a3, *a3, *a3, *a3, *a3]\n"
        "a5: [*a4, *a4, *a4, *a4, *a4, *a4, *a4, *a4, *a4, *a4]\n"
    ).encode()
    res = await _validate(ac, payload)
    assert res.status_code == 200, res.text
    assert res.json()["valid"] is False


# ─── Parsing lewat threadpool ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_parsing_runs_through_threadpool(client, admin_bypass, monkeypatch):
    from app import main

    calls = []
    original = main.run_in_threadpool

    async def spy(func, *args, **kwargs):
        calls.append(func)
        return await original(func, *args, **kwargs)

    monkeypatch.setattr(main, "run_in_threadpool", spy)
    ac, _ = client
    res = await _validate(ac, _dump(_base_contract()))
    assert res.status_code == 200
    assert res.json()["valid"] is True
    assert calls


@pytest.mark.asyncio
async def test_invalid_yaml_parse_errors_are_not_500(client, admin_bypass):
    ac, _ = client
    for payload in (b"a: [1, 2", b"\xff\xfe\x00bad"):
        res = await _validate(ac, payload)
        assert res.status_code == 200, res.text
        assert res.json()["valid"] is False
        res = await _import(ac, payload)
        assert res.status_code == 422, res.text


# ─── Pydantic lapis terakhir ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pydantic_validation_rejects_missing_model(client, admin_bypass):
    ac, mocks = client
    doc = _base_contract()
    doc.pop("model")
    res = await _validate(ac, _dump(doc))
    body = res.json()
    assert body["valid"] is False, body
    fields = [e["field"] for e in body["errors"]]
    assert any("model" in f for f in fields), fields

    res = await _import(ac, _dump(doc))
    assert res.status_code == 422, res.text
    mocks["dgr"].insert_one.assert_not_called()


# ─── Normalisasi tanggal ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_yaml_dates_are_normalized_to_iso_strings(client, admin_bypass):
    ac, mocks = client
    raw = """\
standard_version: 1.0.0
contract_number: CN-DATE-1
metadata:
  version: 1.0.0
  type: CSV
  name: Tanggal
  owner: Tim Data
  effective_date: 2024-01-01
  expiry_date: 2025-12-31
  description:
    purpose: Analisis
    usage: private
  stakeholders:
    - name: Tim Sales
      role: consumer
      email: tim@example.com
      date_in: 2024-01-15
  sla:
    availability_start: 6
    availability_end: 18
    availability_unit: h
    frequency: 4
    frequency_unit: h
    effective_date: 2024-01-01
    end_of_contract: 2025-12-31
model:
  - column: id
    logical_type: UUID
    physical_type: VARCHAR(36)
    description: Identifier
    sample_value:
      - 2024-02-01
      - 2024-02-02T10:20:30+07:00
ports: []
"""
    res = await _validate(ac, raw.encode())
    assert res.status_code == 200, res.text
    assert res.json()["valid"] is True, res.json()

    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-DATE-1"}]
    res = await _import(ac, raw.encode())
    assert res.status_code == 201, res.text
    saved = mocks["dgr"].insert_one.call_args[0][0]
    assert saved["metadata"]["effective_date"] == "2024-01-01"
    assert saved["metadata"]["expiry_date"] == "2025-12-31"
    assert saved["metadata"]["stakeholders"][0]["date_in"] == "2024-01-15"
    assert saved["model"][0]["sample_value"] == [
        "2024-02-01", "2024-02-02T10:20:30+07:00"
    ]
    assert isinstance(saved["metadata"]["effective_date"], str)


# ─── Field milik server ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_import_ignores_server_owned_fields_and_keeps_unknown(client, admin_bypass):
    ac, mocks = client
    doc = _base_contract()
    doc.update({
        "created_by": "penyusup",
        "managers": ["orang-lain"],
        "approval_status": "approved",
        "pending_changes": {"x": 1},
        "pending_by": "orang-lain",
        "approval_id": "APR-123",
        "field_baru_top": "tetap-ada",
    })
    doc["metadata"]["field_baru_metadata"] = {"nilai": 1}
    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-ROBUST-1"}]

    res = await _import(ac, _dump(doc))
    assert res.status_code == 201, res.text
    saved = mocks["dgr"].insert_one.call_args[0][0]
    assert saved["created_by"] == "admin"
    assert saved["managers"] == []
    assert saved["approval_status"] is None
    assert saved["pending_changes"] is None
    assert saved["pending_by"] is None
    assert "approval_id" not in saved
    assert saved["field_baru_top"] == "tetap-ada"
    assert saved["metadata"]["field_baru_metadata"] == {"nilai": 1}


# ─── Daftar tahan dokumen rusak (display.py) ────────────────────────────────

def _good_doc(contract_number: str = "CN-GOOD") -> dict:
    doc = _base_contract()
    doc["contract_number"] = contract_number
    return doc


def _broken_doc(contract_number: str = "CN-BROKEN") -> dict:
    return {
        "contract_number": contract_number,
        "standard_version": "1.0.0",
        "metadata": {"name": "rusak"},
    }


@pytest.mark.asyncio
async def test_display_list_skips_broken_document_and_logs(caplog, monkeypatch):
    from app.core import display

    collection = MagicMock()
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[_broken_doc("CN-BROKEN"), _good_doc()])
    collection.find = MagicMock(return_value=cursor)
    monkeypatch.setattr(display, "dccollection", collection)

    with caplog.at_level(logging.WARNING, logger="beescout"):
        result = await display.display_all()
    assert [d.contract_number for d in result] == ["CN-GOOD"]
    assert "CN-BROKEN" in caplog.text


@pytest.mark.asyncio
async def test_display_single_broken_document_returns_422(monkeypatch):
    from fastapi import HTTPException
    from app.core import display

    collection = MagicMock()
    cursor = MagicMock()
    cursor.to_list = AsyncMock(return_value=[_broken_doc("CN-BROKEN")])
    collection.find = MagicMock(return_value=cursor)
    monkeypatch.setattr(display, "dccollection", collection)

    with pytest.raises(HTTPException) as exc:
        await display.display_all("CN-BROKEN")
    assert exc.value.status_code == 422
    assert "CN-BROKEN" in exc.value.detail


# ─── Nilai tidak didukung / batas ukuran ────────────────────────────────────

def _with_extra(extra: bytes) -> bytes:
    return _dump(_base_contract()) + extra


def _rejected_value_payloads():
    return [
        ("non_string_key", b"extra:\n  1: a\n"),
        ("nul_key", b'extra: {"a\\x00b": 1}\n'),
        ("int_too_large", b"extra: 9223372036854775808\n"),
        ("int_too_small", b"extra: -9223372036854775809\n"),
        ("yaml_set", b"extra: !!set {a, b}\n"),
        ("yaml_binary", b"extra: !!binary aGVsbG8=\n"),
        ("too_deep", b"extra: " + b"[" * 60 + b"1" + b"]" * 60 + b"\n"),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,extra",
    _rejected_value_payloads(),
    ids=lambda v: v if isinstance(v, str) else "",
)
async def test_validate_rejects_unstorable_or_too_deep_values(
    client, admin_bypass, name, extra
):
    ac, _ = client
    res = await _validate(ac, _with_extra(extra))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["valid"] is False, body
    assert body["layer"] == "yaml_syntax"
    assert body["errors"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,extra",
    _rejected_value_payloads(),
    ids=lambda v: v if isinstance(v, str) else "",
)
async def test_import_rejects_unstorable_or_too_deep_values(
    client, admin_bypass, name, extra
):
    ac, mocks = client
    res = await _import(ac, _with_extra(extra))
    assert res.status_code == 422, res.text
    mocks["dgr"].insert_one.assert_not_called()


@pytest.mark.asyncio
async def test_long_string_repeated_by_alias_exceeds_text_limit(client, admin_bypass):
    ac, mocks = client
    refs = ", ".join(["*x"] * 1200)
    extra = f'extra: &x "{"x" * 2000}"\nextra_copy: [{refs}]\n'.encode()
    payload = _with_extra(extra)

    res = await _validate(ac, payload)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["valid"] is False, body
    assert body["layer"] == "yaml_syntax"

    res = await _import(ac, payload)
    assert res.status_code == 422, res.text
    mocks["dgr"].insert_one.assert_not_called()


# ─── Null pada field opsional ───────────────────────────────────────────────

def _set_null(doc: dict, path: str) -> None:
    parts = path.split(".")
    for part in parts[:-1]:
        if part.endswith("]"):
            name, idx = part[:-1].split("[")
            doc = doc[name][int(idx)]
        else:
            doc = doc[part]
    last = parts[-1]
    if last.endswith("]"):
        name, idx = last[:-1].split("[")
        doc[name][int(idx)] = None
    else:
        doc[last] = None


_OPTIONAL_NULL_PATHS = [
    "metadata.description",
    "metadata.sla",
    "metadata.stakeholders",
    "metadata.quality",
    "metadata.consumer",
    "model[0].quality",
    "model[0].semantic",
    "ports",
]

_OPTIONAL_NULL_VALID_PATHS = [
    "metadata.quality",
    "metadata.consumer",
    "model[0].quality",
    "model[0].semantic",
    "ports",
]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _OPTIONAL_NULL_PATHS)
async def test_null_optional_fields_are_not_structure_errors(client, admin_bypass, path):
    ac, mocks = client
    doc = _base_contract()
    _set_null(doc, path)
    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-ROBUST-1"}]

    res = await _validate(ac, _dump(doc))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["layer"] != "yaml_structure", body
    if not body["valid"]:
        assert body["layer"] == "odcs_schema", body

    res = await _import(ac, _dump(doc))
    assert res.status_code in (201, 422), res.text


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _OPTIONAL_NULL_VALID_PATHS)
async def test_null_optional_fields_pass_when_not_required(client, admin_bypass, path):
    ac, mocks = client
    doc = _base_contract()
    _set_null(doc, path)
    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-ROBUST-1"}]

    res = await _validate(ac, _dump(doc))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["valid"] is True, body

    res = await _import(ac, _dump(doc))
    assert res.status_code == 201, res.text
    mocks["dgr"].insert_one.assert_awaited()


# ─── Alias mapping dengan tanggal ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_aliased_mapping_dates_are_all_normalized(client, admin_bypass):
    ac, mocks = client
    doc = _base_contract()
    shared = {"d": date(2024, 1, 1)}
    doc["extra"] = shared
    doc["extra_copy"] = shared
    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-ROBUST-1"}]

    res = await _import(ac, _dump(doc))
    assert res.status_code == 201, res.text
    saved = mocks["dgr"].insert_one.call_args[0][0]
    assert saved["extra"]["d"] == "2024-01-01"
    assert saved["extra_copy"]["d"] == "2024-01-01"
    assert isinstance(saved["extra"]["d"], str)
    assert isinstance(saved["extra_copy"]["d"], str)


# ─── full.yaml harus lolos ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_full_yaml_example_passes_validate_and_import(client, admin_bypass):
    full = (Path(__file__).resolve().parents[2]
            / "data-contract" / "examples" / "full.yaml").read_bytes()
    ac, mocks = client

    res = await _validate(ac, full)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["valid"] is True, body.get("errors")

    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "3oxinjpVbBefh"}]
    res = await _import(ac, full)
    assert res.status_code == 201, res.text
    mocks["dgr"].insert_one.assert_awaited_once()
