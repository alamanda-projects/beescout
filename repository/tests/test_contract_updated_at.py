"""M1 — Kontrak punya waktu ubah (`updated_at`).

Format UTC lebar tetap `YYYY-MM-DDTHH:MM:SS.mmmZ` supaya bisa diurutkan
sebagai teks. Diisi server di semua titik tulis, tidak bisa ditimpa klien,
dan skrip migrasi mengisi kontrak lama secara idempoten.
"""

import asyncio
import copy
import io
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from bson import ObjectId

FORMAT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
ROOT = Path(__file__).resolve().parents[2]


def _base_contract(contract_number="CN-UPD-1"):
    return {
        "standard_version": "0.5.0",
        "contract_number": contract_number,
        "metadata": {
            "version": "1.0.0",
            "type": "CSV",
            "name": "Kontrak Updated At",
            "owner": "Tim Data",
            "effective_date": "2024-01-01",
            "expiry_date": "2025-12-31",
            "description": {"purpose": "Uji updated_at", "usage": "private"},
            "sla": {
                "availability_start": 6,
                "availability_end": 18,
                "availability_unit": "h",
                "frequency": 4,
                "frequency_unit": "h",
            },
            "stakeholders": [
                {
                    "name": "Retno",
                    "role": "owner",
                    "username": "retno",
                    "email": "retno@example.com",
                    "date_in": "2024-01-01",
                },
                {
                    "name": "Siti",
                    "role": "consumer",
                    "username": "siti",
                    "email": "siti@example.com",
                    "date_in": "2024-01-01",
                },
            ],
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
def auth_bypass(client):
    """Admin 'tester' untuk endpoint tulis; username lain via header."""
    from app.main import app
    from fastapi import Request
    from app.core.verificator import token_verification, access_verification

    _, mocks = client
    mocks["dgr"].reset_mock()

    async def fake_user(request: Request):
        username = request.headers.get("x-test-user", "tester")
        level = "admin" if username in ("tester", "retno", "siti") else "developer"
        return {"usr": username, "lvl": level, "sts": True, "tim": "tim_test"}

    async def fake_access(*args, **kwargs):
        return None

    app.dependency_overrides[token_verification] = fake_user
    app.dependency_overrides[access_verification] = fake_access
    yield
    app.dependency_overrides.clear()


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


# ── M1_P1: waktu ubah terisi dan maju saat diubah admin ─────────────────────


@pytest.mark.asyncio
async def test_M1_P1_add_and_admin_update_set_advancing_updated_at(client, auth_bypass):
    ac, mocks = client
    mocks["dgr"].find_one.return_value = None

    res = await ac.post("/datacontract/add", json=_base_contract())
    assert res.status_code == 200, res.text
    created_at = mocks["dgr"].insert_one.await_args.args[0]["updated_at"]
    assert FORMAT.match(created_at), created_at

    mocks["dgr"].find_one.return_value = {
        "_id": "d1",
        "contract_number": "CN-UPD-1",
        "created_by": "pembuat",
        "managers": [],
        "updated_at": created_at,
    }
    await asyncio.sleep(0.01)

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-UPD-1"},
        json=_base_contract(),
    )
    assert res.status_code == 200, res.text
    set_doc = mocks["dgr"].update_one.await_args.args[1]["$set"]
    assert FORMAT.match(set_doc["updated_at"]), set_doc["updated_at"]
    assert set_doc["updated_at"] > created_at


@pytest.mark.asyncio
async def test_M1_P1_setup_sample_contracts_have_updated_at(client):
    ac, mocks = client
    mocks["usr"].find_one.return_value = None
    mocks["usr"].insert_one.return_value = None
    mocks["dgr"].insert_one.reset_mock()
    mocks["dgr"].insert_one.return_value = None

    res = await ac.post(
        "/setup",
        json={
            "username": "rootuser",
            "name": "Root User",
            "password": "Str0ng!Pass",
            "import_sample_contracts": True,
        },
    )
    assert res.status_code == 200, res.text
    inserted = [c.args[0] for c in mocks["dgr"].insert_one.call_args_list]
    assert inserted
    for doc in inserted:
        assert FORMAT.match(doc.get("updated_at", "")), doc.get("updated_at")


@pytest.mark.asyncio
async def test_M1_P1_import_yaml_sets_updated_at(client, admin_bypass):
    ac, mocks = client
    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-UPD-1"}]

    res = await ac.post(
        "/contracts/import-yaml",
        files={"file": ("t.yaml", io.BytesIO(_dump(_base_contract())), "text/yaml")},
    )
    assert res.status_code == 201, res.text
    saved = mocks["dgr"].insert_one.call_args.args[0]
    assert FORMAT.match(saved.get("updated_at", "")), saved.get("updated_at")


# ── M1_P2: pengajuan developer lalu disetujui ────────────────────────────────


def _approval_doc():
    return {
        "approval_id": "APR1",
        "type": "contract_change",
        "contract_number": "CN-UPD-1",
        "requested_by": "dev",
        "approvers": ["retno", "siti"],
        "approvers_by_role": {"owner": ["retno"], "consumer": ["siti"]},
        "fallback_roles": [],
        "votes": [],
        "status": "pending",
        "created_at": "2026-01-01T00:00:00",
        "resolved_at": None,
        "proposed_changes": {
            "standard_version": "0.5.0",
            "metadata": _base_contract()["metadata"],
            "model": _base_contract()["model"],
        },
    }


def _cursor(docs):
    cur = MagicMock()
    cur.to_list = AsyncMock(return_value=list(docs))
    return cur


@pytest.mark.asyncio
async def test_M1_P2_submit_and_partial_vote_leave_updated_at_until_approved(client, auth_bypass):
    ac, mocks = client
    existing = {
        "_id": "d1",
        "contract_number": "CN-UPD-1",
        "created_by": "dev",
        "managers": [],
        "approval_status": None,
        "updated_at": "2026-01-01T00:00:00.000Z",
    }
    mocks["dgr"].find_one.return_value = existing
    mocks["usr"].find = MagicMock(return_value=_cursor([{"username": "retno"}, {"username": "siti"}]))
    mocks["dgr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["apr"].insert_one = AsyncMock()

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-UPD-1"},
        json=_base_contract(),
        headers={"x-test-user": "dev"},
    )
    assert res.status_code == 200, res.text
    pending_set = mocks["dgr"].update_one.await_args.args[1]["$set"]
    assert "updated_at" not in pending_set
    assert pending_set["approval_status"] == "pending"
    proposed = pending_set["pending_changes"]
    assert "updated_at" not in proposed
    approval_doc = mocks["apr"].insert_one.await_args.args[0]
    assert "updated_at" not in approval_doc["proposed_changes"]

    # Vote pertama (belum konsensus) tidak mengubah kontrak.
    record = {**approval_doc, "approval_id": "APR1"}
    after_first = {**record, "votes": [{"username": "retno", "vote": "approved"}]}
    mocks["apr"].find_one = AsyncMock(side_effect=[record, after_first])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one.reset_mock()

    res = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "approved"},
        headers={"x-test-user": "retno"},
    )
    assert res.status_code == 200, res.text
    mocks["dgr"].update_one.assert_not_called()

    # Vote kedua → konsensus → updated_at maju saat diterapkan.
    after_second = {
        **record,
        "votes": [
            {"username": "retno", "vote": "approved"},
            {"username": "siti", "vote": "approved"},
        ],
    }
    mocks["apr"].find_one = AsyncMock(side_effect=[after_first, after_second])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))

    res = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "approved"},
        headers={"x-test-user": "siti"},
    )
    assert res.status_code == 200, res.text
    applied = mocks["dgr"].update_one.await_args.args[1]["$set"]
    assert FORMAT.match(applied.get("updated_at", "")), applied.get("updated_at")
    assert applied["updated_at"] > existing["updated_at"]


# ── M1_N1: updated_at dari klien diabaikan ───────────────────────────────────


@pytest.mark.asyncio
async def test_M1_N1_client_updated_at_ignored_on_add_update_and_import(client, auth_bypass, admin_bypass):
    ac, mocks = client
    fake = "1999-01-01T00:00:00.000Z"

    # add — bahkan tipe tidak biasa harus diabaikan
    add_payload = _base_contract()
    add_payload["updated_at"] = {"palsu": True}
    mocks["dgr"].find_one.return_value = None
    res = await ac.post("/datacontract/add", json=add_payload)
    assert res.status_code == 200, res.text
    added = mocks["dgr"].insert_one.await_args.args[0]["updated_at"]
    assert FORMAT.match(added)
    assert added != fake and not isinstance(added, dict)

    # update admin
    mocks["dgr"].find_one.return_value = {
        "_id": "d1",
        "contract_number": "CN-UPD-1",
        "created_by": "pembuat",
        "managers": [],
    }
    update_payload = _base_contract()
    update_payload["updated_at"] = fake
    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-UPD-1"},
        json=update_payload,
    )
    assert res.status_code == 200, res.text
    updated = mocks["dgr"].update_one.await_args.args[1]["$set"]["updated_at"]
    assert FORMAT.match(updated)
    assert updated != fake

    # import-yaml — dict mentah, nilai kiriman harus ditimpa
    doc = _base_contract()
    doc["updated_at"] = [fake]
    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-UPD-1"}]
    res = await ac.post(
        "/contracts/import-yaml",
        files={"file": ("t.yaml", io.BytesIO(_dump(doc)), "text/yaml")},
    )
    assert res.status_code == 201, res.text
    saved = mocks["dgr"].insert_one.call_args.args[0]["updated_at"]
    assert FORMAT.match(saved)
    assert saved != fake and saved != [fake]


# ── M1_N2: pengajuan ditolak tidak mengubah updated_at ──────────────────────


@pytest.mark.asyncio
async def test_M1_N2_rejected_change_leaves_updated_at_unchanged(client, auth_bypass):
    ac, mocks = client
    existing = {
        "_id": "d1",
        "contract_number": "CN-UPD-1",
        "created_by": "dev",
        "managers": [],
        "updated_at": "2026-01-01T00:00:00.000Z",
    }
    mocks["dgr"].find_one.return_value = existing
    mocks["usr"].find = MagicMock(return_value=_cursor([{"username": "retno"}, {"username": "siti"}]))
    mocks["dgr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["apr"].insert_one = AsyncMock()

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": "CN-UPD-1"},
        json=_base_contract(),
        headers={"x-test-user": "dev"},
    )
    assert res.status_code == 200, res.text
    approval_doc = mocks["apr"].insert_one.await_args.args[0]
    record = {**approval_doc, "approval_id": "APR1"}

    mocks["apr"].find_one = AsyncMock(return_value=record)
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one.reset_mock()

    res = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "rejected", "reason": "tidak setuju"},
        headers={"x-test-user": "retno"},
    )
    assert res.status_code == 200, res.text
    assert mocks["dgr"].update_one.await_args.args[1]["$set"].get("updated_at") is None
    reset_set = mocks["dgr"].update_one.await_args.args[1]["$set"]
    assert reset_set["approval_status"] == "rejected"


# ── M1_P3 / M1_N3: skrip migrasi ─────────────────────────────────────────────


def _matches(doc, flt):
    for key, cond in flt.items():
        if key == "$or":
            if not any(_matches(doc, sub) for sub in cond):
                return False
            continue
        value = doc.get(key)
        if isinstance(cond, dict):
            for op, arg in cond.items():
                if op == "$exists":
                    if (key in doc) != arg:
                        return False
                elif op == "$ne":
                    if value == arg:
                        return False
                elif op == "$in":
                    if value not in arg:
                        return False
                else:
                    raise AssertionError(f"operator tidak didukung: {op}")
        else:
            if value != cond:
                return False
    return True


class _FakeCollection:
    def __init__(self, docs):
        self.docs = [copy.deepcopy(d) for d in docs]
        self.update_calls = []

    def find(self, flt=None, projection=None):
        cur = MagicMock()
        cur.to_list = AsyncMock(
            return_value=[copy.deepcopy(d) for d in self.docs if _matches(d, flt or {})]
        )
        return cur

    async def update_one(self, flt, update):
        self.update_calls.append((flt, update))
        for doc in self.docs:
            if _matches(doc, flt):
                for k, v in update["$set"].items():
                    doc[k] = v
                return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)


def _old_contracts():
    base = datetime(2024, 5, 1, 10, 0, 0)
    oid_created = ObjectId.from_datetime(base)
    return [
        # dibuat, tanpa approval → updated_at = waktu ObjectId
        {"_id": oid_created, "contract_number": "CN-OLD-1"},
        # resolved_at approval lebih baru → menang atas ObjectId
        {
            "_id": ObjectId.from_datetime(base),
            "contract_number": "CN-OLD-2",
        },
        # updated_at null/kosong tetap diisi
        {
            "_id": ObjectId.from_datetime(base),
            "contract_number": "CN-OLD-3",
            "updated_at": None,
        },
        {
            "_id": ObjectId.from_datetime(base),
            "contract_number": "CN-OLD-4",
            "updated_at": "",
        },
        # _id bukan ObjectId, tanpa approval → waktu sekarang
        {"_id": "bukan-objectid", "contract_number": "CN-OLD-5"},
        # sudah terisi → tidak disentuh
        {
            "_id": oid_created,
            "contract_number": "CN-ALREADY",
            "updated_at": "2020-01-01T00:00:00.000Z",
        },
    ]


def _approvals():
    return [
        {
            "type": "contract_change",
            "status": "approved",
            "contract_number": "CN-OLD-2",
            "resolved_at": "2024-06-01T12:30:45.123456",
        },
        # approval ditolak / tipe lain diabaikan
        {
            "type": "contract_change",
            "status": "rejected",
            "contract_number": "CN-OLD-1",
            "resolved_at": "2025-01-01T00:00:00",
        },
        {
            "type": "rule_catalog_create",
            "status": "approved",
            "contract_number": "CN-OLD-1",
            "resolved_at": "2025-01-01T00:00:00",
        },
    ]


@pytest.mark.asyncio
async def test_M1_P3_migration_fills_old_contracts_and_second_run_changes_nothing():
    from scripts import migrate_contract_updated_at as mig

    contracts = _FakeCollection(_old_contracts())
    approvals = _FakeCollection(_approvals())
    with patch.object(mig, "dccollection", contracts), patch.object(mig, "aprcollection", approvals):
        rc = await mig.main(apply=True)
        assert rc == 0
        by_cn = {d["contract_number"]: d for d in contracts.docs}
        assert by_cn["CN-OLD-1"]["updated_at"] == "2024-05-01T10:00:00.000Z"
        assert by_cn["CN-OLD-2"]["updated_at"] == "2024-06-01T12:30:45.123Z"
        assert FORMAT.match(by_cn["CN-OLD-3"]["updated_at"])
        assert FORMAT.match(by_cn["CN-OLD-4"]["updated_at"])
        now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
        got_now = datetime.strptime(
            by_cn["CN-OLD-5"]["updated_at"], "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        assert abs((now_naive - got_now).total_seconds()) < 60
        assert by_cn["CN-ALREADY"]["updated_at"] == "2020-01-01T00:00:00.000Z"
        # filter update memuat syarat kosong supaya tidak menimpa tulisan bersamaan
        for flt, _ in contracts.update_calls:
            assert flt.get("$or"), flt

        # Putaran kedua: tidak ada perubahan.
        contracts.update_calls.clear()
        rc = await mig.main(apply=True)
        assert rc == 0
        assert contracts.update_calls == []


@pytest.mark.asyncio
async def test_M1_N3_migration_dry_run_makes_no_changes(capsys):
    from scripts import migrate_contract_updated_at as mig

    contracts = _FakeCollection(_old_contracts())
    approvals = _FakeCollection(_approvals())
    before = copy.deepcopy(contracts.docs)
    with patch.object(mig, "dccollection", contracts), patch.object(mig, "aprcollection", approvals):
        rc = await mig.main(apply=False)
    assert rc == 0
    assert contracts.update_calls == []
    assert contracts.docs == before
    assert "DRY-RUN" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_M1_P3_migration_caps_future_timestamps_to_now():
    from scripts import migrate_contract_updated_at as mig

    future_oid = ObjectId.from_datetime(datetime.now(timezone.utc) + timedelta(days=365))
    contracts = _FakeCollection([
        {"_id": future_oid, "contract_number": "CN-FUTURE"},
    ])
    approvals = _FakeCollection([])
    with patch.object(mig, "dccollection", contracts), patch.object(mig, "aprcollection", approvals):
        await mig.main(apply=True)
    value = contracts.docs[0]["updated_at"]
    assert FORMAT.match(value)
    got = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    assert got <= now_naive + timedelta(seconds=1)
