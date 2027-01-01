"""
M1 — Validasi payload login dan sesi yang selalu membaca status/peran dari DB.

Token dibuat sungguhan (bukan dependency override) mengikuti gaya
test_sakey_scopes.py, supaya jalur token_verification ikut teruji.
"""

import hashlib
from unittest.mock import patch

import pytest

from app.core.generator import (
    cn_generator,
    create_jwt_token,
    create_jwt_token_sakey,
    create_private_key,
    sa_exp,
)
from app.core.hasher import Hasher
from app.info.app_info import usr_401_inact

PASSWORD = "Rahasia!123"
_PASSWORD_HASH = Hasher.get_password_hash(PASSWORD)
LOGIN_FAILED = "Username atau password salah."
SAKEY_LOGIN_FAILED = "Client ID atau private key salah."

VALID_RULE = {
    "code": "min_length",
    "label": "Panjang Minimum",
    "description": "Validasi panjang minimum field",
    "layer": "column",
    "dimension": "validity",
    "sentence_template": "Pastikan {column} minimal {n} karakter",
    "params": [
        {"key": "n", "label": "Karakter minimum", "type": "number", "required": True},
    ],
}


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    from app.main import limiter

    limiter.reset()
    yield


def _db_find_one(*docs):
    """find_one yang mencocokkan query ke dokumen yang relevan saja.

    Query user dan query SA key harus dibedakan, termasuk filter is_active.
    """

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


def _user(
    username="pembuat",
    level="admin",
    domain="admin",
    active=True,
    **extra,
):
    return {
        "username": username,
        "name": username,
        "type": "user",
        "password": _PASSWORD_HASH,
        "group_access": level,
        "data_domain": domain,
        "is_active": active,
        **extra,
    }


def _sa_doc(client_id, **extra):
    return {
        "client_id": client_id,
        "type": "sa",
        "is_active": True,
        "generated_by": "pembuat",
        "group_access": "admin",
        "data_domain": "admin",
        **extra,
    }


def _cookie(token):
    return {"Cookie": f"access_token=Bearer {token}"}


def _user_cookie(username="pembuat", level="admin"):
    token = create_jwt_token(
        {"usr": username, "lvl": level, "sts": True, "tim": "admin"}, 5
    )
    return _cookie(token)


def _sa_cookie(client_id, level="admin"):
    claims = {
        "client_id": client_id,
        "cln": client_id,
        "usr": "pembuat",
        "lvl": level,
        "sts": True,
        "tim": "admin",
    }
    return _cookie(create_jwt_token_sakey(claims, 5))


def _sakey_private_key(client_id):
    return create_private_key(
        {
            "client_id": client_id,
            "cln": client_id,
            "usr": "pembuat",
            "lvl": "admin",
            "sts": True,
            "tim": "admin",
        },
        sa_exp,
    )


# ── Validasi payload ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "endpoint,payload",
    [
        ("/login", {"username": 123, "password": "x"}),
        ("/login", {"username": "a", "password": 123}),
        ("/login", {"username": "a"}),
        ("/login", {}),
        ("/login", {"username": "", "password": "x"}),
        ("/login", {"username": "a", "password": ""}),
        ("/login", {"username": "a" * 129, "password": "x"}),
        ("/login", {"username": "a", "password": "x" * 1025}),
        ("/login/midware", {"client_id": 123, "private_key": "x"}),
        ("/login/midware", {"client_id": "a", "private_key": 123}),
        ("/login/midware", {"client_id": "a"}),
        ("/login/midware", {}),
        ("/login/midware", {"client_id": "", "private_key": "x"}),
        ("/login/midware", {"client_id": "a", "private_key": ""}),
        ("/login/midware", {"client_id": "a" * 129, "private_key": "x"}),
        ("/login/midware", {"client_id": "a", "private_key": "x" * 4097}),
    ],
)
async def test_login_rejects_invalid_payload(client, endpoint, payload):
    ac, _ = client

    res = await ac.post(endpoint, json=payload)

    assert res.status_code == 422, res.text


@pytest.mark.asyncio
async def test_login_rejects_nul_password_with_401(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _db_find_one(_user("ada"))

    res = await ac.post(
        "/login", json={"username": "ada", "password": "salah\x00password"}
    )

    assert res.status_code == 401, res.text
    assert res.json() == {"detail": LOGIN_FAILED}


@pytest.mark.asyncio
async def test_sakey_login_rejects_nul_private_key_with_401(client):
    ac, mocks = client
    cid = cn_generator()
    real = _sakey_private_key(cid)
    sa_doc = _sa_doc(cid, private_key=Hasher.get_password_hash(real))
    mocks["usr"].find_one.side_effect = _db_find_one(sa_doc, _user())
    # NUL di dalam key lama tidak boleh memicu 500 saat verifikasi passlib.
    nul_key = real[:20] + "\x00" + real[20:]

    res = await ac.post(
        "/login/midware", json={"client_id": cid, "private_key": nul_key}
    )

    assert res.status_code == 401, res.text
    assert res.json() == {"detail": SAKEY_LOGIN_FAILED}


# ── Pesan seragam & urutan verifikasi ────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", ["missing", "wrong_password", "inactive", "not_a_user"]
)
async def test_login_failures_share_same_status_and_body(client, case):
    ac, mocks = client
    if case == "missing":
        docs = ()
        payload = {"username": "tidak_ada", "password": PASSWORD}
    elif case == "wrong_password":
        docs = (_user("ada"),)
        payload = {"username": "ada", "password": "salah"}
    elif case == "inactive":
        docs = (_user("ada", active=False),)
        payload = {"username": "ada", "password": PASSWORD}
    else:
        docs = (
            {
                "username": "ada",
                "type": "sa",
                "is_active": True,
                "password": _PASSWORD_HASH,
            },
        )
        payload = {"username": "ada", "password": PASSWORD}
    mocks["usr"].find_one.side_effect = _db_find_one(*docs)

    res = await ac.post("/login", json=payload)

    assert res.status_code == 401, res.text
    assert res.json() == {"detail": LOGIN_FAILED}


@pytest.mark.asyncio
async def test_missing_user_still_runs_password_verification(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _db_find_one()

    with patch.object(
        Hasher, "verify_password", wraps=Hasher.verify_password
    ) as spy:
        res = await ac.post(
            "/login", json={"username": "tidak_ada", "password": PASSWORD}
        )

    assert res.status_code == 401
    spy.assert_called_once()
    assert spy.call_args.args[0] == PASSWORD
    assert spy.call_args.args[1] != _PASSWORD_HASH


@pytest.mark.asyncio
async def test_inactive_user_password_checked_before_status(client):
    ac, mocks = client
    user = _user("ada", active=False)
    mocks["usr"].find_one.side_effect = _db_find_one(user)

    with patch.object(
        Hasher, "verify_password", wraps=Hasher.verify_password
    ) as spy:
        res = await ac.post(
            "/login", json={"username": "ada", "password": PASSWORD}
        )

    assert res.status_code == 401
    spy.assert_called_once()
    assert spy.call_args.args[1] == user["password"]


@pytest.mark.asyncio
async def test_login_success_sets_cookie(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _db_find_one(_user("ada"))

    res = await ac.post("/login", json={"username": "ada", "password": PASSWORD})

    assert res.status_code == 200, res.text
    assert "access_token=" in res.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_sakey_login_failures_share_same_status_and_body(client):
    ac, mocks = client
    cid = cn_generator()
    real = _sakey_private_key(cid)
    digest = hashlib.sha256(real.encode()).hexdigest()
    scenarios = [
        ((), cid, real),  # key tidak ada
        ((_sa_doc(cid, private_key_sha256=digest, is_active=False),), cid, real),
        ((_sa_doc(cid, private_key_sha256=digest),), cid, real + "x"),
        (
            (_sa_doc(cid, private_key_sha256=digest), _user(active=False)),
            cid,
            real,
        ),
        ((_sa_doc(cid, private_key_sha256=digest),), cid, real),
    ]
    for docs, client_id, key in scenarios:
        mocks["usr"].find_one.side_effect = _db_find_one(*docs)
        res = await ac.post(
            "/login/midware",
            json={"client_id": client_id, "private_key": key},
        )
        expected = 401
        assert res.status_code == expected
        assert res.json() == {"detail": SAKEY_LOGIN_FAILED}


# ── Sesi user membaca DB ──────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["deleted", "inactive"])
@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "/user/me", None),
        ("get", "/datacontract/lists", None),
        ("post", "/catalog/rules", VALID_RULE),
    ],
)
async def test_old_session_rejected_when_user_gone_or_inactive(
    client, state, method, path, body
):
    ac, mocks = client
    docs = () if state == "deleted" else (_user("pembuat", active=False),)
    mocks["usr"].find_one.side_effect = _db_find_one(*docs)

    res = await ac.request(
        method.upper(),
        path,
        headers=_user_cookie("pembuat", "admin"),
        json=body,
    )

    assert res.status_code == 401, res.text
    assert res.json()["detail"] == usr_401_inact


@pytest.mark.asyncio
async def test_role_downgrade_in_db_applies_to_old_token(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _db_find_one(
        _user("pembuat", level="developer", domain="penjualan")
    )

    res = await ac.get("/user/lists", headers=_user_cookie("pembuat", "admin"))

    assert res.status_code == 403, res.text


@pytest.mark.asyncio
async def test_session_user_fields_follow_db(client):
    ac, mocks = client
    mocks["usr"].find_one.side_effect = _db_find_one(
        _user("pembuat", level="developer", domain="penjualan")
    )

    res = await ac.get("/user/me", headers=_user_cookie("pembuat", "admin"))

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["group_access"] == "developer"
    assert body["data_domain"] == "penjualan"
    assert body["is_active"] is True


# ── Sesi & login SA Key mengikuti pembuat ────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("creator_state", ["missing", "inactive"])
async def test_sakey_login_rejects_missing_or_inactive_creator(client, creator_state):
    ac, mocks = client
    cid = cn_generator()
    real = _sakey_private_key(cid)
    digest = hashlib.sha256(real.encode()).hexdigest()
    sa_doc = _sa_doc(cid, private_key_sha256=digest)
    docs = [sa_doc]
    if creator_state == "inactive":
        docs.append(_user("pembuat", active=False))
    mocks["usr"].find_one.side_effect = _db_find_one(*docs)

    res = await ac.post(
        "/login/midware", json={"client_id": cid, "private_key": real}
    )

    assert res.status_code == 401, res.text
    assert res.json() == {"detail": SAKEY_LOGIN_FAILED}


@pytest.mark.asyncio
@pytest.mark.parametrize("creator_state", ["missing", "inactive"])
async def test_sakey_session_rejected_when_creator_gone_or_inactive(
    client, creator_state
):
    ac, mocks = client
    cid = cn_generator()
    docs = [_sa_doc(cid)]
    if creator_state == "inactive":
        docs.append(_user("pembuat", active=False))
    mocks["usr"].find_one.side_effect = _db_find_one(*docs)

    res = await ac.get("/sakey/verify", headers=_sa_cookie(cid))

    assert res.status_code == 401, res.text


@pytest.mark.asyncio
async def test_sakey_rights_follow_creator_role(client):
    ac, mocks = client
    cid = cn_generator()
    mocks["usr"].find_one.side_effect = _db_find_one(
        _sa_doc(cid), _user("pembuat", level="developer", domain="penjualan")
    )

    res = await ac.get("/user/lists", headers=_sa_cookie(cid, level="admin"))

    assert res.status_code == 403, res.text


@pytest.mark.asyncio
async def test_sakey_still_works_when_creator_active(client):
    ac, mocks = client
    cid = cn_generator()
    mocks["usr"].find_one.side_effect = _db_find_one(
        _sa_doc(cid), _user("pembuat", level="admin", domain="admin")
    )

    res = await ac.get("/sakey/verify", headers=_sa_cookie(cid))

    assert res.status_code == 200, res.text
    assert res.json()["client_id"] == cid


@pytest.mark.asyncio
async def test_sakey_login_works_when_creator_active(client):
    ac, mocks = client
    cid = cn_generator()
    real = _sakey_private_key(cid)
    digest = hashlib.sha256(real.encode()).hexdigest()
    mocks["usr"].find_one.side_effect = _db_find_one(
        _sa_doc(cid, private_key_sha256=digest), _user("pembuat")
    )

    res = await ac.post(
        "/login/midware", json={"client_id": cid, "private_key": real}
    )

    assert res.status_code == 200, res.text
    assert "access_token=" in res.headers.get("set-cookie", "")
