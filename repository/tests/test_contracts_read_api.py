"""M2 — Read API untuk aplikasi luar (#145).

Menguji GET /contracts dan GET /contracts/{contract_id:path} beserta
pembatasannya. Tiruan database di file ini benar-benar mengevaluasi query
Mongo ($or, $and, $elemMatch, $gte, $in, projection) supaya kesetaraan dengan
derive_team_scope() dan filter updatedSince teruji lewat jalur yang sama
dengan produksi.
"""

import copy
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml

from app.core.generator import create_jwt_token, create_jwt_token_sakey
from app.core.verificator import SA_SCOPES

ROOT = Path(__file__).resolve().parents[2]
FULL_YAML = ROOT / "data-contract" / "examples" / "full.yaml"

_MISSING = object()


# ─── Tiruan MongoDB yang mengevaluasi filter dan projection ────────────────────


def _get_field(doc, path):
    cur = doc
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return _MISSING
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit():
            idx = int(part)
            if idx >= len(cur):
                return _MISSING
            cur = cur[idx]
        else:
            return _MISSING
    return cur


def _set_path(out, path, value):
    parts = path.split(".")
    cur = out
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _delete_path(out, path):
    parts = path.split(".")
    cur = out
    for part in parts[:-1]:
        if not isinstance(cur, dict) or part not in cur:
            return
        cur = cur[part]
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)


def _eq(a, b):
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return a == b


def _compare_gte(val, target):
    if val is _MISSING or val is None:
        return False
    if isinstance(val, list):
        return any(_compare_gte(v, target) for v in val)
    try:
        return val >= target
    except TypeError:
        return False


def _op_matches(val, op, arg):
    if op == "$in":
        candidates = arg if isinstance(arg, list) else [arg]
        if isinstance(val, list):
            return any(_eq(v, c) for v in val for c in candidates)
        return any(_eq(val, c) for c in candidates)
    if op == "$gte":
        return _compare_gte(val, arg)
    if op == "$elemMatch":
        if not isinstance(val, list):
            return False
        return any(
            isinstance(item, dict) and _match_query(item, arg)
            for item in val
        )
    if op == "$type":
        if val is _MISSING:
            return False
        types = {"string": str, "array": list, "object": dict, "int": int}
        expected = types.get(arg)
        return expected is not None and isinstance(val, expected)
    if op == "$regex":
        if not isinstance(val, str):
            return False
        return re.search(arg, val) is not None
    if op == "$exists":
        return (val is not _MISSING) == bool(arg)
    if op == "$not":
        return not _condition_matches(val, arg)
    if op == "$ne":
        return not _condition_matches(val, {"$eq": arg})
    if op == "$eq":
        if val is _MISSING:
            return arg is None
        return _eq(val, arg)
    raise NotImplementedError(f"operator tidak didukung di tiruan: {op}")


def _condition_matches(val, cond):
    if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
        return all(_op_matches(val, op, arg) for op, arg in cond.items())
    if cond is None:
        return val is _MISSING or val is None
    if val is _MISSING:
        return False
    if isinstance(val, list):
        return any(_eq(v, cond) for v in val)
    return _eq(val, cond)


def _field_matches(doc, field, cond):
    return _condition_matches(_get_field(doc, field), cond)


def _match_query(doc, query):
    if not isinstance(doc, dict):
        return False
    for key, cond in (query or {}).items():
        if key == "$or":
            if not any(_match_query(doc, sub) for sub in cond):
                return False
        elif key == "$and":
            if not all(_match_query(doc, sub) for sub in cond):
                return False
        elif key.startswith("$"):
            raise NotImplementedError(f"operator query tidak didukung: {key}")
        else:
            if not _field_matches(doc, key, cond):
                return False
    return True


def _project(doc, projection):
    if not projection:
        return copy.deepcopy(doc)
    inclusion = any(v for k, v in projection.items() if k != "_id")
    if inclusion:
        out = {}
        if projection.get("_id", 1) and "_id" in doc:
            out["_id"] = doc["_id"]
        for path, flag in projection.items():
            if not flag or path == "_id":
                continue
            val = _get_field(doc, path)
            if val is not _MISSING:
                _set_path(out, path, copy.deepcopy(val))
        return out
    out = copy.deepcopy(doc)
    for path, flag in projection.items():
        if flag == 0:
            _delete_path(out, path)
    return out


class _Cursor:
    def __init__(self, docs):
        self.docs = docs

    async def to_list(self, _length):
        return self.docs

    def __aiter__(self):
        async def gen():
            for doc in self.docs:
                yield doc

        return gen()


class FakeCollection:
    """Koleksi in-memory dengan evaluator query cukup untuk rute yang diuji."""

    def __init__(self, docs):
        self.docs = docs

    def find(self, query=None, projection=None):
        matched = [
            _project(doc, projection)
            for doc in self.docs
            if isinstance(doc, dict) and _match_query(doc, query or {})
        ]
        return _Cursor(matched)

    async def find_one(self, query=None, projection=None):
        for doc in self.docs:
            if isinstance(doc, dict) and _match_query(doc, query or {}):
                return _project(doc, projection)
        return None


def _wire(mocks, users, contracts):
    usr = FakeCollection(users)
    dgr = FakeCollection(contracts)
    mocks["usr"].find_one.side_effect = usr.find_one
    mocks["usr"].find = MagicMock(side_effect=usr.find)
    mocks["dgr"].find_one.side_effect = dgr.find_one
    mocks["dgr"].find = MagicMock(side_effect=dgr.find)
    return usr, dgr


# ─── Data & sesi uji ───────────────────────────────────────────────────────────


def _user(username, level="developer", domain="tim-a"):
    return {
        "username": username,
        "name": username.title(),
        "type": "user",
        "is_active": True,
        "group_access": level,
        "data_domain": domain,
    }


def _sa_headers(users, creator, scopes=("contracts:read",)):
    client_id = f"sa-{creator['username']}-{len(users)}"
    users.append({
        "client_id": client_id,
        "type": "sa",
        "is_active": True,
        "generated_by": creator["username"],
        "scopes": list(scopes),
        "data_domain": creator.get("data_domain"),
    })
    token = create_jwt_token_sakey(
        {
            "client_id": client_id,
            "cln": client_id,
            "usr": creator["username"],
            "lvl": creator["group_access"],
            "sts": True,
            "tim": creator.get("data_domain"),
        },
        5,
    )
    return {"Cookie": f"access_token=Bearer {token}"}


def _user_headers(user):
    token = create_jwt_token(
        {
            "usr": user["username"],
            "lvl": user["group_access"],
            "sts": True,
            "tim": user.get("data_domain"),
        },
        5,
    )
    return {"Cookie": f"access_token=Bearer {token}"}


def _contract(
    cn,
    *,
    name=None,
    owner="marketing division",
    type_="CSV",
    version="1.0.0",
    effective_date=None,
    expiry_date=None,
    stakeholders=None,
    updated_at="2026-06-01T12:00:00.000Z",
    created_by="pemilik",
    managers=None,
):
    meta = {
        "name": name if name is not None else f"Kontrak {cn}",
        "owner": owner,
        "type": type_,
        "version": version,
        "effective_date": effective_date,
        "expiry_date": expiry_date,
        "stakeholders": stakeholders if stakeholders is not None else [],
        "sla": {
            "availability_start": 0,
            "availability_end": 23,
            "availability_unit": "h",
            "frequency": 1,
            "frequency_unit": "d",
            "retention": 1,
            "retention_unit": "tahun",
        },
        "description": {"purpose": "Uji", "usage": "private"},
    }
    doc = {
        "standard_version": "0.5.0",
        "contract_number": cn,
        "metadata": meta,
        "model": [
            {
                "column": "id",
                "logical_type": "UUID",
                "physical_type": "VARCHAR(36)",
                "description": "Identifier",
            }
        ],
        "ports": [],
        "created_by": created_by,
        "managers": managers or [],
    }
    if updated_at is not None:
        doc["updated_at"] = updated_at
    return doc


def _today():
    return datetime.now(timezone.utc).date()


def _ids(body):
    return [item["id"] for item in body["items"]]


# ─── M2-P1 .. M2-P4 ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_M2_P1_admin_sa_key_lists_all_pages_without_duplicates(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    contracts = [
        _contract(f"CN-{i:03d}", owner="marketing division")
        for i in range(1, 6)
    ]
    _wire(mocks, users, contracts)
    headers = _sa_headers(users, admin)

    seen = []
    for page in (1, 2, 3):
        res = await ac.get(
            f"/contracts?page={page}&limit=2", headers=headers
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["total"] == 5
        assert body["page"] == page
        assert body["limit"] == 2
        seen.extend(_ids(body))

    assert seen == [f"CN-{i:03d}" for i in range(1, 6)]
    assert len(seen) == len(set(seen))


@pytest.mark.asyncio
async def test_M2_P1_list_item_shape_and_default_limit(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    contracts = [_contract(f"CN-{i:03d}") for i in range(1, 56)]
    _wire(mocks, users, contracts)
    headers = _sa_headers(users, admin)

    res = await ac.get("/contracts", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["page"] == 1
    assert body["limit"] == 50
    assert body["total"] == 55
    assert len(body["items"]) == 50

    item = body["items"][0]
    assert set(item) == {
        "id", "name", "owner", "domain", "type", "version", "status", "updatedAt"
    }
    assert item["id"] == "CN-001"
    assert item["name"] == "Kontrak CN-001"
    assert item["owner"] == "marketing division"
    assert item["domain"] == "marketing division"
    assert item["type"] == "CSV"
    assert item["version"] == "1.0.0"
    assert item["status"] == "active"
    assert item["updatedAt"] == "2026-06-01T12:00:00.000Z"

    res_max = await ac.get("/contracts?limit=200", headers=headers)
    assert res_max.status_code == 200
    assert len(res_max.json()["items"]) == 55


@pytest.mark.asyncio
async def test_M2_P2_updated_since_before_exact_and_after(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    contracts = [
        _contract("CN-1", updated_at="2026-06-01T12:00:00.000Z"),
    ]
    _wire(mocks, users, contracts)
    headers = _sa_headers(users, admin)

    before = await ac.get(
        "/contracts?updatedSince=2026-06-01T11:59:59Z", headers=headers
    )
    assert before.status_code == 200, before.text
    assert _ids(before.json()) == ["CN-1"]

    exact = await ac.get(
        "/contracts?updatedSince=2026-06-01T12:00:00.000Z", headers=headers
    )
    assert exact.status_code == 200, exact.text
    assert _ids(exact.json()) == ["CN-1"]

    after = await ac.get(
        "/contracts?updatedSince=2026-06-01T12:00:01Z", headers=headers
    )
    assert after.status_code == 200, after.text
    assert _ids(after.json()) == []


@pytest.mark.asyncio
async def test_M2_P3_detail_full_yaml_contains_all_quality_rules(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    full = yaml.safe_load(FULL_YAML.read_text())
    full["pending_changes"] = {"rahasia": "tidak-boleh-bocor"}
    _wire(mocks, users, [full])
    headers = _sa_headers(users, admin)

    res = await ac.get("/contracts/3oxinjpVbBefh", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["apiVersion"] == "v3.0.0"
    assert body["kind"] == "DataContract"
    assert body["id"] == "3oxinjpVbBefh"

    dataset_codes = {q["code"] for q in full["metadata"]["quality"]}
    column_codes = {
        q["code"]
        for col in full["model"]
        for q in (col.get("quality") or [])
    }
    odcs_dataset = {q["id"] for q in body["quality"]}
    odcs_columns = {
        q["id"]
        for prop in body["schema"][0]["properties"]
        for q in (prop.get("quality") or [])
    }
    assert dataset_codes <= odcs_dataset
    assert column_codes <= odcs_columns

    raw = json.dumps(body)
    assert "pending_changes" not in raw
    assert "tidak-boleh-bocor" not in raw


@pytest.mark.asyncio
async def test_M2_P3_detail_id_with_slash_and_broken_doc_422(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    slash_doc = _contract("CN/2026/001")
    broken = _contract("CN-RUSAK")
    broken["metadata"] = "bukan-dict"
    _wire(mocks, users, [slash_doc, broken])
    headers = _sa_headers(users, admin)

    res = await ac.get("/contracts/CN/2026/001", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["id"] == "CN/2026/001"

    broken_res = await ac.get("/contracts/CN-RUSAK", headers=headers)
    assert broken_res.status_code == 422, broken_res.text
    detail = broken_res.json()["detail"]
    assert detail
    assert "bukan-dict" not in detail
    assert "attribute" not in detail
    assert "object" not in detail


@pytest.mark.asyncio
async def test_M2_P4_contract_without_readable_updated_at_always_included(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    contracts = [
        _contract("CN-NONE", updated_at=None),
        _contract("CN-EMPTY", updated_at=""),
        _contract("CN-ANGKA", updated_at=12345),
        _contract("CN-RUSAK", updated_at="bukan-waktu"),
        _contract("CN-MIN", updated_at="0001-01-01T00:00:00+14:00"),
        _contract("CN-MAKS", updated_at="9999-12-31T23:59:59-14:00"),
        _contract("CN-LAMA", updated_at="2020-01-01T00:00:00.000Z"),
    ]
    _wire(mocks, users, contracts)
    headers = _sa_headers(users, admin)

    res = await ac.get(
        "/contracts?updatedSince=2030-01-01T00:00:00Z", headers=headers
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert _ids(body) == [
        "CN-ANGKA", "CN-EMPTY", "CN-MAKS", "CN-MIN", "CN-NONE", "CN-RUSAK",
    ]
    assert body["total"] == 6

    none_item = next(i for i in body["items"] if i["id"] == "CN-NONE")
    assert none_item["updatedAt"] is None
    angka_item = next(i for i in body["items"] if i["id"] == "CN-ANGKA")
    assert angka_item["updatedAt"] is None


# ─── M2-N1 .. M2-N4 ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_M2_N1_developer_sa_key_only_sees_own_team_and_managed(client):
    ac, mocks = client
    dev = _user("dev-a", level="developer", domain="tim-a")
    teammate = _user("rekan-a", level="developer", domain="tim-a")
    other = _user("dev-b", level="developer", domain="tim-b")
    users = [dev, teammate, other]

    contracts = [
        _contract(
            "CN-TIM",
            created_by="orang-lain",
            stakeholders=[
                {"role": "consumer", "username": "rekan-a"},
            ],
        ),
        _contract(
            "CN-TIM-LAIN",
            created_by="orang-lain",
            stakeholders=[
                {"role": "producer", "username": "dev-b"},
            ],
        ),
        _contract("CN-BUAT", created_by="dev-a"),
        _contract("CN-KELOLA", created_by="orang-lain", managers=["dev-a"]),
        _contract(
            "CN-REVIEWER",
            created_by="orang-lain",
            stakeholders=[
                {"role": "reviewer", "username": "rekan-a"},
            ],
        ),
        _contract(
            "CN-OWNER",
            created_by="orang-lain",
            stakeholders=[
                {"role": "owner", "username": "rekan-a"},
            ],
        ),
    ]
    _wire(mocks, users, contracts)
    headers = _sa_headers(users, dev)

    res = await ac.get("/contracts", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert _ids(body) == ["CN-BUAT", "CN-KELOLA", "CN-TIM"]
    assert body["total"] == 3

    hidden = await ac.get("/contracts/CN-TIM-LAIN", headers=headers)
    assert hidden.status_code == 404
    missing = await ac.get("/contracts/CN-TIDAK-ADA", headers=headers)
    assert missing.status_code == 404
    assert hidden.json()["detail"] == missing.json()["detail"]

    assert (await ac.get("/contracts/CN-TIM", headers=headers)).status_code == 200
    assert (await ac.get("/contracts/CN-BUAT", headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_M2_N1_empty_team_has_no_stakeholder_access(client):
    ac, mocks = client
    nobody = _user("tanpa-tim", level="developer", domain=None)
    teammate = _user("rekan-a", level="developer", domain="tim-a")
    users = [nobody, teammate]
    contracts = [
        _contract(
            "CN-TIM",
            created_by="orang-lain",
            stakeholders=[{"role": "consumer", "username": "rekan-a"}],
        ),
    ]
    _wire(mocks, users, contracts)
    headers = _sa_headers(users, nobody)

    res = await ac.get("/contracts", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["total"] == 0
    assert (await ac.get("/contracts/CN-TIM", headers=headers)).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,param",
    [
        ("updatedSince=kemarin", "updatedSince"),
        ("updatedSince=0001-01-01T00:00:00%2B14:00", "updatedSince"),
        ("updatedSince=9999-12-31T23:59:59-14:00", "updatedSince"),
        ("limit=0", "limit"),
        ("limit=100000", "limit"),
        ("page=-1", "page"),
        ("status=ngawur", "status"),
    ],
)
async def test_M2_N2_invalid_query_params_422_mentions_param(
    client, query, param
):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    _wire(mocks, users, [])
    headers = _sa_headers(users, admin)

    res = await ac.get(f"/contracts?{query}", headers=headers)

    assert res.status_code == 422, res.text
    assert param in json.dumps(res.json())


@pytest.mark.asyncio
async def test_M2_N3_scoped_sa_key_denied_on_write_endpoints(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    _wire(mocks, users, [])
    headers = _sa_headers(users, admin)

    res_add = await ac.post("/datacontract/add", headers=headers, json={})
    assert res_add.status_code == 403, res_add.text

    for path in ("/contracts/validate-yaml", "/contracts/import-yaml"):
        res = await ac.post(
            path,
            headers=headers,
            files={"file": ("full.yaml", FULL_YAML.read_bytes(), "text/yaml")},
        )
        assert res.status_code == 403, (path, res.text)

    assert all(
        method == "GET" for method, _ in SA_SCOPES["contracts:read"]
    )


@pytest.mark.asyncio
async def test_M2_N3_admin_session_can_still_validate_yaml(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    _wire(mocks, users, [])

    res = await ac.post(
        "/contracts/validate-yaml",
        headers=_user_headers(admin),
        files={"file": ("full.yaml", FULL_YAML.read_bytes(), "text/yaml")},
    )
    assert res.status_code == 200, res.text
    assert res.json()["valid"] is True, res.json().get("errors")


@pytest.mark.asyncio
async def test_M2_N4_broken_contracts_do_not_break_list(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]

    rusak_meta = _contract("CN-RUSAK-META")
    rusak_meta["metadata"] = "bukan-dict"

    rusak_stake = _contract("CN-RUSAK-STAKE")
    rusak_stake["metadata"]["stakeholders"] = "bukan-list"
    rusak_stake["metadata"]["name"] = 123
    rusak_stake["metadata"]["owner"] = ["bukan", "string"]
    rusak_stake["metadata"]["sla"] = "bukan-dict"

    tanpa_cn = _contract("")
    tanpa_cn.pop("contract_number")
    kosong_cn = _contract("   ")
    angka_cn = _contract("CN-ANGKA")
    angka_cn["contract_number"] = 999
    baik = _contract("CN-BAIK")

    _wire(mocks, users, [
        rusak_meta, rusak_stake, tanpa_cn, kosong_cn, angka_cn, baik,
    ])
    headers = _sa_headers(users, admin)

    res = await ac.get("/contracts", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == 3
    assert _ids(body) == ["CN-BAIK", "CN-RUSAK-META", "CN-RUSAK-STAKE"]

    rusak_meta_item = next(i for i in body["items"] if i["id"] == "CN-RUSAK-META")
    assert rusak_meta_item["name"] is None
    assert rusak_meta_item["owner"] is None
    assert rusak_meta_item["domain"] is None
    assert rusak_meta_item["type"] is None
    assert rusak_meta_item["status"] == "active"

    rusak_stake_item = next(i for i in body["items"] if i["id"] == "CN-RUSAK-STAKE")
    assert rusak_stake_item["name"] is None
    assert rusak_stake_item["owner"] is None
    assert rusak_stake_item["domain"] is None


# ─── M2-L1 .. M2-L5 (aturan filter, konverter, scope) ──────────────────────────


@pytest.mark.asyncio
async def test_M2_L2_domain_filter_trim_case_insensitive_exact(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    contracts = [
        _contract("CN-1", owner="Marketing Division"),
        _contract("CN-2", owner="marketing division"),
        _contract("CN-3", owner="marketing division extra"),
        _contract("CN-4", owner="lain"),
    ]
    _wire(mocks, users, contracts)
    headers = _sa_headers(users, admin)

    res = await ac.get(
        "/contracts?domain=%20marketing%20division%20", headers=headers
    )
    assert res.status_code == 200, res.text
    assert _ids(res.json()) == ["CN-1", "CN-2"]


@pytest.mark.asyncio
async def test_M2_L2_status_rules_including_last_expiry_day_and_legacy_sla(client):
    ac, mocks = client
    admin = _user("adm", level="admin", domain="admin")
    users = [admin]
    today = _today()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    today_s = today.isoformat()

    contracts = [
        _contract("CN-ACTIVE", effective_date=yesterday, expiry_date=today_s),
        _contract("CN-UPCOMING", effective_date=tomorrow, expiry_date=None),
        _contract("CN-EXPIRED", effective_date=yesterday, expiry_date=yesterday),
        _contract("CN-NO-DATE", effective_date=None, expiry_date=""),
        _contract("CN-BAD-DATE", effective_date="ngawur", expiry_date="juga"),
    ]
    legacy = _contract("CN-LEGACY-SLA", effective_date=None, expiry_date=None)
    legacy["metadata"].pop("effective_date")
    legacy["metadata"].pop("expiry_date")
    legacy["metadata"]["sla"]["effective_date"] = "2020-01-01"
    legacy["metadata"]["sla"]["expiry_date"] = "2020-02-01"
    contracts.append(legacy)
    iso_dt = _contract(
        "CN-ISO-DT",
        effective_date=f"{yesterday}T10:00:00+07:00",
        expiry_date=f"{today_s}T23:59:59Z",
    )
    contracts.append(iso_dt)

    _wire(mocks, users, contracts)
    headers = _sa_headers(users, admin)

    res = await ac.get("/contracts?limit=200", headers=headers)
    assert res.status_code == 200, res.text
    statuses = {item["id"]: item["status"] for item in res.json()["items"]}
    assert statuses["CN-ACTIVE"] == "active"
    assert statuses["CN-ISO-DT"] == "active"
    assert statuses["CN-UPCOMING"] == "upcoming"
    assert statuses["CN-EXPIRED"] == "expired"
    assert statuses["CN-NO-DATE"] == "active"
    assert statuses["CN-BAD-DATE"] == "active"
    assert statuses["CN-LEGACY-SLA"] == "expired"

    for wanted in ("upcoming", "active", "expired"):
        filtered = await ac.get(
            f"/contracts?limit=200&status={wanted}", headers=headers
        )
        assert filtered.status_code == 200
        got = filtered.json()
        assert got["items"]
        assert all(item["status"] == wanted for item in got["items"])
        assert got["total"] == len(got["items"])


@pytest.mark.asyncio
async def test_M2_L3_odcs_dict_split_keeps_yaml_output_identical():
    from app.addons.converters.odcs import (
        beescout_to_odcs,
        beescout_to_odcs_dict,
    )

    contract = yaml.safe_load(FULL_YAML.read_text())
    as_dict = beescout_to_odcs_dict(contract)
    rendered = beescout_to_odcs(contract)
    expected_header = (
        "# Data contract di-export dari BeeScout ke format ODCS v3.\n"
        "# Field BeeScout-specific (consumer, consumption_mode, frequency_cron,\n"
        "# ports, is_clustered/is_audit, examples) disimpan di customProperties\n"
        "# agar tidak hilang. Pemetaan: data-contract/docs/comparison-odcs.md\n"
    )
    expected = expected_header + yaml.safe_dump(
        as_dict, sort_keys=False, allow_unicode=True, default_flow_style=False
    )
    assert rendered == expected
    assert yaml.safe_load(rendered[len(expected_header):]) == as_dict


def test_M2_N2_parse_utc_rejects_out_of_range_offsets():
    from app.core.timestamps import parse_utc

    assert parse_utc("0001-01-01T00:00:00+14:00") is None
    assert parse_utc("9999-12-31T23:59:59-14:00") is None

    # Nilai yang masih masuk akal tetap terbaca.
    assert parse_utc("2026-06-01T12:00:00Z") == datetime(2026, 6, 1, 12, 0, 0)
    assert parse_utc("2026-06-01T19:00:00+07:00") == datetime(2026, 6, 1, 12, 0, 0)
    assert parse_utc("0001-01-01T00:00:00+00:00") == datetime(1, 1, 1)
    assert parse_utc("9999-12-31T23:59:59+00:00") == datetime(9999, 12, 31, 23, 59, 59)
    assert parse_utc("0001-01-01T00:00:00-14:00") == datetime(1, 1, 1, 14, 0, 0)
    assert parse_utc("9999-12-31T23:59:59+14:00") == datetime(9999, 12, 31, 9, 59, 59)


def test_M2_N2_format_utc_always_four_digit_year():
    from app.core.timestamps import format_utc

    assert format_utc(datetime(1, 1, 1, 0, 0, 0)) == "0001-01-01T00:00:00.000Z"
    assert format_utc(datetime(99, 12, 31, 1, 2, 3, 456789)) == "0099-12-31T01:02:03.456Z"
    assert format_utc(datetime(2026, 6, 1, 12, 0, 0, 999999)) == "2026-06-01T12:00:00.999Z"


def test_M2_L4_sa_scopes_register_exact_route_templates():
    allowed = SA_SCOPES["contracts:read"]
    assert ("GET", "/contracts") in allowed
    assert ("GET", "/contracts/{contract_id:path}") in allowed
    assert ("POST", "/contracts/validate-yaml") not in allowed
    assert ("POST", "/contracts/import-yaml") not in allowed
    assert all(method == "GET" for method, _ in allowed)
