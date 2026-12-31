"""M3 — Verifikasi token user untuk aplikasi luar (#146).

Token dibuat sungguhan (JWT ditandatangani dengan secret uji) supaya seluruh
jalur verifikasi teruji. Database tiruan hanya melayani query `find_one` yang
dipakai SA key, pembuat key, dan `find_active_user`.
"""

import logging
from datetime import datetime, timedelta

import jwt
import pytest

from app.core.generator import (
    create_jwt_token,
    create_jwt_token_sakey,
    create_private_key,
    sa_alg,
    sa_secret,
    tkn_alg,
    tkn_secret,
)
from app.core.verificator import SA_SCOPES


def _user_doc(
    username="deva",
    *,
    name=None,
    role="developer",
    domain="tim-a",
    is_active=True,
    email=None,
):
    doc = {
        "username": username,
        "name": name if name is not None else username.title(),
        "type": "user",
        "is_active": is_active,
        "group_access": role,
        "data_domain": domain,
        "password": "$2b$12$hash-rahasia-tidak-boleh-bocor",
    }
    if email is not None:
        doc["email"] = email
    return doc


def _sa_doc(client_id, creator, scopes, *, is_active=True):
    doc = {
        "client_id": client_id,
        "type": "sa",
        "is_active": is_active,
        "generated_by": creator["username"],
        "data_domain": creator.get("data_domain"),
    }
    if scopes is not None:
        doc["scopes"] = list(scopes)
    return doc


def _find_one_db(*docs):
    async def _find_one(query, *args, **kwargs):
        for doc in docs:
            if not isinstance(doc, dict):
                continue
            ok = True
            for key, value in (query or {}).items():
                if doc.get(key) != value:
                    ok = False
                    break
            if ok:
                return doc
        return None

    return _find_one


def _user_token(user, *, expires_delta=5, typ="user", extra=None):
    claims = {
        "usr": user["username"],
        "lvl": user["group_access"],
        "sts": user.get("is_active", True),
        "tim": user.get("data_domain"),
    }
    if extra:
        claims.update(extra)
    return create_jwt_token(claims, expires_delta)


def _cookie(token):
    return {"Cookie": f"access_token=Bearer {token}"}


def _wire(mocks, users, sa_docs=()):
    mocks["usr"].find_one.side_effect = _find_one_db(*sa_docs, *users)


def _sa_headers(mocks, users, scopes=("users:verify",), creator=None, client_id="sa-1"):
    if creator is None:
        creator = next(u for u in users if u.get("type") == "user")
    if creator not in users:
        users.append(creator)
    sa = _sa_doc(client_id, creator, scopes)
    _wire(mocks, users, [sa])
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
    return _cookie(token)


async def _verify(ac, headers, token):
    return await ac.post("/token/verify", headers=headers, json={"token": token})


# ─── M3-P1 .. M3-P2 ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role,domain",
    [("developer", "tim-a"), ("business_user", "tim-b")],
)
async def test_M3_P1_active_developer_and_business_user(client, role, domain):
    ac, mocks = client
    user = _user_doc("deva", role=role, domain=domain, name="Deva")
    users = [user]
    headers = _sa_headers(mocks, users)

    res = await _verify(ac, headers, _user_token(user))

    assert res.status_code == 200, res.text
    assert res.headers.get("cache-control") == "no-store"
    body = res.json()
    assert body == {
        "active": True,
        "username": "deva",
        "name": "Deva",
        "role": role,
        "domain": domain,
    }


@pytest.mark.asyncio
async def test_M3_P1_email_only_when_stored_as_non_empty_string(client):
    ac, mocks = client
    with_email = _user_doc("deva", email="deva@example.com")
    users = [with_email]
    headers = _sa_headers(mocks, users)

    res = await _verify(ac, headers, _user_token(with_email))
    assert res.status_code == 200, res.text
    assert res.json()["email"] == "deva@example.com"

    for bad_email in (None, "", "   ", 123, {"a": 1}):
        user = _user_doc("deva", email=bad_email)
        mocks_user = list(users)
        mocks_user[0] = user
        _wire(mocks, mocks_user, [_sa_doc("sa-1", user, ["users:verify"])])
        res2 = await _verify(ac, headers, _user_token(user))
        assert res2.status_code == 200, res2.text
        assert "email" not in res2.json()


@pytest.mark.asyncio
async def test_M3_P1_bearer_prefix_accepted(client):
    ac, mocks = client
    user = _user_doc("deva")
    users = [user]
    headers = _sa_headers(mocks, users)

    res = await _verify(ac, headers, f"Bearer {_user_token(user)}")

    assert res.status_code == 200, res.text
    assert res.json()["active"] is True


@pytest.mark.asyncio
async def test_M3_P2_role_change_returns_latest_role(client):
    ac, mocks = client
    user = _user_doc("deva", role="developer", domain="tim-a")
    users = [user]
    headers = _sa_headers(mocks, users)
    old_token = _user_token(user)

    user["group_access"] = "admin"
    user["data_domain"] = "admin"

    res = await _verify(ac, headers, old_token)

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["active"] is True
    assert body["role"] == "admin"
    assert body["domain"] == "admin"


# ─── M3-N1 ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_M3_N1_inactive_or_deleted_user_only_active_false(client):
    ac, mocks = client
    user = _user_doc("deva")
    creator = _sa_doc_creator()
    users = [creator, user]
    headers = _sa_headers(mocks, users, creator=creator)
    token = _user_token(user)

    user["is_active"] = False
    res = await _verify(ac, headers, token)
    assert res.status_code == 200, res.text
    assert res.json() == {"active": False}
    assert res.headers.get("cache-control") == "no-store"

    _wire(
        mocks,
        [creator],
        [_sa_doc("sa-1", creator, ["users:verify"])],
    )
    res2 = await _verify(ac, headers, token)
    assert res2.status_code == 200, res2.text
    assert res2.json() == {"active": False}


def _sa_doc_creator():
    return {
        "username": "pembuat",
        "group_access": "admin",
        "data_domain": "admin",
        "type": "user",
        "is_active": True,
    }


# ─── M3-N2 ─────────────────────────────────────────────────────────────────────


def _token_with_claims(claims, secret=tkn_secret, algorithm=None):
    return jwt.encode(claims, secret, algorithm=algorithm or tkn_alg)


@pytest.mark.asyncio
async def test_M3_N2_invalid_tokens_never_active_true(client):
    ac, mocks = client
    user = _user_doc("deva")
    creator = _sa_doc_creator()
    mocks["usr"].find_one.side_effect = _find_one_db(
        _sa_doc("sa-1", creator, ["users:verify"]), creator, user
    )
    sa_headers = _cookie(
        create_jwt_token_sakey(
            {
                "client_id": "sa-1",
                "cln": "sa-1",
                "usr": creator["username"],
                "lvl": creator["group_access"],
                "sts": True,
                "tim": creator["data_domain"],
            },
            5,
        )
    )
    valid_claims = {
        "usr": user["username"],
        "lvl": user["group_access"],
        "sts": True,
        "tim": user["data_domain"],
        "typ": "user",
        "exp": datetime.utcnow() + timedelta(minutes=5),
    }

    cases = {
        "acak": "bukan-jwt-sama-sekali",
        "kedaluwarsa": _token_with_claims(
            {**valid_claims, "exp": datetime.utcnow() - timedelta(minutes=5)}
        ),
        "tanpa_exp": _token_with_claims(
            {k: v for k, v in valid_claims.items() if k != "exp"}
        ),
        "alg_none": jwt.encode(valid_claims, "", algorithm="none"),
        "tanda_tangan_salah": _token_with_claims(valid_claims, secret="salah"),
        "typ_salah": _token_with_claims({**valid_claims, "typ": "sa"}),
        "token_sa": create_jwt_token_sakey(
            {
                "client_id": "sa-1",
                "cln": "sa-1",
                "usr": creator["username"],
                "lvl": creator["group_access"],
                "sts": True,
                "tim": creator["data_domain"],
            },
            5,
        ),
        "private_key_sa": create_private_key(
            {"cln": "sa-1", "usr": creator["username"]}, 5
        ),
        "usr_objek": _token_with_claims({**valid_claims, "usr": {"x": 1}}),
    }

    for name, token in cases.items():
        res = await _verify(ac, sa_headers, token)
        assert res.status_code == 200, (name, res.text)
        assert res.json() == {"active": False}, (name, res.json())
        assert res.headers.get("cache-control") == "no-store"


@pytest.mark.asyncio
async def test_M3_N2_empty_and_non_string_token_422_without_value(client):
    ac, mocks = client
    user = _user_doc("deva")
    users = [user]
    headers = _sa_headers(mocks, users)

    res = await _verify(ac, headers, "")
    assert res.status_code == 422, res.text

    res2 = await ac.post("/token/verify", headers=headers, json={})
    assert res2.status_code == 422, res2.text

    res3 = await ac.post("/token/verify", headers=headers, json={"token": 12345})
    assert res3.status_code == 422, res3.text
    assert "12345" not in res3.text

    too_long = "x" * 8193
    res4 = await _verify(ac, headers, too_long)
    assert res4.status_code == 422, res4.text
    assert too_long not in res4.text


@pytest.mark.asyncio
async def test_M3_L2_bearer_only_is_inactive_false(client):
    ac, mocks = client
    user = _user_doc("deva")
    users = [user]
    headers = _sa_headers(mocks, users)

    res = await _verify(ac, headers, "Bearer ")

    assert res.status_code == 200, res.text
    assert res.json() == {"active": False}


# ─── M3-N3 ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["developer", "business_user", "admin", "root"])
async def test_M3_N3_user_session_denied_403(client, role):
    ac, mocks = client
    user = _user_doc("pembuat", role=role, domain="admin")
    users = [user]
    _wire(mocks, users)

    res = await ac.post(
        "/token/verify",
        headers=_cookie(_user_token(user)),
        json={"token": _user_token(_user_doc("deva"))},
    )

    assert res.status_code == 403, res.text


@pytest.mark.asyncio
async def test_M3_N3_sa_key_without_users_verify_denied_403(client):
    ac, mocks = client
    creator = _sa_doc_creator()
    user = _user_doc("deva")
    users = [creator, user]

    for scopes in (["contracts:read"], None, []):
        headers = _sa_headers(
            mocks, list(users), scopes=scopes, creator=creator, client_id="sa-1"
        )
        res = await _verify(ac, headers, _user_token(user))
        assert res.status_code == 403, (scopes, res.text)


@pytest.mark.asyncio
async def test_M3_N3_without_session_401(client):
    ac, mocks = client
    res = await ac.post("/token/verify", json={"token": "apa-saja"})
    assert res.status_code == 401, res.text


@pytest.mark.asyncio
async def test_M3_N3_scope_union_allows_both_endpoints(client):
    ac, mocks = client
    creator = _sa_doc_creator()
    user = _user_doc("deva")
    users = [creator, user]
    headers = _sa_headers(
        mocks,
        users,
        scopes=("contracts:read", "users:verify"),
        creator=creator,
        client_id="sa-1",
    )

    res = await _verify(ac, headers, _user_token(user))
    assert res.status_code == 200, res.text
    assert res.json()["active"] is True

    assert ("POST", "/token/verify") in SA_SCOPES["users:verify"]
    assert all(method == "GET" for method, _ in SA_SCOPES["contracts:read"])


# ─── M3-N4 ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_M3_N4_response_and_logs_never_leak_token_password_or_hash(
    client, caplog, capsys
):
    ac, mocks = client
    user = _user_doc("deva")
    password_hash = user["password"]
    users = [user]
    headers = _sa_headers(mocks, users)
    token = _user_token(user)

    with caplog.at_level(logging.DEBUG):
        res = await _verify(ac, headers, token)
        invalid_res = await _verify(ac, headers, "token-invalid-rahasia")

    assert res.status_code == 200, res.text
    captured = capsys.readouterr()
    logs = "\n".join(r.getMessage() for r in caplog.records)
    combined = res.text + invalid_res.text + logs + captured.out + captured.err
    for secret_value in (token, "token-invalid-rahasia", password_hash, "hash-rahasia"):
        assert secret_value not in combined
    assert set(res.json()) <= {
        "active", "username", "name", "role", "domain", "email",
    }
    assert "password" not in res.text
