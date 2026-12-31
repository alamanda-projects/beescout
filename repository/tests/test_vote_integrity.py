"""
Tests integritas vote approval (#186).

Cakupan:
- Nilai vote di luar approved/rejected ditolak 422 dan tidak tersimpan.
- Vote disimpan atomik hanya bila approval masih pending dan user belum vote.
- Perubahan status hanya diterapkan oleh request yang berhasil klaim.
- Bila penerapan gagal karena exception, status dikembalikan ke pending.
- Vote lama yang nilainya tidak dikenal boleh diganti oleh user yang sama.
- Dua vote bersamaan (setuju vs tolak, atau dua rule approval) hanya
  menghasilkan satu hasil; rule katalog masuk tepat sekali.
"""

import asyncio
import copy
import re
from types import SimpleNamespace

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ─── Koleksi tiruan kecil: meniru filter + update atomik MongoDB ─────────────

class _Result:
    def __init__(self, modified_count):
        self.modified_count = modified_count


def _get_field(doc, path):
    cur = doc
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list):
            cur = [x.get(part) for x in cur if isinstance(x, dict)]
        else:
            return None
    return cur


def _matches(doc, flt):
    for key, cond in flt.items():
        if key == "$or":
            if not any(_matches(doc, sub) for sub in cond):
                return False
            continue
        value = _get_field(doc, key)
        if isinstance(cond, dict):
            for op, arg in cond.items():
                if op == "$ne":
                    if isinstance(value, list):
                        if arg in value:
                            return False
                    elif value == arg:
                        return False
                elif op == "$nin":
                    if isinstance(value, list):
                        if any(v in arg for v in value):
                            return False
                    elif value in arg:
                        return False
                elif op == "$in":
                    if isinstance(value, list):
                        if not any(v in arg for v in value):
                            return False
                    elif value not in arg:
                        return False
                elif op == "$elemMatch":
                    if not isinstance(value, list):
                        return False
                    if not any(_matches(item, arg) for item in value):
                        return False
                else:
                    raise AssertionError(f"operator tidak didukung: {op}")
        else:
            if isinstance(value, list):
                if cond not in value:
                    return False
            elif value != cond:
                return False
    return True


def _eval_expr(expr, doc, variables=None):
    variables = variables or {}
    if isinstance(expr, str):
        if expr.startswith("$$"):
            var, _, field = expr[2:].partition(".")
            obj = variables[var]
            return obj.get(field) if field else obj
        if expr.startswith("$"):
            return _get_field(doc, expr[1:])
        return expr
    if isinstance(expr, list):
        return [_eval_expr(e, doc, variables) for e in expr]
    if isinstance(expr, dict):
        if "$literal" in expr:
            return expr["$literal"]
        if "$concatArrays" in expr:
            out = []
            for part in expr["$concatArrays"]:
                out.extend(_eval_expr(part, doc, variables))
            return out
        if "$filter" in expr:
            spec = expr["$filter"]
            source = _eval_expr(spec["input"], doc, variables)
            out = []
            for item in source:
                scope = {**variables, spec["as"]: item}
                if _eval_cond(spec["cond"], doc, scope):
                    out.append(item)
            return out
        return {k: _eval_expr(v, doc, variables) for k, v in expr.items()}
    return expr


def _eval_cond(cond, doc, variables):
    if isinstance(cond, dict):
        if "$ne" in cond:
            a, b = cond["$ne"]
            return _eval_expr(a, doc, variables) != _eval_expr(b, doc, variables)
        return {k: _eval_expr(v, doc, variables) for k, v in cond.items()}
    return _eval_expr(cond, doc, variables)


def _set_dotted(doc, path, value):
    parts = path.split(".")
    cur = doc
    for part in parts[:-1]:
        cur = cur[part]
    cur[parts[-1]] = value


def _apply_update(doc, update):
    if isinstance(update, list):
        for stage in update:
            if "$set" in stage:
                for key, expr in stage["$set"].items():
                    _set_dotted(doc, key, _eval_expr(expr, doc))
            else:
                raise AssertionError(f"stage tidak didukung: {stage}")
        return
    for op, fields in update.items():
        if op == "$push":
            for key, value in fields.items():
                doc.setdefault(key, []).append(copy.deepcopy(value))
        elif op == "$set":
            for key, value in fields.items():
                _set_dotted(doc, key, copy.deepcopy(value))
        elif op == "$pull":
            for key, cond in fields.items():
                doc[key] = [x for x in doc.get(key, []) if not _matches(x, cond)]
        else:
            raise AssertionError(f"operator update tidak didukung: {op}")


class _Cursor:
    def __init__(self, docs):
        self._docs = docs

    async def to_list(self, _):
        return copy.deepcopy(self._docs)


class FakeCollection:
    """Koleksi in-memory; satu find/update tidak tersusup oleh await lain."""

    def __init__(self, docs=None, yield_points=False):
        self.docs = [copy.deepcopy(d) for d in (docs or [])]
        self.yield_points = yield_points
        self.update_calls = []
        self.inserted = []

    async def _yield(self):
        if self.yield_points:
            await asyncio.sleep(0)

    async def find_one(self, flt, projection=None):
        await self._yield()
        for doc in self.docs:
            if _matches(doc, flt):
                return copy.deepcopy(doc)
        return None

    def find(self, flt, projection=None):
        return _Cursor([d for d in self.docs if _matches(d, flt)])

    async def update_one(self, flt, update, *args, **kwargs):
        self.update_calls.append((flt, update))
        await self._yield()
        for doc in self.docs:
            if _matches(doc, flt):
                _apply_update(doc, update)
                return _Result(1)
        return _Result(0)

    async def insert_one(self, doc):
        await self._yield()
        self.docs.append(copy.deepcopy(doc))
        self.inserted.append(copy.deepcopy(doc))
        return SimpleNamespace(inserted_id="cd")


@pytest.fixture
def auth_headers(client):
    """Override auth: username diambil dari header x-test-user per request."""
    from app.main import app
    from fastapi import Request
    from app.core.verificator import token_verification, access_verification

    async def fake_user(request: Request):
        username = request.headers.get("x-test-user", "bambang")
        level = "admin" if username in ("retno", "bambang", "root") else "developer"
        return {"usr": username, "lvl": level, "sts": True}

    async def fake_access(*args, **kwargs):
        return None

    app.dependency_overrides[token_verification] = fake_user
    app.dependency_overrides[access_verification] = fake_access
    yield
    app.dependency_overrides.clear()


def _approval(**overrides):
    doc = {
        "approval_id": "APR1",
        "type": "contract_change",
        "contract_number": "CN1",
        "status": "pending",
        "approvers": ["bambang", "retno"],
        "approvers_by_role": {"owner": ["bambang", "retno"]},
        "votes": [],
        "proposed_changes": {"metadata": {"name": "Updated"}},
    }
    doc.update(overrides)
    return doc


# ─── Validasi input vote ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_unknown_vote_value_is_422_and_not_stored(client, auth_headers):
    ac, mocks = client
    existing = _approval()
    mocks["apr"].find_one = AsyncMock(return_value=existing)
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))

    resp = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "mungkin"},
        headers={"x-test-user": "bambang"},
    )
    assert resp.status_code == 422
    mocks["apr"].update_one.assert_not_called()


# ─── Penyimpanan vote atomik ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_vote_stored_with_pending_and_unique_user_filter(client, auth_headers):
    ac, mocks = client
    existing = _approval(votes=[{"username": "retno", "vote": "approved"}])
    updated = {**existing, "votes": existing["votes"] + [{"username": "bambang", "vote": "approved"}]}
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, updated])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))

    resp = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "approved"},
        headers={"x-test-user": "bambang"},
    )
    assert resp.status_code == 200

    vote_filter, vote_update = mocks["apr"].update_one.await_args_list[0].args
    assert vote_filter == {
        "approval_id": "APR1",
        "status": "pending",
        "votes.username": {"$ne": "bambang"},
    }
    assert vote_update["$push"]["votes"]["username"] == "bambang"
    assert vote_update["$push"]["votes"]["vote"] == "approved"


@pytest.mark.asyncio
async def test_duplicate_vote_returns_409_when_atomic_update_loses_race(client, auth_headers):
    ac, mocks = client
    existing = _approval()  # saat dibaca, bambang belum vote
    current = _approval(votes=[{"username": "bambang", "vote": "approved"}])
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, current])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=0))
    mocks["dgr"].update_one = AsyncMock()

    resp = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "approved"},
        headers={"x-test-user": "bambang"},
    )
    assert resp.status_code == 409
    assert "sudah memberikan vote" in resp.json()["detail"]
    mocks["dgr"].update_one.assert_not_called()


@pytest.mark.asyncio
async def test_vote_on_already_resolved_returns_409_with_status(client, auth_headers):
    ac, mocks = client
    existing = _approval()
    current = _approval(status="rejected")
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, current])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=0))

    resp = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "approved"},
        headers={"x-test-user": "bambang"},
    )
    assert resp.status_code == 409
    assert "Approval sudah rejected" in resp.json()["detail"]


# ─── Klaim status dan rollback exception ────────────────────────────────────

@pytest.mark.asyncio
async def test_claim_failure_does_not_apply_changes(client, auth_headers):
    ac, mocks = client
    existing = _approval(votes=[{"username": "retno", "vote": "approved"}])
    updated = {**existing, "votes": existing["votes"] + [{"username": "bambang", "vote": "approved"}]}
    resolved = {**existing, "status": "rejected"}
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, updated, resolved])
    mocks["apr"].update_one = AsyncMock(side_effect=[
        MagicMock(modified_count=1),  # push vote
        MagicMock(modified_count=0),  # klaim status kalah
    ])
    mocks["dgr"].update_one = AsyncMock()

    resp = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "approved"},
        headers={"x-test-user": "bambang"},
    )
    assert resp.status_code == 409
    assert "Approval sudah rejected" in resp.json()["detail"]
    mocks["dgr"].update_one.assert_not_called()

    claim_filter, claim_update = mocks["apr"].update_one.await_args_list[1].args
    assert claim_filter == {"approval_id": "APR1", "status": "pending"}
    assert claim_update == {"$set": {"status": "approved", "resolved_at": claim_update["$set"]["resolved_at"]}}


@pytest.mark.asyncio
async def test_apply_exception_restores_pending(client, auth_headers):
    ac, mocks = client
    existing = _approval(votes=[{"username": "retno", "vote": "approved"}])
    updated = {**existing, "votes": existing["votes"] + [{"username": "bambang", "vote": "approved"}]}
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, updated])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one = AsyncMock(side_effect=RuntimeError("db down"))

    with pytest.raises(RuntimeError):
        await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "bambang"},
        )

    calls = mocks["apr"].update_one.await_args_list
    assert len(calls) == 3
    rollback_filter, rollback_update = calls[2].args
    assert rollback_filter == {"approval_id": "APR1", "status": "approved"}
    assert rollback_update["$set"]["status"] == "pending"
    assert rollback_update["$set"]["resolved_at"] is None


# ─── Vote lama tidak dikenal & balapan ──────────────────────────────────────

@pytest.mark.asyncio
async def test_invalid_legacy_vote_can_be_replaced_atomically(client, auth_headers):
    ac, _ = client
    apr = FakeCollection([_approval(votes=[{"username": "bambang", "vote": "mungkin"}])])
    dgr = FakeCollection([{"contract_number": "CN1"}])

    with patch("app.main.aprcollection", apr), patch("app.main.dccollection", dgr):
        resp = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "bambang"},
        )

    assert resp.status_code == 200
    final = apr.docs[0]
    assert final["status"] == "approved"
    assert len(final["votes"]) == 1
    assert final["votes"][0]["username"] == "bambang"
    assert final["votes"][0]["vote"] == "approved"
    assert dgr.docs[0]["metadata"] == {"name": "Updated"}


@pytest.mark.asyncio
async def test_concurrent_approve_and_reject_only_one_result(client, auth_headers):
    ac, _ = client
    apr = FakeCollection([_approval()], yield_points=True)
    dgr = FakeCollection([{"contract_number": "CN1"}], yield_points=True)

    with patch("app.main.aprcollection", apr), patch("app.main.dccollection", dgr):
        responses = await asyncio.gather(
            ac.post("/approval/APR1/vote", json={"vote": "approved"},
                    headers={"x-test-user": "bambang"}),
            ac.post("/approval/APR1/vote", json={"vote": "rejected", "reason": "tidak setuju"},
                    headers={"x-test-user": "retno"}),
        )

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200, 409]
    assert apr.docs[0]["status"] in ("approved", "rejected")
    # Hanya pemenang klaim yang menerapkan hasil ke kontrak.
    assert len(dgr.update_calls) == 1


@pytest.mark.asyncio
async def test_concurrent_rule_approval_inserts_rule_once(client, auth_headers):
    ac, _ = client
    rule = {
        "code": "min_length",
        "label": "Panjang Minimum",
        "description": "",
        "layer": "column",
        "dimension": "validity",
        "sentence_template": "Minimal {n}",
        "params": [],
        "is_builtin": False,
        "is_active": True,
    }
    apr = FakeCollection([_approval(
        approval_id="APR_RULE",
        type="rule_catalog_create",
        target_id="min_length",
        contract_number=None,
        approvers=["bambang", "retno"],
        approvers_by_role={"steward": ["bambang", "retno"]},
        proposed_changes=rule,
    )], yield_points=True)
    catalog = FakeCollection([], yield_points=True)

    with patch("app.main.aprcollection", apr), patch("app.main.catalogcollection", catalog):
        responses = await asyncio.gather(
            ac.post("/approval/APR_RULE/vote", json={"vote": "approved"},
                    headers={"x-test-user": "bambang"}),
            ac.post("/approval/APR_RULE/vote", json={"vote": "approved"},
                    headers={"x-test-user": "retno"}),
        )

    assert sorted(r.status_code for r in responses) == [200, 409]
    assert len(catalog.inserted) == 1
    assert catalog.inserted[0]["code"] == "min_length"
    assert apr.docs[0]["status"] == "approved"


class _FailOnceCollection(FakeCollection):
    """Gagal sekali saat update, lalu berperilaku normal."""

    def __init__(self, docs=None):
        super().__init__(docs)
        self.failed = False

    async def update_one(self, flt, update, *args, **kwargs):
        if not self.failed:
            self.failed = True
            raise RuntimeError("db down")
        return await super().update_one(flt, update, *args, **kwargs)


# ─── Pipeline pengganti vote: nilai berawalan $ harus literal ───────────────

@pytest.mark.asyncio
async def test_replacement_pipeline_preserves_dollar_reason(client, auth_headers):
    ac, _ = client
    apr = FakeCollection([
        _approval(votes=[{"username": "bambang", "vote": "mungkin"}]),
    ])
    dgr = FakeCollection([{"contract_number": "CN1"}])

    with patch("app.main.aprcollection", apr), patch("app.main.dccollection", dgr):
        resp = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved", "reason": "$votes"},
            headers={"x-test-user": "bambang"},
        )

    assert resp.status_code == 200
    vote = apr.docs[0]["votes"][0]
    assert vote["username"] == "bambang"
    assert vote["reason"] == "$votes"


# ─── Rollback menghapus vote pemicu supaya user bisa vote ulang ─────────────

@pytest.mark.asyncio
async def test_apply_failure_removes_trigger_vote_allowing_retry(client, auth_headers):
    ac, _ = client
    apr = FakeCollection([
        _approval(votes=[{"username": "retno", "vote": "approved", "voted_at": "t1"}]),
    ])
    dgr = _FailOnceCollection([{"contract_number": "CN1"}])

    with patch("app.main.aprcollection", apr), patch("app.main.dccollection", dgr):
        with pytest.raises(RuntimeError):
            await ac.post(
                "/approval/APR1/vote",
                json={"vote": "approved"},
                headers={"x-test-user": "bambang"},
            )
        assert apr.docs[0]["status"] == "pending"
        assert [v["username"] for v in apr.docs[0]["votes"]] == ["retno"]

        retry = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "bambang"},
        )

    assert retry.status_code == 200
    assert apr.docs[0]["status"] == "approved"
    assert [v["username"] for v in apr.docs[0]["votes"]] == ["retno", "bambang"]
    assert len(dgr.update_calls) == 1
    assert dgr.docs[0]["metadata"] == {"name": "Updated"}


@pytest.mark.asyncio
async def test_unknown_type_failure_removes_trigger_vote_allowing_retry(client, auth_headers):
    ac, _ = client
    apr = FakeCollection([
        _approval(
            type="tipe_tidak_dikenal",
            approvers=["bambang"],
            approvers_by_role={"steward": ["bambang"]},
        ),
    ])

    with patch("app.main.aprcollection", apr):
        first = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "bambang"},
        )
        assert first.status_code == 500
        assert apr.docs[0]["status"] == "pending"
        assert apr.docs[0]["votes"] == []

        second = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "bambang"},
        )

    assert second.status_code == 500
    assert "sudah memberikan vote" not in second.text
    assert apr.docs[0]["votes"] == []


# ─── Kueri steward tidak boleh mengambil SA key ─────────────────────────────

@pytest.mark.asyncio
async def test_submit_rule_ignores_sa_key_in_steward_query(client, auth_headers):
    ac, _ = client
    usr = FakeCollection([
        {"client_id": "SA1", "type": "sa", "group_access": "admin", "is_active": True},
        {"username": "retno", "type": "user", "group_access": "admin", "is_active": True},
    ])
    apr = FakeCollection([])
    catalog = FakeCollection([])
    rule = {
        "code": "min_length",
        "label": "Panjang Minimum",
        "description": "",
        "layer": "column",
        "dimension": "validity",
        "sentence_template": "Minimal {n}",
        "params": [],
    }

    with (
        patch("app.main.usrcollection", usr),
        patch("app.main.aprcollection", apr),
        patch("app.main.catalogcollection", catalog),
    ):
        resp = await ac.post(
            "/catalog/rules",
            json=rule,
            headers={"x-test-user": "indah"},
        )

    assert resp.status_code == 201
    assert resp.json()["approvers"] == ["retno"]
    assert apr.inserted[0]["approvers_by_role"] == {"steward": ["retno"]}
