"""
#144 — SA Key dengan scope least-privilege, pencabutan, dan verifikasi key.

Token dibuat sungguhan (bukan dependency override) supaya seluruh jalur
autentikasi ikut teruji.
"""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app.core.generator import (
    cn_generator,
    create_jwt_token_sakey,
    create_private_key,
    sa_exp,
)
from app.core.hasher import Hasher


class _Cursor:
    def __init__(self, docs):
        self.docs = docs

    async def to_list(self, _):
        return self.docs

    def __aiter__(self):
        async def gen():
            for doc in self.docs:
                yield doc

        return gen()


def _sa_doc(client_id, **extra):
    return {
        "client_id": client_id,
        "type": "sa",
        "is_active": True,
        "group_access": "admin",
        "data_domain": "admin",
        "generated_by": "pembuat",
        **extra,
    }


def _claims(client_id, **extra):
    return {
        "client_id": client_id,
        "cln": client_id,
        "usr": "pembuat",
        "lvl": "admin",
        "sts": True,
        "tim": "admin",
        **extra,
    }


def _cookie(token):
    return {"Cookie": f"access_token=Bearer {token}"}


def _active_user(username="pembuat", level="admin", domain="admin"):
    return {
        "username": username,
        "type": "user",
        "is_active": True,
        "group_access": level,
        "data_domain": domain,
    }


def _find_one_db(*docs):
    async def _find_one(query, *args, **kwargs):
        for doc in docs:
            if query.get("type") is not None and doc.get("type") != query["type"]:
                continue
            if all(
                doc.get(key) == value
                for key, value in query.items()
                if key != "type"
            ):
                return doc
        return None

    return _find_one


def _sa_session(mocks, **doc_extra):
    """Pasang dokumen SA di mock DB dan kembalikan header sesi SA-nya."""
    client_id = cn_generator()
    mocks["usr"].find_one.side_effect = _find_one_db(
        _sa_doc(client_id, **doc_extra), _active_user()
    )
    return client_id, _cookie(create_jwt_token_sakey(_claims(client_id), 5))


def _user_session(
    mocks=None, level="admin", username="pembuat", sa_docs=()
):
    from app.core.generator import create_jwt_token

    if mocks is not None:
        mocks["usr"].find_one.side_effect = _find_one_db(
            *sa_docs, _active_user(username, level)
        )
    return _cookie(
        create_jwt_token(
            {"usr": username, "lvl": level, "sts": True, "tim": "admin"}, 5
        )
    )


def _stub_contracts(mocks):
    from unittest.mock import MagicMock

    mocks["dgr"].find = MagicMock(return_value=_Cursor([{"contract_number": "A"}]))


# ── Autentikasi private key ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_login_rejects_key_that_only_shares_prefix_legacy(client):
    ac, mocks = client
    cid = cn_generator()
    real = create_private_key(_claims(cid), sa_exp)
    mocks["usr"].find_one.side_effect = _find_one_db(
        _sa_doc(cid, private_key=Hasher.get_password_hash(real)), _active_user()
    )

    res = await ac.post(
        "/login/midware",
        json={"client_id": cid, "private_key": real[:72] + "bukan-key"},
    )

    assert res.status_code == 401


@pytest.mark.asyncio
async def test_login_still_accepts_genuine_legacy_key(client):
    ac, mocks = client
    cid = cn_generator()
    real = create_private_key(_claims(cid), sa_exp)
    mocks["usr"].find_one.side_effect = _find_one_db(
        _sa_doc(cid, private_key=Hasher.get_password_hash(real)), _active_user()
    )

    res = await ac.post(
        "/login/midware", json={"client_id": cid, "private_key": real}
    )

    assert res.status_code == 200, res.text


@pytest.mark.asyncio
async def test_private_key_is_not_a_session_token(client):
    ac, mocks = client
    key = create_private_key(_claims(cn_generator()), sa_exp)

    res = await ac.get("/user/me", headers=_cookie(key))

    assert res.status_code == 401


# ── Create ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_scoped_key_then_login(client):
    ac, mocks = client

    res = await ac.post("/sakey/create?scope=contracts:read", headers=_user_session(mocks))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["scopes"] == ["contracts:read"]

    stored = mocks["usr"].insert_one.await_args.args[0]
    assert stored["scopes"] == ["contracts:read"]
    assert body["private_key"] not in stored.values()

    mocks["usr"].find_one.side_effect = _find_one_db(stored, _active_user())
    login = await ac.post(
        "/login/midware",
        json={"client_id": body["client_id"], "private_key": body["private_key"]},
    )
    assert login.status_code == 200, login.text

    wrong = await ac.post(
        "/login/midware",
        json={
            "client_id": body["client_id"],
            "private_key": body["private_key"][:-1] + "x",
        },
    )
    assert wrong.status_code == 401


@pytest.mark.asyncio
async def test_create_without_scope_stays_unscoped(client):
    ac, mocks = client

    res = await ac.post("/sakey/create", headers=_user_session(mocks))

    assert res.status_code == 200, res.text
    assert "scopes" not in mocks["usr"].insert_one.await_args.args[0]


@pytest.mark.asyncio
async def test_create_rejects_unknown_scope(client):
    ac, mocks = client

    res = await ac.post("/sakey/create?scope=contracts:write", headers=_user_session(mocks))

    assert res.status_code == 422
    mocks["usr"].insert_one.assert_not_awaited()


# ── Scope enforcement ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_scoped_key_can_list_contracts(client):
    ac, mocks = client
    _stub_contracts(mocks)
    _, headers = _sa_session(mocks, scopes=["contracts:read"])

    res = await ac.get("/datacontract/lists", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json() == [{"contract_number": "A"}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,path",
    [
        ("post", "/datacontract/add"),
        ("put", "/datacontract/update?contract_number=A"),
        ("get", "/datacontract/gencn"),
        ("get", "/datacontract/filter?contract_number=A"),
        ("get", "/user/lists"),
        ("get", "/user/basic"),
        ("delete", "/user/seseorang"),
        ("post", "/catalog/rules"),
        ("post", "/approval/abc/vote"),
    ],
)
async def test_scoped_key_is_denied_outside_scope(client, method, path):
    ac, mocks = client
    _, headers = _sa_session(mocks, scopes=["contracts:read"])

    res = await ac.request(method.upper(), path, headers=headers, json={})

    assert res.status_code == 403, res.text
    mocks["dgr"].insert_one.assert_not_awaited()
    mocks["dgr"].update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_read_scope_contains_only_get_routes(client):
    from app.core.verificator import SA_SCOPES

    assert all(method == "GET" for method, _ in SA_SCOPES["contracts:read"])


# ── Verify & revoke ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_verify_reports_scopes(client):
    ac, mocks = client
    cid, headers = _sa_session(mocks, scopes=["contracts:read"])

    res = await ac.get("/sakey/verify", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json()["client_id"] == cid
    assert res.json()["scopes"] == ["contracts:read"]


@pytest.mark.asyncio
async def test_verify_expire_at_has_utc_z(client):
    ac, mocks = client
    cid = cn_generator()
    mocks["usr"].find_one.return_value = _sa_doc(
        cid, expire_at=datetime(2099, 1, 2, 3, 4, 5)
    )
    headers = _cookie(create_jwt_token_sakey(_claims(cid), 5))

    res = await ac.get("/sakey/verify", headers=headers)

    assert res.status_code == 200, res.text
    assert res.json()["expire_at"] == "2099-01-02T03:04:05Z"


@pytest.mark.asyncio
async def test_list_timestamps_have_utc_z(client):
    ac, mocks = client
    mocks["usr"].find = MagicMock(
        return_value=_Cursor(
            [
                _sa_doc(
                    "cid123",
                    generated_at=datetime(2026, 1, 2, 3, 4, 5),
                    expire_at=datetime(2099, 2, 2, 3, 4, 5),
                )
            ]
        )
    )

    res = await ac.get("/sakey/lists", headers=_user_session(mocks))

    assert res.status_code == 200, res.text
    key = res.json()["sakeys"][0]
    assert key["generated_at"] == "2026-01-02T03:04:05Z"
    assert key["expire_at"] == "2099-02-02T03:04:05Z"


@pytest.mark.asyncio
async def test_revoked_key_session_is_rejected(client):
    ac, mocks = client
    _, headers = _sa_session(mocks, scopes=["contracts:read"], is_active=False)

    res = await ac.get("/sakey/verify", headers=headers)

    assert res.status_code == 401


@pytest.mark.asyncio
async def test_owner_can_revoke(client):
    ac, mocks = client
    headers = _user_session(
        mocks, "developer", sa_docs=[_sa_doc("cid123")]
    )

    res = await ac.delete("/sakey/cid123", headers=headers)

    assert res.status_code == 200, res.text
    assert mocks["usr"].update_one.await_args.args[1]["$set"]["is_active"] is False
    revoked_at = mocks["usr"].update_one.await_args.args[1]["$set"]["revoked_at"]
    assert revoked_at.endswith("Z")
    datetime.fromisoformat(revoked_at.replace("Z", "+00:00"))


@pytest.mark.asyncio
async def test_other_user_cannot_revoke(client):
    ac, mocks = client
    headers = _user_session(
        mocks, "developer", "orang_lain", sa_docs=[_sa_doc("cid123")]
    )

    res = await ac.delete("/sakey/cid123", headers=headers)

    assert res.status_code == 404
    mocks["usr"].update_one.assert_not_awaited()


@pytest.mark.asyncio
async def test_root_can_revoke_other_users_key(client):
    ac, mocks = client
    headers = _user_session(
        mocks, "root", "root_user", sa_docs=[_sa_doc("cid123")]
    )

    res = await ac.delete("/sakey/cid123", headers=headers)

    assert res.status_code == 200, res.text
    assert mocks["usr"].update_one.await_args.args[1]["$set"]["is_active"] is False

# ── Masa berlaku ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_expired_key_cannot_log_in(client):
    ac, mocks = client
    cid = cn_generator()
    real = create_private_key(_claims(cid), sa_exp)
    mocks["usr"].find_one.side_effect = _find_one_db(
        _sa_doc(
            cid,
            private_key=Hasher.get_password_hash(real),
            expire_at=datetime.utcnow() - timedelta(days=1),
        ),
        _active_user(),
    )

    res = await ac.post(
        "/login/midware", json={"client_id": cid, "private_key": real}
    )

    assert res.status_code == 401


@pytest.mark.asyncio
async def test_expired_key_session_is_rejected(client):
    ac, mocks = client
    _, headers = _sa_session(mocks, expire_at=datetime.utcnow() - timedelta(days=1))

    res = await ac.get("/sakey/verify", headers=headers)

    assert res.status_code == 401
