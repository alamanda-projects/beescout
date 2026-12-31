# # # =======================
# # # Project : BeeScout Repository
# # # Author  : Alamanda Team
# # # File    : app/core/verificator.py
# # # Function: Password verificator
# # # =======================

from fastapi import HTTPException, Header, Depends, Request
from fastapi.security import OAuth2PasswordBearer
import jwt
from app.core.connection import database, col_dgr, col_usr
from datetime import datetime
from app.core.hasher import Hasher
from app.info.app_info import usr_403, usr_401_unauth, usr_401_inact, dc_404
from decouple import config

# Database declaration
usrcollection = database[col_usr]
dccollection = database[col_dgr]

# Error response
usrincorect = usr_401_unauth
usrnotallowed = usr_403
usrnotactive = usr_401_inact
dcnotfound = dc_404
userincorrect = HTTPException(status_code=401, detail=usrincorect)
usr_401_cnvc = config("USR_401_CNVC")

# access level config
grplvlroot = ["root"]
grplvladmin = ["root", "admin"]
grplvldev = ["root", "admin", "developer"]
grplvlall = ["root", "admin", "business_user", "developer"]
# #91 (PR-B dari #75): alias legacy `user` sudah dihapus — value resmi
# tinggal `business_user`. Data lama dimigrasi via
# scripts/rename_role_user_to_business_user.py (make migrate-role-business-user).


async def user_verification(
    username: str = Header(..., title="Username"),
    password: str = Header(..., title="Password"),
):
    loginupass = password

    dbuser = await usrcollection.find_one({"username": username})

    if dbuser is None:
        raise userincorrect

    dbuname = dbuser["username"]
    dbupass = dbuser["password"]
    dbname = dbuser["name"]
    dblvl = dbuser["group_access"]
    dbteam = dbuser["data_domain"]
    dbuact = dbuser["is_active"]
    dbutype = dbuser["type"]

    if not dbuname:
        raise userincorrect

    if dbutype != "user":
        raise userincorrect

    if not Hasher.verify_password(loginupass, dbupass):
        raise userincorrect

    return {
        "username": dbuname,
        "name": dbname,
        "type": dbutype,
        "level": dblvl,
        "data_domain": dbteam,
        "is_active": dbuact,
    }


async def access_verification(user_level: str, user_status: bool, user_group: list):
    if user_level not in user_group:
        raise HTTPException(status_code=403, detail=usrnotallowed)
    elif not user_status:
        raise HTTPException(status_code=401, detail=usrnotactive)


async def find_active_user(username: str):
    """Cari user aktif (bukan SA) di DB — satu query untuk semua jalur sesi."""
    if not username:
        return None
    return await usrcollection.find_one(
        {"username": username, "type": "user", "is_active": True}
    )


async def access_verification_filter(
    user_uname: str,
    user_level: str,
    user_status: bool,
    user_group: list,
    user_team: list,
    user_client: str = None,
    contract_number: str = None,
):
    # # User validation
    if user_client is None:
        user_info = await find_active_user(user_uname)
        user_id = user_uname
    else:
        user_info = await usrcollection.find_one({"client_id": user_client})
        user_id = user_info.get("client_id") if user_info else None

    if user_info is None:
        raise HTTPException(status_code=401, detail=usrnotactive)
    is_active = user_info.get("is_active")

    if is_active == False:
        raise HTTPException(status_code=401, detail=usrnotactive)

    # # Level validation
    if user_level not in user_group:
        raise HTTPException(status_code=403, detail=usrnotallowed)
    elif not user_status:
        raise HTTPException(status_code=401, detail=usrnotactive)

    # # Data Contract validation
    dc_info = await dccollection.find_one({"contract_number": contract_number})

    if dc_info is None:
        raise HTTPException(status_code=404, detail=dcnotfound)

    # ADR-0007: tim scope derive dari stakeholders, fallback consumer[].
    dc_scope = await derive_team_scope(dc_info)
    if user_team not in dc_scope and user_level not in grplvladmin:
        raise HTTPException(status_code=403, detail=usrnotallowed)

    return


async def derive_team_scope(contract: dict) -> set:
    """ADR-0007: tim yang punya akses (view) ke kontrak.

    Source of truth tunggal: `metadata.stakeholders[*]` dengan role
    consumer/producer dan `username` terisi → lookup user → `data_domain`.
    Mendukung simetri producer (sebelumnya hanya consumer yang ter-filter).

    Phase 3 (#94): fallback ke `metadata.consumer[].name` sudah dihapus —
    migration legacy (`migrate_consumer_to_stakeholders.py`) telah dijalankan
    & diverifikasi di production. `metadata.consumer[]` kini murni field
    documentary (`use_case`), tidak lagi dipakai untuk access-control.
    Kontrak tanpa stakeholder consumer/producer ber-username → scope kosong
    (hanya admin/root yang melihatnya).
    """
    metadata = contract.get("metadata") or {}
    stakeholders = metadata.get("stakeholders") or []
    usernames = [
        s.get("username") for s in stakeholders
        if s.get("role") in ("consumer", "producer") and s.get("username")
    ]
    if not usernames:
        return set()

    cursor = usrcollection.find(
        {"username": {"$in": usernames}, "is_active": True},
        {"_id": 0, "username": 1, "data_domain": 1},
    )
    users = await cursor.to_list(None)
    return {u["data_domain"] for u in users if u.get("data_domain")}


# # Function to verify the token & sakey
# Dependency to get the token from the Authorization header
sa_key = config("SA_SECRET_KEY")
sa_tkn = config("SA_SECRET_TOKEN")
sa_alg = config("SA_ALGORITHM")
sa_exp = int(config("SA_ACCESS_TOKEN_EXPIRE_DAYS"))
sa_secret = sa_key + sa_tkn

tkn_key = config("TKN_SECRET_KEY")
tkn_tkn = config("TKN_SECRET_TOKEN")
tkn_alg = config("TKN_ALGORITHM")
tkn_exp = int(config("TKN_ACCESS_TOKEN_EXPIRE_MINUTES"))
tkn_secret = tkn_key + tkn_tkn

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="")

# #144 — scope SA Key, deny-by-default: key ber-`scopes` hanya boleh memanggil
# route yang terdaftar di sini (route template, bukan path mentah). Endpoint baru
# otomatis tertutup sampai ditambahkan. Key tanpa `scopes` = akses penuh sesuai role.
SA_SCOPES = {
    "contracts:read": {
        ("GET", "/datacontract/lists"),
        ("GET", "/datacontract/{contract_number}/export"),
        ("GET", "/contracts"),
        ("GET", "/contracts/{contract_id:path}"),
    },
    "users:verify": {
        ("POST", "/token/verify"),
    },
}
SA_ALWAYS_ALLOWED = {("GET", "/sakey/verify"), ("GET", "/sakey/me")}


def _decode_session(token: str) -> dict:
    """Hanya sesi yang valid: token SA (`typ=sa`) atau sesi user (`typ=user`).

    Private key SA ikut ditandatangani dengan secret SA tetapi BUKAN sesi —
    tanpa cek `typ` ia bisa dipakai langsung sebagai cookie user pembuatnya.
    """
    for secret, algorithm, typ in (
        (sa_secret, sa_alg, "sa"),
        (tkn_secret, tkn_alg, "user"),
    ):
        try:
            payload = jwt.decode(token, secret, algorithms=[algorithm])
        except jwt.PyJWTError:
            continue
        if payload.get("typ") == typ:
            return payload
    raise HTTPException(
        status_code=401,
        detail=usr_401_cnvc,
        headers={"WWW-Authenticate": "Bearer"},
    )


def sakey_expired(doc: dict) -> bool:
    """`expire_at` disimpan sebagai datetime UTC naif saat key dibuat."""
    expire_at = doc.get("expire_at")
    return bool(expire_at) and expire_at < datetime.utcnow()


async def _authorize_user(payload: dict) -> None:
    """Status, peran, dan domain user dibaca ulang dari DB setiap request."""
    user = await find_active_user(payload.get("usr"))
    if not user:
        raise HTTPException(status_code=401, detail=usrnotactive)
    payload["lvl"] = user.get("group_access")
    payload["tim"] = user.get("data_domain")
    payload["sts"] = user.get("is_active")


async def _authorize_sakey(request: Request, payload: dict) -> None:
    """Dokumen key di DB adalah sumber kebenaran: status aktif dan scope."""
    doc = await usrcollection.find_one(
        {"client_id": payload.get("cln"), "type": "sa"}
    )
    if not doc or not doc.get("is_active") or sakey_expired(doc):
        raise HTTPException(status_code=401, detail=usrnotactive)

    # Hak efektif key mengikuti pembuatnya saat ini, bukan klaim token.
    creator = await find_active_user(doc.get("generated_by"))
    if not creator:
        raise HTTPException(status_code=401, detail=usrnotactive)
    payload["lvl"] = creator.get("group_access")
    payload["tim"] = creator.get("data_domain")
    payload["sts"] = creator.get("is_active")

    scopes = doc.get("scopes")
    payload["scopes"] = scopes
    if scopes is None:
        return

    allowed = set(SA_ALWAYS_ALLOWED)
    for scope in scopes:
        allowed |= SA_SCOPES.get(scope, set())
    route = request.scope.get("route")
    if (request.method, getattr(route, "path", None)) not in allowed:
        raise HTTPException(
            status_code=403, detail="Di luar scope SA Key ini."
        )


async def token_verification(request: Request):
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Token missing",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = token.replace("Bearer ", "")
    payload = _decode_session(token)
    if payload.get("typ") == "sa":
        await _authorize_sakey(request, payload)
    else:
        await _authorize_user(payload)
    return payload
