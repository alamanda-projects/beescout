# # # =======================
# # # Project : BeeScout Repository
# # # Author  : Alamanda Team
# # # File    : app/main.py
# # # Function: Main script
# # # =======================

from fastapi import FastAPI, HTTPException, Depends, Request, Body, UploadFile, File, Query
from fastapi.exceptions import RequestValidationError
from pymongo.errors import DuplicateKeyError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse, HTMLResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from typing import Dict, List, Literal, Optional, get_args
from app.model.users import (
    LoginRequest,
    SakeyLoginRequest,
    TokenVerifyRequest,
    UserCreate,
    SetupRequest,
)
from app.model.domains import DomainCreate, DomainUpdate
from app.core.connection import database, col_usr, col_dgr, col_apr, col_dom
from app.model.rule_catalog import RuleCatalogCreate, RuleCatalogUpdate, DIMENSION_TYPES
from app.model.model import SEMANTIC_CLASSIFICATIONS, PII_CLASSIFICATIONS
from app.model.approval import ApprovalRecord, VoteRequest
from app.core.display import *
# #154: converter multi-format hidup sebagai add-on — lihat docs/converters.md.
from app.addons.converters import registry as converter_registry
from app.core.hasher import Hasher
from app.core.contract_rules import (
    contract_value_errors,
    LEGACY_STAKEHOLDER_ROLES,
)
from app.core.addon_loader import (
    load_catalog_rules_addon,
    load_sample_contracts_addon,
)
from app.core.timestamps import utc_now, parse_utc, format_utc
from app.core import webhooks as _webhooks
from app.addons.converters.odcs import beescout_to_odcs_dict
from app.core.generator import (
    cn_generator,
    create_jwt_token,
    create_jwt_token_sakey,
    create_private_key,
    tkn_exp,
    tkn_alg,
    tkn_secret,
    sa_alg,
    sa_exp,
    sa_secret,
)
from datetime import datetime, timedelta, date, timezone
from app.core.verificator import (
    user_verification,
    access_verification,
    access_verification_filter,
    derive_team_scope,
    find_active_user,
    token_verification,
    SA_SCOPES,
    sakey_expired,
    grplvlroot,
    grplvladmin,
    grplvldev,
    grplvlall,
)
from app.info.app_info import *
from decouple import config
import hashlib
import hmac
import jwt
import logging
import random
import yaml

try:
    from yaml import CSafeLoader as _YamlSafeLoader
except ImportError:  # pragma: no cover - fallback bila LibYAML tidak tersedia
    from yaml import SafeLoader as _YamlSafeLoader

logger = logging.getLogger("beescout")


async def enqueue_contract_event(change_type: str, contract_id: str, version, updated_at):
    """#147: antrekan pemberitahuan perubahan kontrak (webhook)."""
    return await _webhooks.enqueue_contract_event(
        change_type, contract_id, version, updated_at
    )


async def _queue_contract_event(change_type: str, contract_id: str, version, updated_at) -> None:
    """Jaring pengaman: kegagalan antrean tidak boleh menggagalkan simpan."""
    try:
        await enqueue_contract_event(change_type, contract_id, version, updated_at)
    except Exception:
        logger.warning(
            "Gagal mengantrekan peristiwa webhook untuk kontrak %s.",
            contract_id,
        )


def _contract_metadata_version(contract_doc) -> Optional[str]:
    metadata = (contract_doc or {}).get("metadata") if isinstance(contract_doc, dict) else None
    if not isinstance(metadata, dict):
        return None
    version = metadata.get("version")
    if version is None:
        return None
    return version if isinstance(version, str) else str(version)


def _warn_consumer_without_stakeholders(data) -> None:
    """ADR-0007 (#94) mitigasi: dorong admin lengkapi stakeholders.

    Sejak Phase 3, akses-view kontrak derive dari `stakeholders[role IN
    (consumer, producer)]` (lihat `derive_team_scope`). `metadata.consumer[]`
    kini documentary saja. Bila admin mengisi `consumer[]` tapi tidak ada
    stakeholder consumer/producer ber-username, tim itu tidak akan melihat
    kontrak — log warning agar bisa ditindaklanjuti. Non-blocking.
    """
    metadata = data.metadata
    consumers = getattr(metadata, "consumer", None) or []
    if not any(getattr(c, "name", None) for c in consumers):
        return
    has_access_stakeholder = any(
        getattr(s, "role", None) in ("consumer", "producer") and getattr(s, "username", None)
        for s in (getattr(metadata, "stakeholders", None) or [])
    )
    if not has_access_stakeholder:
        logger.warning(
            "Kontrak %s punya metadata.consumer[] tapi tanpa stakeholder "
            "consumer/producer ber-username — tim consumer tidak akan melihat "
            "kontrak ini (ADR-0007).",
            getattr(data, "contract_number", "<unknown>"),
        )

def _validate_model_semantic(data) -> None:
    """Write-path enforcement blok semantic (#162 / ADR-0009). Pydantic tetap
    Optional[str] (read lenient); dipanggil dari /datacontract/add & /update.

    Enum `classification` → 422. Kontradiksi `is_pii` vs `classification`
    sengaja non-blocking (log warning) — kontrak tetap tersimpan, pengguna
    yang memutuskan mana yang benar.
    """
    for i, col in enumerate(getattr(data, "model", None) or []):
        sem = getattr(col, "semantic", None)
        if sem is None:
            continue
        cls = getattr(sem, "classification", None)
        if cls and cls not in SEMANTIC_CLASSIFICATIONS:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"model[{i}].semantic.classification '{cls}' tidak valid — "
                    f"gunakan: {' | '.join(SEMANTIC_CLASSIFICATIONS)} (#162)."
                ),
            )
        if cls and (cls in PII_CLASSIFICATIONS) != bool(getattr(col, "is_pii", False)):
            logger.warning(
                "Kontrak %s kolom '%s': is_pii=%s bertentangan dengan "
                "semantic.classification='%s' (ADR-0009, non-blocking).",
                getattr(data, "contract_number", "<unknown>"),
                getattr(col, "column", f"[{i}]"),
                getattr(col, "is_pii", False),
                cls,
            )


# #151 / ADR-0008: enum on_failure per layer. `skip` (buang record bermasalah)
# hanya bermakna di rule kolom — rule dataset tidak punya record untuk di-skip.
ON_FAILURE_DATASET = ("abort", "warn", "quiet")
ON_FAILURE_COLUMN = ("abort", "warn", "skip", "quiet")


def _contract_errors_detail(errors: list[dict]) -> str:
    parts = [f"{e['field']}: {e['message']}" for e in errors[:20]]
    remaining = len(errors) - 20
    if remaining > 0:
        parts.append(f"dan {remaining} kesalahan lain")
    return "; ".join(parts)


def _existing_legacy_stakeholder_roles(existing) -> set:
    """Role lama yang sudah tersimpan di kontrak (toleransi update, #114)."""
    if not isinstance(existing, dict):
        return set()
    metadata = existing.get("metadata")
    if not isinstance(metadata, dict):
        return set()
    stakeholders = metadata.get("stakeholders")
    if not isinstance(stakeholders, list):
        return set()
    roles = set()
    for stakeholder in stakeholders:
        if not isinstance(stakeholder, dict):
            continue
        role = stakeholder.get("role")
        if isinstance(role, str) and role in LEGACY_STAKEHOLDER_ROLES:
            roles.add(role)
    return roles


def _raise_contract_value_errors(data, tolerated_roles=()) -> None:
    """Write-path enforcement nilai kontrak (#184 / ADR-0008). Raise 422."""
    errors = contract_value_errors(data, tolerated_roles=tolerated_roles)
    if errors:
        raise HTTPException(status_code=422, detail=_contract_errors_detail(errors))


def _validate_quality_on_failure(data) -> None:
    """Write-path enforcement on_failure (#151). Pydantic tetap Optional[str]
    (read lenient); dipanggil dari /datacontract/add & /update. Raise 422."""
    for i, q in enumerate(getattr(data.metadata, "quality", None) or []):
        of = getattr(q, "on_failure", None)
        if of and of not in ON_FAILURE_DATASET:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"metadata.quality[{i}].on_failure '{of}' tidak valid — "
                    f"level dataset: {' | '.join(ON_FAILURE_DATASET)} "
                    "(skip hanya untuk rule kolom, #151)."
                ),
            )
    for i, col in enumerate(getattr(data, "model", None) or []):
        for j, q in enumerate(getattr(col, "quality", None) or []):
            of = getattr(q, "on_failure", None)
            if of and of not in ON_FAILURE_COLUMN:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"model[{i}].quality[{j}].on_failure '{of}' tidak valid — "
                        f"gunakan: {' | '.join(ON_FAILURE_COLUMN)} (#151)."
                    ),
                )


# Origins allowed to make cross-origin requests (comma-separated in env)
_raw_origins = config("ALLOWED_ORIGINS", default="http://localhost:3000,http://localhost:3001")
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

# Set to "false" only in local dev without HTTPS
COOKIE_SECURE = config("COOKIE_SECURE", default="true").lower() == "true"

# Rate limiter — key per client IP
limiter = Limiter(key_func=get_remote_address)

# Database declaration
usrcollection = database[col_usr]
dccollection = database[col_dgr]
catalogcollection = database["catalog_rules"]
aprcollection = database[col_apr]
domcollection = database[col_dom]

# Error response
usrnotallowed = [usr_403, usr_403_elders, usr_403_guardian]
dcnotfound = dc_404
dcnotvalid = dc_412  # # persiapan untuk validasi YAML / JSON
dc_404_notfound = HTTPException(status_code=404, detail=dcnotfound)
botnotallowed = [usr_403_optimus, usr_403_megatron, usr_403_grimlock]
hmnnotallowed = [usr_403_optimus2, usr_403_megatron2, usr_403_grimlock2]

# Stakeholder visibility roles — minimal 1 entri dengan salah satu role
# berikut wajib di metadata.stakeholders pada write path (ADR-0007).
# Pydantic Metadata.stakeholders tetap Optional agar read path lenient
# untuk kontrak legacy; enforcement terjadi di handler /datacontract/add,
# /datacontract/update, dan /contracts/import-yaml.
VISIBILITY_STAKEHOLDER_ROLES = ("consumer", "producer")
VISIBILITY_STAKEHOLDER_REQ_MSG = (
    "metadata.stakeholders wajib berisi minimal 1 entri dengan role "
    "'consumer' atau 'producer' agar tim terkait dapat melihat kontrak."
)

app = FastAPI(
    title=app_title,
    description=app_description,
    summary=app_summary,
    version=app_version,
    # terms_of_service=terms_of_service,
    contact={
        "name": app_contact_name,
        "url": app_contact_url,
        "email": app_contact_email,
    },
    license_info={
        "name": app_license_info_name,
        "url": app_license_info_url,
    },
    docs_url="/docs",
    redoc_url="/redoc",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(RequestValidationError)
async def _request_validation_exception_handler(request: Request, exc: RequestValidationError):
    # Jangan salin nilai input (bisa NaN/Infinity atau objek dalam) ke jawaban.
    detail = [
        {
            "type": err.get("type"),
            "loc": list(err.get("loc", [])),
            "msg": err.get("msg"),
        }
        for err in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


@app.exception_handler(RecursionError)
async def _recursion_error_handler(request: Request, exc: RecursionError):
    return JSONResponse(
        status_code=400,
        content={"detail": "Permintaan terlalu bertingkat untuk diproses."},
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    # PATCH/PUT/DELETE wajib ada — tanpa ini browser memblokir preflight
    # untuk edit/nonaktifkan user, edit domain, update kontrak (issue #58).
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


# ── Role-gated dependency helpers ─────────────────────────────────────────────
# These wrap token_verification so they can be used with Depends() in routes.

async def require_root(current_user: dict = Depends(token_verification)):
    await access_verification(current_user["lvl"], current_user["sts"], grplvlroot)
    return current_user


async def require_admin(current_user: dict = Depends(token_verification)):
    await access_verification(current_user["lvl"], current_user["sts"], grplvladmin)
    return current_user


async def require_any(current_user: dict = Depends(token_verification)):
    await access_verification(current_user["lvl"], current_user["sts"], grplvlall)
    return current_user


async def require_users_verify(current_user: dict = Depends(token_verification)):
    """Hanya SA Key yang scope-nya eksplisit memuat `users:verify` (#146)."""
    scopes = current_user.get("scopes")
    if (
        current_user.get("typ") != "sa"
        or not isinstance(scopes, list)
        or "users:verify" not in scopes
    ):
        raise HTTPException(
            status_code=403,
            detail="Hanya SA Key ber-scope users:verify yang diizinkan.",
        )
    return current_user


# ── SA Key helpers ────────────────────────────────────────────────────────────


def _iso_utc(value):
    """Serialisasi timestamp ke ISO-8601 UTC berakhiran `Z`.

    `expire_at` dan `revoked_at` disimpan sebagai UTC naif. `generated_at`
    lama tersimpan dengan waktu lokal server (`datetime.now()`), sehingga
    nilainya bisa bergeser sebesar zona waktu server saat dibaca sebagai UTC.
    """
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return value.isoformat() + "Z"


def _sakey_digest(private_key: str) -> str:
    return hashlib.sha256(private_key.encode()).hexdigest()


def verify_sakey_secret(doc: dict, private_key: str) -> bool:
    """Cocokkan private key dengan dokumen SA.

    Key lama tersimpan sebagai bcrypt, yang hanya membaca 72 byte pertama —
    karena itu tanda tangan JWT penuh wajib diverifikasi lebih dulu.
    """
    digest = doc.get("private_key_sha256")
    if digest:
        return hmac.compare_digest(digest, _sakey_digest(private_key))
    hashed = doc.get("private_key")
    if not hashed:
        return False
    try:
        claims = jwt.decode(private_key, sa_secret, algorithms=[sa_alg])
    except (jwt.PyJWTError, ValueError):
        return False
    return claims.get("cln") == doc.get("client_id") and Hasher.verify_password(
        private_key, hashed
    )


# ── Domain helpers ────────────────────────────────────────────────────────────

def slugify_domain(raw: str) -> str:
    """Normalise a domain name into a lowercase slug — the matching key."""
    return "-".join((raw or "").strip().lower().split())


# Dua domain yang selalu ada sejak hari ke-1 (issue #74):
#   `root`  — domain akun super admin (dibuat /setup)
#   `admin` — domain default tim Enterprise Data Steward
# Ditandai `is_default=True` supaya tidak bisa dinonaktifkan/dihapus.
_DEFAULT_DOMAINS = [
    {"name": "root",  "label": "Root"},
    {"name": "admin", "label": "Admin"},
]


async def seed_default_domains() -> int:
    """Idempoten: insert domain default yang belum ada. Return jumlah yang
    benar-benar diinsert (0 berarti semuanya sudah ada).

    Dipanggil oleh /setup dan _seed_root_from_env supaya katalog Domain
    tidak pernah kosong di lingkungan fresh.
    """
    inserted = 0
    now = datetime.now()
    for spec in _DEFAULT_DOMAINS:
        if await domcollection.find_one({"name": spec["name"]}):
            continue
        await domcollection.insert_one({
            "name":        spec["name"],
            "label":       spec["label"],
            "description": "",
            "is_active":   True,
            "is_default":  True,
            "created_at":  now,
        })
        inserted += 1
    return inserted


async def derive_approvers_by_role(contract: dict) -> tuple[Dict[str, list], list]:
    """Hitung approver per peran untuk satu kontrak (lihat ADR-0005, supersedes ADR-0004).

    Mengembalikan tuple (approvers_by_role, fallback_roles):
      - approvers_by_role: dict {"owner": [...], "producer": [...], "consumer": [...]}
      - fallback_roles: peran yang kosong → auto-pass (audit trail).

    Ketiga peran diturunkan dari `metadata.stakeholders[role,username]`.
    Admin/root tidak lagi otomatis ikut sebagai approver — governance
    sepenuhnya per-stakeholder.

    Hanya stakeholder ber-username yang **aktif** di koleksi user yang dihitung.
    Username inaktif disaring agar approval tidak nyangkut.
    """
    metadata = contract.get("metadata") or {}
    stakeholders = metadata.get("stakeholders") or []

    def _candidates(role: str) -> set:
        return {
            s["username"] for s in stakeholders
            if s.get("role") == role and s.get("username")
        }

    owner_candidates    = _candidates("owner")
    producer_candidates = _candidates("producer")
    consumer_candidates = _candidates("consumer")

    # Saring kandidat: hanya user yang masih aktif
    all_candidates = owner_candidates | producer_candidates | consumer_candidates
    active_set: set = set()
    if all_candidates:
        active_docs = await usrcollection.find(
            {"username": {"$in": list(all_candidates)}, "is_active": True},
            {"username": 1, "_id": 0},
        ).to_list(None)
        active_set = {u["username"] for u in active_docs}

    approvers_by_role = {
        "owner":    sorted(owner_candidates & active_set),
        "producer": sorted(producer_candidates & active_set),
        "consumer": sorted(consumer_candidates & active_set),
    }
    fallback_roles = [r for r, users in approvers_by_role.items() if not users]
    return approvers_by_role, fallback_roles


def is_consensus_reached(approvers_by_role: dict, votes: list) -> bool:
    """Konsensus tercapai bila tiap peran non-kosong punya >= 1 vote approved."""
    approved = {v["username"] for v in votes if v.get("vote") == "approved"}
    for users in approvers_by_role.values():
        if not users:
            continue  # peran kosong → auto-pass
        if not (set(users) & approved):
            return False
    return True


async def derive_catalog_approvers() -> tuple[Dict[str, list], list]:
    """Approver untuk pengajuan modul rule catalog (issue #69 / #27).

    Rule catalog adalah resource **global** (tidak terikat kontrak), jadi
    tata kelolanya lewat governance role steward (= admin/root aktif), bukan
    via stakeholder per-kontrak seperti ADR-0005. Konsisten dengan keputusan
    "Opsi C khusus steward-only" yang dicatat saat diskusi #27.
    """
    docs = await usrcollection.find(
        {"type": "user", "group_access": {"$in": grplvladmin}, "is_active": True},
        {"username": 1, "_id": 0},
    ).to_list(None)
    stewards = sorted({u["username"] for u in docs})
    approvers_by_role = {"steward": stewards}
    fallback_roles = [] if stewards else ["steward"]
    return approvers_by_role, fallback_roles


async def validate_data_domain(domain: str):
    """Ensure `data_domain` refers to an active, registered domain.

    Skipped while the `domains` collection is still empty — keeps free-text
    domains valid until an admin starts curating the catalog (backward compat,
    see issue #34). Once any domain exists, the value must match a known slug.
    """
    if not await domcollection.count_documents({}):
        return
    match = await domcollection.find_one({"name": domain, "is_active": True})
    if not match:
        raise HTTPException(
            status_code=422,
            detail=f"Domain '{domain}' tidak terdaftar atau tidak aktif. "
                   "Pilih dari katalog Domain Data.",
        )


@app.get("/health", tags=["system"])
async def health_check():
    return {"status": "ok", "version": app_version}


@app.get("/setup/status", tags=["system"])
async def setup_status():
    """Returns whether the initial root account has been created."""
    existing_root = await usrcollection.find_one({"group_access": "root", "is_active": True})
    return {"setup_complete": existing_root is not None}


@app.post("/setup", tags=["system"])
async def bootstrap_setup(user_form: SetupRequest):
    """
    Internal bootstrap endpoint used by the web setup flow to create the first root account.
    Returns 409 if a root account already exists.
    The web setup page is disabled once setup is complete.
    """
    existing_root = await usrcollection.find_one({"group_access": "root", "is_active": True})
    if existing_root:
        raise HTTPException(status_code=409, detail="Setup already complete. A root account exists.")

    if len(user_form.password) < 8:
        raise HTTPException(status_code=422, detail=pwd_422_long)

    valid_chars = set(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_+={}[]<>,./?;:'\""
    )
    if not any(c.isupper() for c in user_form.password):
        raise HTTPException(status_code=422, detail=pwd_422_upcase)
    if not any(c.islower() for c in user_form.password):
        raise HTTPException(status_code=422, detail=pwd_422_locase)
    if not any(c.isdigit() for c in user_form.password):
        raise HTTPException(status_code=422, detail=pwd_422_num)
    if not any(c in valid_chars for c in user_form.password if not c.isalnum()):
        raise HTTPException(status_code=422, detail=pwd_422_spc)

    hashed_password = Hasher.get_password_hash(user_form.password)

    # Jaga invariant "tepat satu root aktif": non-aktifkan semua dokumen root
    # lama yang masih tersisa sebelum membuat root baru. Kode hanya sampai sini
    # bila tidak ada root AKTIF (cek 409 di atas) — jadi yang ter-disable hanya
    # root non-aktif yang menggantung; defensif terhadap dokumen tanpa field
    # `is_active`.
    await usrcollection.update_many(
        {"group_access": "root"},
        {"$set": {"is_active": False}},
    )

    user_data = {
        "username": user_form.username,
        "password": hashed_password,
        "name": user_form.name,
        "group_access": "root",
        # Root selalu di domain "root" (#74, #84). Field ini tidak ada di
        # SetupRequest sehingga invariant tidak bisa di-bypass dari form.
        "data_domain": "root",
        "is_active": True,
        "type": "user",
        "created_at": datetime.now(),
    }
    await usrcollection.insert_one(user_data)

    # Seed domain default ('root', 'admin') jika belum ada (#74). Idempoten
    # supaya /setup yang dipanggil ulang (mis. test rerun) aman.
    await seed_default_domains()

    sample_contracts_imported = 0
    if user_form.import_sample_contracts:
        sample_contracts = load_sample_contracts_addon()
        sample_updated_at = utc_now()
        for contract in sample_contracts:
            contract_doc = {
                **contract,
                "created_by": user_form.username,
                "updated_at": sample_updated_at,
            }
            try:
                await dccollection.insert_one(contract_doc)
                sample_contracts_imported += 1
            except DuplicateKeyError:
                continue

    catalog_rules_imported = False
    catalog_rules_count = 0
    if user_form.import_catalog_rules:
        catalog_rules = load_catalog_rules_addon()
        if catalog_rules and await catalogcollection.count_documents({}) == 0:
            await catalogcollection.insert_many(catalog_rules)
            catalog_rules_imported = True
            catalog_rules_count = len(catalog_rules)

    return {
        "message": "Root account created. Please log in.",
        "sample_contracts_imported": sample_contracts_imported > 0,
        "sample_contracts_count": sample_contracts_imported,
        "catalog_rules_imported": catalog_rules_imported,
        "catalog_rules_count": catalog_rules_count,
    }


@app.on_event("startup")
async def ensure_indexes():
    await dccollection.create_index("contract_number", unique=True)
    await domcollection.create_index("name", unique=True)


@app.on_event("startup")
async def start_webhook_worker():
    await _webhooks.startup_webhooks()


@app.on_event("shutdown")
async def stop_webhook_worker():
    await _webhooks.shutdown_webhooks()


# Auto-seed root account dari env vars saat startup (issue #32).
# Pola serupa Grafana (GF_SECURITY_ADMIN_PASSWORD) — memudahkan automated
# deployment yang tidak bisa curl /setup interaktif. Idempoten: kalau
# root aktif sudah ada, skip diam-diam. Password lemah → startup gagal
# dengan RuntimeError jelas (lebih baik fail-fast daripada akun lemah).
async def _seed_root_from_env() -> None:
    username = config("SEED_ROOT_USERNAME", default="")
    password = config("SEED_ROOT_PASSWORD", default="")
    if not username or not password:
        return  # env tidak di-set → tidak ada aksi

    # Validasi policy yang sama dengan /setup
    valid_special_chars = set(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_+={}[]<>,./?;:'\""
    )
    checks = [
        (len(password) < 8,                                                    pwd_422_long),
        (not any(c.isupper() for c in password),                               pwd_422_upcase),
        (not any(c.islower() for c in password),                               pwd_422_locase),
        (not any(c.isdigit() for c in password),                               pwd_422_num),
        (not any(c in valid_special_chars for c in password if not c.isalnum()), pwd_422_spc),
    ]
    for failed, message in checks:
        if failed:
            raise RuntimeError(f"SEED_ROOT_PASSWORD invalid: {message}")

    existing_root = await usrcollection.find_one(
        {"group_access": "root", "is_active": True}
    )
    if existing_root:
        return  # idempotent — root aktif sudah ada

    # Jaga invariant "tepat satu root aktif" sama seperti /setup
    await usrcollection.update_many(
        {"group_access": "root"},
        {"$set": {"is_active": False}},
    )

    hashed = Hasher.get_password_hash(password)
    await usrcollection.insert_one({
        "username":     username,
        "password":     hashed,
        "name":         config("SEED_ROOT_NAME",   default=username),
        "group_access": "root",
        # Issue #74: root selalu di domain "root". SEED_ROOT_DOMAIN sengaja
        # tidak lagi dibaca — invariant ditegakkan oleh seed_default_domains().
        "data_domain":  "root",
        "is_active":    True,
        "type":         "user",
        "created_at":   datetime.now(),
    })
    await seed_default_domains()
    print(f"[seed] Root account '{username}' created from SEED_ROOT_* env.")


@app.on_event("startup")
async def auto_seed_root():
    await _seed_root_from_env()


@app.get("/", response_class=RedirectResponse, status_code=302)
async def default_page():
    return "/welcome"


@app.get("/welcome")
async def welcome():
    with open("app/welcome_page.html", "r") as f:
        content = f.read()

        content = content.replace("{APP_TITLE}", app_title)
        content = content.replace("{APP_VERSION}", app_version)
        content = content.replace("{APP_CONTACT_NAME}", app_contact_name)
        content = content.replace("{APP_LICENSE_INFO_NAME}", app_license_info_name)
        content = content.replace("{APP_LICENSE_INFO_URL}", app_license_info_url)

    return HTMLResponse(content=content)


# Pesan seragam: jangan membedakan user tidak ada, password salah, atau nonaktif.
_LOGIN_FAILED = "Username atau password salah."
_SAKEY_LOGIN_FAILED = "Client ID atau private key salah."
# Hash bcrypt tiruan (cost sama dengan hash asli) agar waktu respons setara.
_LOGIN_DUMMY_HASH = Hasher.get_password_hash("dummy-password-for-timing")


# Generate Token
@app.post("/login")
@limiter.limit("10/minute")
async def login_for_access_token(request: Request, credentials: LoginRequest):
    username = credentials.username
    password = credentials.password

    db_user = await usrcollection.find_one(
        {"username": username, "type": "user"}
    )
    if not db_user:
        Hasher.verify_password(password, _LOGIN_DUMMY_HASH)
        raise HTTPException(status_code=401, detail=_LOGIN_FAILED)

    stored_hash = db_user.get("password")
    if not Hasher.verify_password(password, stored_hash or _LOGIN_DUMMY_HASH):
        raise HTTPException(status_code=401, detail=_LOGIN_FAILED)
    # Password diverifikasi dulu, baru status akun.
    if not stored_hash or not db_user.get("is_active"):
        raise HTTPException(status_code=401, detail=_LOGIN_FAILED)

    access_token_expires = tkn_exp
    access_token = create_jwt_token(
        {
            "usr": db_user["username"],
            "lvl": db_user["group_access"],
            "sts": db_user["is_active"],
            "tim": db_user["data_domain"],
            "typ": db_user["type"],
        },
        access_token_expires,
    )

    response = JSONResponse(
        content={
            "message": "Login successful",
            "user_id": str(db_user.get("username")),
            "name": db_user.get("name"),
        }
    )
    response.set_cookie(
        key="access_token",
        value=f"Bearer {access_token}",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="Strict",
        max_age=access_token_expires * 60,
    )
    return response


@app.post("/login/midware", tags=["user"])
@limiter.limit("10/minute")
async def login_with_sakey(request: Request, credentials: SakeyLoginRequest):
    client_id = credentials.client_id
    private_key = credentials.private_key

    sa_user = await usrcollection.find_one(
        {"client_id": client_id, "type": "sa", "is_active": True}
    )
    if not sa_user or sakey_expired(sa_user) or not verify_sakey_secret(
        sa_user, private_key
    ):
        raise HTTPException(status_code=401, detail=_SAKEY_LOGIN_FAILED)

    creator = await find_active_user(sa_user.get("generated_by"))
    if not creator:
        raise HTTPException(status_code=401, detail=_SAKEY_LOGIN_FAILED)

    access_token = create_jwt_token_sakey(
        {
            "client_id": sa_user["client_id"],
            "cln": sa_user["client_id"],
            "usr": sa_user.get("generated_by"),
            "lvl": creator.get("group_access"),
            "sts": creator.get("is_active"),
            "tim": creator.get("data_domain"),
            "typ": sa_user["type"],
        },
        sa_exp * 24 * 60,  # convert days to minutes
    )

    expire_at = sa_user.get("expire_at") or datetime.utcnow() + timedelta(days=sa_exp)
    response = JSONResponse(
        content={
            "message": "Login successful (SAKey)",
            "client_id": sa_user["client_id"],
            "expire_at": expire_at.isoformat() + "Z",
        }
    )
    response.set_cookie(
        key="access_token",
        value=f"Bearer {access_token}",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="Strict",
    )
    return response


@app.post("/logout")
async def logout_user():
    response = JSONResponse(content={"message": "Logout successful"})
    response.delete_cookie("access_token", path="/")
    return response


# # # ======================= Users
# # # ======================= Bagian ini untuk kebutuhan manajemen user
@app.post("/user/create", tags=["user"])
async def create_user(
    user_form: UserCreate, current_user: dict = Depends(token_verification)
):
    # # checking access level
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvladmin)
    # # checking access level

    if not user_form.username:
        raise HTTPException(status_code=412, detail=usr_412_uname)
    if not user_form.password:
        raise HTTPException(status_code=412, detail=usr_412_pwd)
    if not user_form.name:
        raise HTTPException(status_code=412, detail=usr_412_name)
    if not user_form.group_access:
        raise HTTPException(status_code=412, detail=usr_412_level)
    # #91: alias legacy `user` ditolak — value resmi `business_user`.
    if user_form.group_access == "user":
        raise HTTPException(
            status_code=422,
            detail="Peran 'user' sudah tidak berlaku — gunakan 'business_user'. "
                   "Data lama dimigrasi via `make migrate-role-business-user` (#91).",
        )
    if not user_form.data_domain:
        raise HTTPException(status_code=412, detail=usr_412_team)
    # if not user_form.is_active:
    #     raise HTTPException(status_code=412, detail="Status active is required")

    user_info = await usrcollection.find_one({"username": user_form.username})

    # Cek apakah user yang digunakan adalah root
    # karena hanya root yang boleh menambahkan user root lainya
    if user_level not in grplvlroot or user_status == False:
        raise HTTPException(status_code=403, detail=random.choice(usrnotallowed))

    # Cek apakah sudah ada user root active
    # itupun dalam kondisi root yang ditambahkan harus mode is_active = False
    if user_form.group_access in grplvlroot and user_form.is_active == True:
        raise HTTPException(status_code=409, detail=usr_409_root)

    # Cek apakah username sudah ada
    if user_info:
        raise HTTPException(status_code=409, detail=usr_409_taken)

    # Cek apakah password terdiri dari minimal 8 char
    if len(user_form.password) < 8:
        raise HTTPException(status_code=422, detail=pwd_422_long)

    # Cek apakah password terdiri dari huruf besar, kecil, angka serta char khusus
    valid_chars = set(
        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*()-_+={}[]<>,./?;:'\""
    )
    if not any(c in valid_chars for c in user_form.password):
        raise HTTPException(status_code=422, detail=pwd_422_all)

    # Cek apakah password mengandung setidaknya satu huruf besar, satu huruf kecil, satu angka, dan satu karakter khusus
    if not any(c.isupper() for c in user_form.password):
        raise HTTPException(status_code=422, detail=pwd_422_upcase)

    if not any(c.islower() for c in user_form.password):
        raise HTTPException(status_code=422, detail=pwd_422_locase)

    if not any(c.isdigit() for c in user_form.password):
        raise HTTPException(status_code=422, detail=pwd_422_num)

    if not any(c in valid_chars for c in user_form.password if not c.isalnum()):
        raise HTTPException(status_code=422, detail=pwd_422_spc)

    # data_domain harus terdaftar di katalog domain (jika katalog sudah dipakai)
    await validate_data_domain(user_form.data_domain)

    # hashing password
    hashed_password = Hasher.get_password_hash(user_form.password)

    # populate user data
    user_data = {
        "username": user_form.username,
        "password": hashed_password,
        "name": user_form.name,
        "group_access": user_form.group_access,
        "data_domain": user_form.data_domain,
        "is_active": user_form.is_active,
        "type": "user",
        "created_at": datetime.now(),
    }

    # insert user
    await usrcollection.insert_one(user_data)

    return {"message": "User created successfully"}


@app.post("/sakey/create", tags=["user"])
async def create_sakey(
    response: Response,
    scope: Optional[List[str]] = Query(None),
    current_user: dict = Depends(token_verification),
):
    """Buat SA Key. Tanpa `scope` → akses penuh sesuai role pembuat.

    Dengan `scope` (bisa diulang) → key hanya boleh memanggil endpoint scope itu
    (#144). Scope hanya mempersempit, tidak pernah menambah hak pembuatnya.
    """
    if current_user.get("typ") != "user":
        raise HTTPException(status_code=403, detail=random.choice(botnotallowed))

    # # checking access level
    user_uname = current_user["usr"]
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    user_team = current_user["tim"]
    await access_verification(user_level, user_status, grplvldev)
    # # checking access level

    if user_level not in grplvldev or user_status == False:
        raise HTTPException(status_code=403, detail=random.choice(usrnotallowed))

    unknown = sorted(set(scope or []) - set(SA_SCOPES))
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Scope tidak dikenal: {', '.join(unknown)}. "
                   f"Tersedia: {', '.join(sorted(SA_SCOPES))}.",
        )

    clientid = cn_generator()

    user_data = {
        "cln": clientid,
        "usr": user_uname,
        "typ": "sa",
        "lvl": user_level,
        "sts": user_status,
        "tim": user_team,
    }

    privatekey = create_private_key(user_data, sa_exp)
    expire_at = datetime.utcnow() + timedelta(days=sa_exp)
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    sa_data = {
        "client_id": clientid,
        # SHA-256, bukan bcrypt: bcrypt hanya membaca 72 byte pertama, padahal
        # awal JWT bisa ditebak dari client_id. Key-nya sendiri ber-entropi tinggi.
        "private_key_sha256": _sakey_digest(privatekey),
        "type": "sa",
        "generated_by": user_uname,
        "generated_at": now,
        "group_access": user_level,
        "data_domain": user_team,
        "is_active": True,
        "expire_at": expire_at,
        "created_at": now,
    }
    if scope:
        sa_data["scopes"] = sorted(set(scope))

    # insert user
    await usrcollection.insert_one(sa_data)
    response.headers["Cache-Control"] = "no-store"

    return {
        "client_id": clientid,
        "scopes": sa_data.get("scopes"),
        "private_key": privatekey,
        "generated_by": user_uname,
        "generated_at": _iso_utc(now),
    }


@app.get("/sakey/lists", tags=["user"])
async def list_sakeys(current_user: dict = Depends(token_verification)):
    if current_user.get("typ") != "user":
        raise HTTPException(status_code=403, detail=random.choice(botnotallowed))

    user_uname = current_user.get("usr")
    user_level = current_user.get("lvl")
    user_status = current_user.get("sts")

    await access_verification(user_level, user_status, grplvlall)

    # Jika user adalah root, tampilkan semua SAKey
    if user_level in grplvlroot:
        sakey_cursor = usrcollection.find({"type": "sa"})
    else:
        # Jika bukan root, hanya tampilkan SAKey yang dibuat oleh user sendiri
        sakey_cursor = usrcollection.find({"type": "sa", "generated_by": user_uname})

    sakey_list = []
    async for sakey in sakey_cursor:
        sakey_list.append(
            {
                "client_id": sakey.get("client_id"),
                "generated_at": _iso_utc(sakey.get("generated_at")),
                "is_active": sakey.get("is_active"),
                "scopes": sakey.get("scopes"),
                "expire_at": _iso_utc(sakey.get("expire_at")),
            }
        )

    return {"sakeys": sakey_list}


@app.get("/sakey/verify", tags=["user"])
async def verify_sakey(current_user: dict = Depends(token_verification)):
    """Cek sesi SA Key masih berlaku beserta scope-nya (#144)."""
    if current_user.get("typ") != "sa":
        raise HTTPException(status_code=403, detail=random.choice(hmnnotallowed))

    doc = await usrcollection.find_one(
        {"client_id": current_user.get("cln"), "type": "sa"}
    )
    return {
        "client_id": doc.get("client_id"),
        "group_access": doc.get("group_access"),
        "data_domain": doc.get("data_domain"),
        "scopes": doc.get("scopes"),
        "is_active": doc.get("is_active"),
        "expire_at": _iso_utc(doc.get("expire_at")),
    }


@app.delete("/sakey/{client_id}", tags=["user"])
async def revoke_sakey(
    client_id: str, current_user: dict = Depends(token_verification)
):
    """Cabut SA Key (#144). Sesi yang sudah terbit ikut ditolak seketika.

    Rotasi tanpa downtime: buat key baru → pindahkan konsumen → cabut key lama.
    """
    if current_user.get("typ") != "user":
        raise HTTPException(status_code=403, detail=random.choice(botnotallowed))
    await access_verification(
        current_user.get("lvl"), current_user.get("sts"), grplvlall
    )

    doc = await usrcollection.find_one({"client_id": client_id, "type": "sa"})
    # 404 juga untuk key milik orang lain — tidak membocorkan keberadaannya.
    if not doc or (
        current_user.get("lvl") not in grplvlroot
        and doc.get("generated_by") != current_user.get("usr")
    ):
        raise HTTPException(status_code=404, detail="SA Key tidak ditemukan.")

    await usrcollection.update_one(
        {"client_id": client_id, "type": "sa"},
        {"$set": {
            "is_active": False,
            "revoked_at": _iso_utc(datetime.now(timezone.utc)),
            "revoked_by": current_user.get("usr"),
        }},
    )
    return {"message": "SA Key dicabut."}


@app.get("/user/lists", tags=["user"])
async def list_users(current_user: dict = Depends(require_admin)):
    """List semua user. Hanya dapat diakses oleh root dan admin."""
    # Hanya dokumen type user — SA key berbagi koleksi tapi bukan akun user.
    cursor = usrcollection.find({"type": "user"}, {"_id": 0, "password": 0, "private_key": 0, "private_key_sha256": 0})
    users = await cursor.to_list(length=500)
    return users


@app.get("/user/basic", tags=["user"])
async def list_users_basic(current_user: dict = Depends(require_any)):
    """Direktori ringan {username, name} user **aktif** untuk pengisian
    stakeholder kontrak. Hanya field yang diperlukan UI di-expose, sehingga
    bisa dibuka ke semua role tanpa kebocoran data sensitif.
    """
    cursor = usrcollection.find(
        {"is_active": True, "type": {"$ne": "sa"}},
        {"_id": 0, "username": 1, "name": 1},
    )
    return await cursor.to_list(length=500)


@app.patch("/user/{username}", tags=["user"])
async def update_user(username: str, payload: dict = Body(...), current_user: dict = Depends(require_root)):
    """Edit user (nama, peran, domain, status aktif, password). Hanya root."""
    target = await usrcollection.find_one({"username": username})
    if not target or target.get("type") == "sa":
        raise HTTPException(status_code=404, detail="User tidak ditemukan.")

    # Tidak boleh edit sesama root
    if target.get("group_access") in grplvlroot:
        raise HTTPException(status_code=403, detail="Tidak dapat mengubah akun root lain.")

    allowed_fields = {"name", "group_access", "data_domain", "is_active", "password"}
    update_data = {k: v for k, v in payload.items() if k in allowed_fields}

    if not update_data:
        raise HTTPException(status_code=400, detail="Tidak ada field yang valid untuk diupdate.")

    if "password" in update_data:
        pwd = update_data["password"]
        if len(pwd) < 8 or not any(c.isupper() for c in pwd) or not any(c.islower() for c in pwd) \
                or not any(c.isdigit() for c in pwd) or not any(not c.isalnum() for c in pwd):
            raise HTTPException(status_code=422, detail="Password harus min. 8 karakter, mengandung huruf besar, kecil, angka, dan karakter khusus.")
        update_data["password"] = Hasher.get_password_hash(pwd)

    if "group_access" in update_data and update_data["group_access"] in grplvlroot:
        raise HTTPException(status_code=403, detail="Tidak dapat mengubah peran menjadi root.")

    # #91: alias legacy `user` ditolak — value resmi `business_user`.
    if update_data.get("group_access") == "user":
        raise HTTPException(
            status_code=422,
            detail="Peran 'user' sudah tidak berlaku — gunakan 'business_user'. "
                   "Data lama dimigrasi via `make migrate-role-business-user` (#91).",
        )

    if "data_domain" in update_data:
        await validate_data_domain(update_data["data_domain"])

    await usrcollection.update_one({"username": username}, {"$set": update_data})
    return {"message": f"User '{username}' berhasil diperbarui."}


@app.delete("/user/{username}", tags=["user"])
async def delete_user(username: str, current_user: dict = Depends(require_root)):
    """Hapus user permanen. Hanya root. Tidak bisa hapus root lain."""
    target = await usrcollection.find_one({"username": username})
    if not target or target.get("type") == "sa":
        raise HTTPException(status_code=404, detail="User tidak ditemukan.")

    if target.get("group_access") in grplvlroot:
        raise HTTPException(status_code=403, detail="Tidak dapat menghapus akun root.")

    caller = current_user["usr"]
    if username == caller:
        raise HTTPException(status_code=403, detail="Tidak dapat menghapus akun sendiri.")

    await usrcollection.delete_one({"username": username})
    return {"message": f"User '{username}' berhasil dihapus."}


# ── Domain management ─────────────────────────────────────────────────────────
# `data_domain` adalah kunci akses kontrak (exact-string match di
# /datacontract/filter). Katalog domain terstandarisasi mencegah typo /
# inkonsistensi kapitalisasi yang membuat user kehilangan akses. Lihat #34.


@app.get("/domain/lists", tags=["domain"])
async def list_domains(
    include_inactive: bool = False,
    current_user: dict = Depends(require_admin),
):
    """Daftar domain. Default hanya domain aktif — `include_inactive=true`
    untuk menyertakan domain yang sudah dinonaktifkan (halaman manajemen)."""
    query = {} if include_inactive else {"is_active": True}
    cursor = domcollection.find(query, {"_id": 0})
    domains = await cursor.to_list(length=500)
    for d in domains:
        d["user_count"] = await usrcollection.count_documents(
            {"data_domain": d["name"], "type": "user"}
        )
    domains.sort(key=lambda d: (d.get("label") or d.get("name") or "").lower())
    return domains


@app.get("/domain/basic", tags=["domain"])
async def list_domains_basic(current_user: dict = Depends(require_any)):
    """Direktori ringan {name, label} domain **aktif** untuk pengisian
    field Pemilik kontrak (#73). Mirror pola /user/basic — minim data,
    bisa diakses semua role tanpa kebocoran info sensitif."""
    cursor = domcollection.find(
        {"is_active": True},
        {"_id": 0, "name": 1, "label": 1},
    )
    domains = await cursor.to_list(length=500)
    domains.sort(key=lambda d: (d.get("label") or d.get("name") or "").lower())
    return domains


@app.post("/domain/create", tags=["domain"], status_code=201)
async def create_domain(
    payload: DomainCreate, current_user: dict = Depends(require_admin)
):
    """Buat domain baru. `name` di-slugify jadi kunci matching lowercase."""
    name = slugify_domain(payload.name)
    if not name:
        raise HTTPException(status_code=412, detail="Nama domain wajib diisi.")
    label = (payload.label or "").strip()
    if not label:
        raise HTTPException(status_code=412, detail="Label domain wajib diisi.")
    if await domcollection.find_one({"name": name}):
        raise HTTPException(status_code=409, detail=f"Domain '{name}' sudah ada.")
    await domcollection.insert_one({
        "name": name,
        "label": label,
        "description": (payload.description or "").strip(),
        "is_active": True,
        "created_at": datetime.now(),
    })
    return {"message": f"Domain '{label}' berhasil dibuat.", "name": name}


@app.patch("/domain/{name}", tags=["domain"])
async def update_domain(
    name: str, payload: DomainUpdate, current_user: dict = Depends(require_admin)
):
    """Edit label / deskripsi / status aktif. `name` tidak bisa diubah."""
    target = await domcollection.find_one({"name": name})
    if not target:
        raise HTTPException(status_code=404, detail="Domain tidak ditemukan.")

    # Domain default ('root', 'admin') read-only sepenuhnya (#85).
    # Why: rename label `admin` → "Root" akan bentrok dengan label domain `root`
    # di dropdown user assignment dan membuka jalan social engineering.
    if target.get("is_default"):
        raise HTTPException(
            status_code=409,
            detail=f"Domain default '{name}' tidak bisa diubah.",
        )

    update_data: dict = {}
    if payload.label is not None:
        label = payload.label.strip()
        if not label:
            raise HTTPException(status_code=412, detail="Label domain wajib diisi.")
        update_data["label"] = label
    if payload.description is not None:
        update_data["description"] = payload.description.strip()
    if payload.is_active is not None:
        update_data["is_active"] = payload.is_active

    if not update_data:
        raise HTTPException(status_code=400, detail="Tidak ada field yang valid untuk diupdate.")

    await domcollection.update_one({"name": name}, {"$set": update_data})
    return {"message": f"Domain '{name}' berhasil diperbarui."}


@app.delete("/domain/{name}", tags=["domain"])
async def deactivate_domain(
    name: str, current_user: dict = Depends(require_admin)
):
    """Nonaktifkan domain (soft delete). Dokumen tetap disimpan karena
    user existing mungkin masih memakai domain ini sebagai `data_domain`."""
    target = await domcollection.find_one({"name": name})
    if not target:
        raise HTTPException(status_code=404, detail="Domain tidak ditemukan.")
    # Domain default ('root', 'admin') tidak boleh dihapus (#74).
    if target.get("is_default"):
        raise HTTPException(
            status_code=409,
            detail=f"Domain default '{name}' tidak bisa dihapus.",
        )
    await domcollection.update_one({"name": name}, {"$set": {"is_active": False}})
    return {"message": f"Domain '{name}' dinonaktifkan."}


# Example route to get user data
@app.get("/user/me", response_model=dict, tags=["user"])
async def who_am_i(current_user: dict = Depends(token_verification)):
    if current_user.get("typ") != "user":
        raise HTTPException(status_code=403, detail=random.choice(botnotallowed))

    return {
        "client_id": current_user.get("usr"),
        "group_access": current_user.get("lvl"),
        "data_domain": current_user.get("tim"),
        "is_active": current_user.get("sts"),
        "type": current_user.get("typ"),
    }


# Example route to get user data
@app.get("/sakey/me", response_model=dict, tags=["user"])
async def sakey_info(current_user: dict = Depends(token_verification)):
    if current_user.get("typ") != "sa":
        raise HTTPException(status_code=403, detail=random.choice(hmnnotallowed))

    return {
        "client_id": current_user.get("client_id") or current_user.get("cln"),
        "group_access": current_user.get("lvl"),
        "data_domain": current_user.get("tim"),
        "is_active": current_user.get("sts"),
        "type": current_user.get("typ"),
    }


# # # ======================= Data Contract
# # # ======================= Bagian ini untuk kebutuhan menampilkan Data Contract tanpa filter
@app.get("/datacontract/gencn", tags=["datacontract"])
async def generate_contract_number(current_user: dict = Depends(token_verification)):
    # # checking access level
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    user_uname = current_user["usr"]
    await access_verification(user_level, user_status, grplvlall)
    # # checking access level

    code = cn_generator()

    return {
        "contract_number": code,
        "generated_by": user_uname,
        "generated_at": datetime.now(),
    }


@app.post("/datacontract/add", tags=["datacontract"])
async def insert_datacontract(
    data: All, current_user: dict = Depends(token_verification)
):
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvlall)

    # Write-time spec enforcement (#103): Pydantic Metadata Optional agar
    # read path lenient untuk kontrak legacy, tapi write tetap strict.
    if not data.metadata.effective_date or not data.metadata.expiry_date:
        raise HTTPException(
            status_code=422,
            detail="metadata.effective_date dan metadata.expiry_date wajib diisi (#103).",
        )
    # #102 PR-B: spec-YES metadata.description (purpose + usage) wajib. Pydantic
    # tetap Optional supaya read path lenient untuk kontrak legacy; enforcement
    # berlapis di write-path + FE zod (YAML validator menyusul di Phase 3 #102).
    _desc = data.metadata.description
    if not _desc or not (_desc.purpose or "").strip() or not (_desc.usage or "").strip():
        raise HTTPException(
            status_code=422,
            detail="metadata.description.purpose dan metadata.description.usage wajib diisi (#102).",
        )
    # #114 T1.3 — stakeholders[].date_in wajib (spec YES). Cek per entry
    # yang ber-name (skip baris kosong).
    for i, s in enumerate(data.metadata.stakeholders or []):
        if s.name and not s.date_in:
            raise HTTPException(
                status_code=422,
                detail=f"metadata.stakeholders[{i}].date_in wajib diisi (#114).",
            )
        # #102 PR-B: email stakeholder spec-YES → wajib (presence check; format
        # divalidasi FE zod). Skip baris kosong (tanpa name).
        if s.name and not (s.email or "").strip():
            raise HTTPException(
                status_code=422,
                detail=f"metadata.stakeholders[{i}].email wajib diisi (#102).",
            )

    # #102 PR-B slice 3+4: model.logical_type, physical_type & description
    # spec-YES → wajib per kolom ber-name (presence check; FE zod validasi
    # input). Kontrak legacy: backfill via scripts/migrate_backfill_model_description.
    for i, col in enumerate(data.model or []):
        if col.column and (
            not (col.logical_type or "").strip()
            or not (col.physical_type or "").strip()
            or not (col.description or "").strip()
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"model[{i}] (kolom '{col.column}'): logical_type, "
                    "physical_type & description wajib diisi (#102)."
                ),
            )

    _validate_quality_on_failure(data)  # #151
    _validate_model_semantic(data)  # #162
    _warn_consumer_without_stakeholders(data)

    # Write-time spec enforcement (ADR-0007): minimal 1 stakeholder dengan
    # role consumer/producer agar kontrak tidak "yatim" (invisible ke
    # semua role selain admin). Lihat VISIBILITY_STAKEHOLDER_ROLES di atas.
    sh_roles = {s.role for s in (data.metadata.stakeholders or [])}
    if not sh_roles.intersection(VISIBILITY_STAKEHOLDER_ROLES):
        raise HTTPException(
            status_code=422,
            detail=VISIBILITY_STAKEHOLDER_REQ_MSG,
        )

    # #102 PR-B slice 5: SLA spec-YES fields wajib di write-path.
    # Pydantic tetap Optional (read-path lenient); enforcement berlapis
    # di sini + FE zod (#134).
    _sla = data.metadata.sla
    _sla_missing = []
    if _sla is None or _sla.availability_start is None:
        _sla_missing.append("availability_start")
    if _sla is None or _sla.availability_end is None:
        _sla_missing.append("availability_end")
    if _sla is None or not (_sla.availability_unit or "").strip():
        _sla_missing.append("availability_unit")
    if _sla is None or _sla.frequency is None:
        _sla_missing.append("frequency")
    if _sla is None or not (_sla.frequency_unit or "").strip():
        _sla_missing.append("frequency_unit")
    if _sla_missing:
        raise HTTPException(
            status_code=422,
            detail=f"Field SLA wajib diisi: {', '.join(_sla_missing)} (#102).",
        )

    _raise_contract_value_errors(data)  # #184

    payload = data.dict()
    payload["created_by"] = current_user["usr"]
    payload["managers"] = []
    payload["approval_status"] = None
    payload["pending_changes"] = None
    payload["pending_by"] = None
    payload["updated_at"] = utc_now()

    existing = await dccollection.find_one(
        {"contract_number": payload["contract_number"]},
        {"_id": 1},
    )
    if existing:
        raise HTTPException(status_code=409, detail=dc_409)

    try:
        await dccollection.insert_one(payload)
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail=dc_409)

    await _queue_contract_event(
        "contract.created",
        payload.get("contract_number"),
        _contract_metadata_version(payload),
        payload["updated_at"],
    )
    return {"message": "Insert Success"}


@app.put("/datacontract/update", tags=["datacontract"])
async def update_datacontract(
    contract_number: str, data: All, current_user: dict = Depends(token_verification)
):
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    username = current_user["usr"]
    await access_verification(user_level, user_status, grplvlall)

    existing = await dccollection.find_one({"contract_number": contract_number})
    if not existing:
        raise HTTPException(status_code=404, detail=dcnotfound)

    # developer/user: hanya bisa edit kontrak milik sendiri
    if user_level not in grplvladmin:
        is_owner = existing.get("created_by") == username
        is_manager = username in (existing.get("managers") or [])
        if not is_owner and not is_manager:
            raise HTTPException(status_code=403, detail=random.choice(usrnotallowed))

    # Write-time spec enforcement (#103): sama dgn /add.
    if not data.metadata.effective_date or not data.metadata.expiry_date:
        raise HTTPException(
            status_code=422,
            detail="metadata.effective_date dan metadata.expiry_date wajib diisi (#103).",
        )
    # #102 PR-B: spec-YES metadata.description (purpose + usage) wajib. Pydantic
    # tetap Optional supaya read path lenient untuk kontrak legacy; enforcement
    # berlapis di write-path + FE zod (YAML validator menyusul di Phase 3 #102).
    _desc = data.metadata.description
    if not _desc or not (_desc.purpose or "").strip() or not (_desc.usage or "").strip():
        raise HTTPException(
            status_code=422,
            detail="metadata.description.purpose dan metadata.description.usage wajib diisi (#102).",
        )
    # #114 T1.3 — stakeholders[].date_in wajib (spec YES).
    for i, s in enumerate(data.metadata.stakeholders or []):
        if s.name and not s.date_in:
            raise HTTPException(
                status_code=422,
                detail=f"metadata.stakeholders[{i}].date_in wajib diisi (#114).",
            )
        # #102 PR-B: email stakeholder spec-YES → wajib (presence check; format
        # divalidasi FE zod). Skip baris kosong (tanpa name).
        if s.name and not (s.email or "").strip():
            raise HTTPException(
                status_code=422,
                detail=f"metadata.stakeholders[{i}].email wajib diisi (#102).",
            )

    # #102 PR-B slice 3+4: model.logical_type, physical_type & description
    # spec-YES → wajib per kolom ber-name (presence check; FE zod validasi
    # input). Kontrak legacy: backfill via scripts/migrate_backfill_model_description.
    for i, col in enumerate(data.model or []):
        if col.column and (
            not (col.logical_type or "").strip()
            or not (col.physical_type or "").strip()
            or not (col.description or "").strip()
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"model[{i}] (kolom '{col.column}'): logical_type, "
                    "physical_type & description wajib diisi (#102)."
                ),
            )

    _validate_quality_on_failure(data)  # #151
    _validate_model_semantic(data)  # #162
    _warn_consumer_without_stakeholders(data)

    # Write-time spec enforcement (ADR-0007): sama dgn /add — mencegah
    # workaround "create lalu hapus stakeholder via edit".
    sh_roles = {s.role for s in (data.metadata.stakeholders or [])}
    if not sh_roles.intersection(VISIBILITY_STAKEHOLDER_ROLES):
        raise HTTPException(
            status_code=422,
            detail=VISIBILITY_STAKEHOLDER_REQ_MSG,
        )

    # #102 PR-B slice 5: SLA spec-YES wajib — mirrors /add check.
    _sla_u = data.metadata.sla
    _sla_u_missing = []
    if _sla_u is None or _sla_u.availability_start is None:
        _sla_u_missing.append("availability_start")
    if _sla_u is None or _sla_u.availability_end is None:
        _sla_u_missing.append("availability_end")
    if _sla_u is None or not (_sla_u.availability_unit or "").strip():
        _sla_u_missing.append("availability_unit")
    if _sla_u is None or _sla_u.frequency is None:
        _sla_u_missing.append("frequency")
    if _sla_u is None or not (_sla_u.frequency_unit or "").strip():
        _sla_u_missing.append("frequency_unit")
    if _sla_u_missing:
        raise HTTPException(
            status_code=422,
            detail=f"Field SLA wajib diisi: {', '.join(_sla_u_missing)} (#102).",
        )

    # Toleransi #114: peran lama hanya diterima bila sudah tersimpan.
    _raise_contract_value_errors(
        data,
        tolerated_roles=_existing_legacy_stakeholder_roles(existing),
    )  # #184

    payload = data.dict()
    payload.pop("contract_number", None)
    # #170: field milik server — body update tidak boleh menimpanya (klien
    # tidak mengirimnya, jadi tanpa ini semua ter-set null).
    for key in ("created_by", "approval_status", "pending_changes", "pending_by"):
        payload.pop(key, None)
    if "managers" not in data.model_fields_set:
        payload.pop("managers", None)

    if user_level in grplvladmin:
        # admin/root: langsung terapkan perubahan
        payload["updated_at"] = utc_now()
        await dccollection.update_one(
            {"contract_number": contract_number},
            {"$set": payload}
        )
        await _queue_contract_event(
            "contract.updated",
            contract_number,
            _contract_metadata_version(payload),
            payload["updated_at"],
        )
        return {"message": "Update Success"}
    else:
        # developer/user: simpan sebagai pending + buat approval record
        # ADR-0004: approver diturunkan per peran (steward + producer + consumer)
        # Sumber payload dipakai supaya stakeholder yang baru ditambahkan langsung
        # ikut menjadi approver — bukan dari `existing` yang masih state lama.
        contract_for_derivation = {"metadata": payload.get("metadata") or {}}
        approvers_by_role, fallback_roles = await derive_approvers_by_role(
            contract_for_derivation
        )
        approvers = sorted({u for users in approvers_by_role.values() for u in users})

        from nanoid import generate
        approval_id = generate(size=16)

        approval_doc = {
            "approval_id": approval_id,
            "contract_number": contract_number,
            "requested_by": username,
            "proposed_changes": payload,
            "approvers": approvers,
            "approvers_by_role": approvers_by_role,
            "fallback_roles": fallback_roles,
            "votes": [],
            "status": "pending",
            "created_at": datetime.now().isoformat(),
            "resolved_at": None,
        }
        await aprcollection.insert_one(approval_doc)

        await dccollection.update_one(
            {"contract_number": contract_number},
            {"$set": {
                "approval_status": "pending",
                "pending_changes": payload,
                "pending_by": username,
                "approval_id": approval_id,
            }}
        )
        return {
            "message": "Perubahan diajukan dan menunggu persetujuan pengelola kontrak.",
            "approval_id": approval_id,
            "approvers": approvers,
        }


@app.get("/datacontract/lists", tags=["datacontract"])
async def get_datacontract(current_user: dict = Depends(token_verification)):
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    username = current_user["usr"]
    await access_verification(user_level, user_status, grplvlall)

    if user_level in grplvladmin:
        # admin/root: lihat semua kontrak
        docs = await dccollection.find({}, {"_id": 0}).to_list(None)
    else:
        # developer/user: hanya kontrak yang dibuat atau ditugaskan
        docs = await dccollection.find(
            {"$or": [{"created_by": username}, {"managers": username}]},
            {"_id": 0}
        ).to_list(None)

    # Read path lenient: kontrak legacy bisa missing field yang sekarang
    # mandatory di spec (mis. effective_date #103, bool flags #102). Pydantic
    # re-validate di sini akan 500 untuk satu doc rusak → seluruh list gagal.
    # Cukup return raw dicts; FE handle missing field dengan ??.
    return docs or []


@app.get("/datacontract/{contract_number}/export", tags=["datacontract"])
async def export_datacontract(
    contract_number: str,
    format: str = "odcs",
    current_user: dict = Depends(token_verification),
):
    """Export satu kontrak ke format interop (#101, digeneralisasi #154).

    Format tersedia dari registry converter add-on — lihat GET /converters.
    Akses identik dengan GET /datacontract/filter?contract_number= (scope penuh
    consumer/producer). Mengembalikan file sebagai attachment.
    """
    conv = converter_registry.get_converter(format)
    if conv is None or not conv.can_export:
        raise HTTPException(
            status_code=400,
            detail="Format tidak didukung. Format export tersedia: "
                   + ", ".join(f for f in converter_registry.available_formats()
                               if converter_registry.get_converter(f).can_export),
        )
    await access_verification_filter(
        current_user.get("usr"),
        current_user.get("lvl"),
        current_user.get("sts"),
        grplvlall,
        current_user.get("tim"),
        current_user.get("cln"),
        contract_number,
    )
    doc = await dccollection.find_one({"contract_number": contract_number}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Kontrak tidak ditemukan.")
    exported = conv.export_fn(doc)
    return Response(
        content=exported,
        media_type=conv.media_type,
        headers={
            "Content-Disposition":
                f'attachment; filename="{contract_number}.{conv.file_extension}"'
        },
    )


@app.get("/datacontract/mine", tags=["datacontract"])
async def get_my_contracts(current_user: dict = Depends(token_verification)):
    """Kontrak yang dibuat atau ditugaskan kepada user yang sedang login."""
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    username = current_user["usr"]
    await access_verification(user_level, user_status, grplvlall)

    docs = await dccollection.find(
        {"$or": [{"created_by": username}, {"managers": username}]},
        {"_id": 0}
    ).to_list(None)

    # Lihat catatan di /datacontract/lists — read path lenient.
    return docs or []


@app.get("/datacontract/metadata", tags=["datacontract"])
async def get_datacontract_metadata(current_user: dict = Depends(token_verification)):
    # # checking access level
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvladmin)
    # # checking access level

    dclist = await display_metadata()

    return dclist


@app.get("/datacontract/model", tags=["datacontract"])
async def get_datacontract_model(current_user: dict = Depends(token_verification)):
    # # checking access level
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvladmin)
    # # checking access level

    dclist = await display_model()

    return dclist


@app.get("/datacontract/ports", tags=["datacontract"])
async def get_datacontract_ports(current_user: dict = Depends(token_verification)):
    # # checking access level
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvladmin)
    # # checking access level

    dclist = await display_ports()

    return dclist


@app.get("/datacontract/examples", tags=["datacontract"])
async def get_datacontract_examples(current_user: dict = Depends(token_verification)):
    # # checking access level
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvladmin)
    # # checking access level

    dclist = await display_examples()

    return dclist


# # # ======================= Data Contract filtered
# # # ======================= Bagian ini untuk kebutuhan menampilkan Data Contract berdasarkan filter contract_number
@app.get("/datacontract/filter", tags=["datacontract_filtered"])
async def get_datacontract_filter(
    contract_number: str = None, current_user: dict = Depends(token_verification)
):
    user_client = current_user.get("cln")
    user_uname = current_user.get("usr")
    user_level = current_user.get("lvl")
    user_status = current_user.get("sts")
    user_team = current_user.get("tim")

    if contract_number:
        # Specific contract — full access check including consumer validation
        await access_verification_filter(
            user_uname, user_level, user_status, grplvlall,
            user_team, user_client, contract_number,
        )
        dcfilter = await display_all(contract_number)
        return dcfilter
    else:
        # List mode — return all contracts accessible to this user
        await access_verification(user_level, user_status, grplvlall)
        if user_level in grplvladmin:
            dcfilter = await display_all()
        else:
            # ADR-0007: scope derive dari stakeholders (consumer/producer),
            # fallback ke metadata.consumer[] untuk kontrak legacy.
            all_contracts = await dccollection.find().to_list(None)
            accessible = []
            for c in all_contracts:
                scope = await derive_team_scope(c)
                if user_team in scope:
                    accessible.append(c)
            if not accessible:
                return []
            from app.model.all import All as AllModel
            dcfilter = [AllModel(**c) for c in accessible]
        return dcfilter


@app.get("/datacontract/metadata/filter", tags=["datacontract_filtered"])
async def get_datacontract_metadata_filter(
    contract_number: str = None, current_user: dict = Depends(token_verification)
):
    # # checking access level
    user_client = current_user.get("cln")
    user_uname = current_user.get("usr")
    user_level = current_user.get("lvl")
    user_status = current_user.get("sts")
    user_team = current_user.get("tim")
    await access_verification_filter(
        user_uname,
        user_level,
        user_status,
        grplvlall,
        user_team,
        user_client,
        contract_number,
    )
    # # checking access level

    dcfilter = await display_metadata(contract_number)

    return dcfilter


@app.get("/datacontract/model/filter", tags=["datacontract_filtered"])
async def get_datacontract_model_filter(
    contract_number: str = None, current_user: dict = Depends(token_verification)
):
    # # checking access level
    user_client = current_user.get("cln")
    user_uname = current_user.get("usr")
    user_level = current_user.get("lvl")
    user_status = current_user.get("sts")
    user_team = current_user.get("tim")
    await access_verification_filter(
        user_uname,
        user_level,
        user_status,
        grplvlall,
        user_team,
        user_client,
        contract_number,
    )
    # # checking access level

    dcfilter = await display_model(contract_number)

    return dcfilter


@app.get("/datacontract/ports/filter", tags=["datacontract_filtered"])
async def get_datacontract_ports_filter(
    contract_number: str = None, current_user: dict = Depends(token_verification)
):
    # # checking access level
    user_client = current_user.get("cln")
    user_uname = current_user.get("usr")
    user_level = current_user.get("lvl")
    user_status = current_user.get("sts")
    user_team = current_user.get("tim")
    await access_verification_filter(
        user_uname,
        user_level,
        user_status,
        grplvlall,
        user_team,
        user_client,
        contract_number,
    )
    # # checking access level

    dcfilter = await display_ports(contract_number)

    return dcfilter


@app.get("/datacontract/examples/filter", tags=["datacontract_filtered"])
async def get_datacontract_examples_filter(
    contract_number: str = None, current_user: dict = Depends(token_verification)
):
    # # checking access level
    user_client = current_user.get("cln")
    user_uname = current_user.get("usr")
    user_level = current_user.get("lvl")
    user_status = current_user.get("sts")
    user_team = current_user.get("tim")
    await access_verification_filter(
        user_uname,
        user_level,
        user_status,
        grplvlall,
        user_team,
        user_client,
        contract_number,
    )
    # # checking access level

    dcfilter = await display_examples(contract_number)

    return dcfilter


@app.get("/datacontract/dbtschema/filter", tags=["datacontract_filtered"])
async def get_datacontract_dbtschema_filter(
    contract_number: str = None, current_user: dict = Depends(token_verification)
):
    # # checking access level
    user_client = current_user.get("cln")
    user_uname = current_user.get("usr")
    user_level = current_user.get("lvl")
    user_status = current_user.get("sts")
    user_team = current_user.get("tim")
    await access_verification_filter(
        user_uname,
        user_level,
        user_status,
        grplvlall,
        user_team,
        user_client,
        contract_number,
    )
    # # checking access level

    dcfilter = await display_dbtschema(contract_number)

    return dcfilter


# # # ======================= Rule Catalog
# # # ======================= Bagian ini untuk manajemen katalog aturan kualitas

@app.post("/catalog/seed", tags=["catalog"], include_in_schema=False)
async def seed_builtin_rules(sync_missing: bool = False, user=Depends(require_root)):
    """Isi katalog dengan modul bawaan. Hanya bisa dipanggil oleh root.

    #150: `?sync_missing=true` menambahkan modul builtin yang belum ada di
    katalog (instalasi lama tidak pernah menerima builtin baru karena seed
    hanya jalan saat koleksi kosong). Idempoten; modul yang sudah ada —
    builtin maupun custom — tidak pernah disentuh/di-overwrite.
    """
    catalog_rules = load_catalog_rules_addon()
    if sync_missing:
        existing_codes = await catalogcollection.distinct("code")
        missing = [r for r in catalog_rules if r["code"] not in existing_codes]
        if missing:
            await catalogcollection.insert_many(missing)
        return {"message": f"{len(missing)} modul bawaan baru ditambahkan.",
                "added": [r["code"] for r in missing]}
    existing = await catalogcollection.count_documents({})
    if existing > 0:
        raise HTTPException(status_code=409, detail="Katalog sudah memiliki data.")
    await catalogcollection.insert_many(catalog_rules)
    return {"message": f"{len(catalog_rules)} modul bawaan berhasil ditambahkan."}


@app.get("/catalog/rules", tags=["catalog"])
async def get_all_rules(user=Depends(require_any)):
    """
    Ambil semua modul aturan kualitas.
    Semua role bisa mengakses (read-only untuk developer & user).
    """
    cursor = catalogcollection.find({}, {"_id": 0})
    rules = await cursor.to_list(length=200)
    return rules


@app.get("/catalog/rules/{code}", tags=["catalog"])
async def get_rule_by_code(code: str, user=Depends(require_any)):
    """Ambil detail satu modul berdasarkan code."""
    rule = await catalogcollection.find_one({"code": code}, {"_id": 0})
    if not rule:
        raise HTTPException(status_code=404, detail=f"Modul '{code}' tidak ditemukan.")
    return rule


@app.post("/catalog/rules", tags=["catalog"], status_code=201)
async def create_rule(payload: RuleCatalogCreate, user=Depends(require_any)):
    """
    Tambah modul aturan baru ke katalog.

    - Admin/root → langsung disimpan ke katalog.
    - User/developer → masuk approval workflow, menunggu persetujuan
      steward (admin/root) sebelum benar-benar tersimpan (issue #69).

    Code unik diperiksa di kedua jalur untuk mencegah konflik nama saat
    submit (tetap mungkin terjadi race condition di antara submit & approve;
    bila konflik baru terlihat saat apply, vote handler menolak).
    """
    username = user["usr"]
    user_level = user["lvl"]

    existing = await catalogcollection.find_one({"code": payload.code})
    if existing:
        raise HTTPException(status_code=409, detail=f"Modul dengan code '{payload.code}' sudah ada.")

    doc = payload.model_dump()
    doc["is_builtin"] = False
    doc["is_active"] = True

    # Admin/root: commit langsung — perilaku lama.
    if user_level in grplvladmin:
        await catalogcollection.insert_one(doc)
        created = await catalogcollection.find_one({"code": payload.code}, {"_id": 0})
        return created

    # User/developer: jalur approval. Cegah duplikasi pengajuan aktif
    # untuk code yang sama supaya tidak ada dua approval saling overwrite
    # di saat di-apply.
    pending_dup = await aprcollection.find_one({
        "type": "rule_catalog_create",
        "target_id": payload.code,
        "status": "pending",
    })
    if pending_dup:
        raise HTTPException(
            status_code=409,
            detail=f"Pengajuan modul '{payload.code}' sudah ada dan menunggu persetujuan.",
        )

    approvers_by_role, fallback_roles = await derive_catalog_approvers()
    approvers = sorted({u for users in approvers_by_role.values() for u in users})
    if not approvers:
        # Tidak ada steward aktif → tidak ada yang bisa menyetujui.
        raise HTTPException(
            status_code=503,
            detail="Tidak ada steward (admin/root) aktif untuk menyetujui pengajuan. "
                   "Hubungi administrator sistem.",
        )

    from nanoid import generate
    approval_id = generate(size=16)

    approval_doc = {
        "approval_id":       approval_id,
        "type":              "rule_catalog_create",
        "target_id":         payload.code,
        "requested_by":      username,
        "proposed_changes":  doc,
        "approvers":         approvers,
        "approvers_by_role": approvers_by_role,
        "fallback_roles":    fallback_roles,
        "votes":             [],
        "status":            "pending",
        "created_at":        datetime.now().isoformat(),
        "resolved_at":       None,
    }
    await aprcollection.insert_one(approval_doc)

    return {
        "message":     "Modul aturan diajukan dan menunggu persetujuan steward.",
        "approval_id": approval_id,
        "approvers":   approvers,
        "rule_code":   payload.code,
        "status":      "pending",
    }


@app.patch("/catalog/rules/{code}", tags=["catalog"])
async def update_rule(code: str, payload: RuleCatalogUpdate, user=Depends(require_admin)):
    """
    Update modul kustom. Modul bawaan (is_builtin=True) tidak bisa diubah.
    Hanya root dan admin.
    """
    rule = await catalogcollection.find_one({"code": code})
    if not rule:
        raise HTTPException(status_code=404, detail=f"Modul '{code}' tidak ditemukan.")
    if rule.get("is_builtin"):
        raise HTTPException(status_code=403, detail="Modul bawaan tidak bisa diubah.")

    update_data = {k: v for k, v in payload.model_dump().items() if v is not None}
    await catalogcollection.update_one({"code": code}, {"$set": update_data})
    updated = await catalogcollection.find_one({"code": code}, {"_id": 0})
    return updated


@app.delete("/catalog/rules/{code}", tags=["catalog"])
async def delete_rule(code: str, user=Depends(require_admin)):
    """
    Hapus modul kustom. Modul bawaan tidak bisa dihapus.
    Hanya root dan admin.
    """
    rule = await catalogcollection.find_one({"code": code})
    if not rule:
        raise HTTPException(status_code=404, detail=f"Modul '{code}' tidak ditemukan.")
    if rule.get("is_builtin"):
        raise HTTPException(status_code=403, detail="Modul bawaan tidak bisa dihapus.")

    await catalogcollection.delete_one({"code": code})
    return {"message": f"Modul '{code}' berhasil dihapus."}


# # # ======================= YAML Import & Validation
# # # ======================= Bagian ini untuk validasi dan import file YAML

YAML_MAX_BYTES = 512 * 1024
YAML_MAX_NODES = 50_000
YAML_MAX_TEXT_CHARS = 2_000_000
YAML_MAX_DEPTH = 50
YAML_INT_MIN = -(2 ** 63)
YAML_INT_MAX = 2 ** 63 - 1


class _YamlFileInvalid(Exception):
    """YAML tidak dapat dibaca/diproses — bukan error server."""

    def __init__(self, message: str, line: int | None = None):
        super().__init__(message)
        self.message = message
        self.line = line


class _YamlStructureInvalid(Exception):
    """Struktur dokumen (setelah konversi) tidak sesuai bentuk kontrak."""

    def __init__(self, errors: list[dict]):
        super().__init__("struktur tidak valid")
        self.errors = errors


def _yaml_text_ok(value) -> bool:
    """True hanya bila nilai berupa string tidak kosong."""
    return isinstance(value, str) and bool(value.strip())


def _normalize_yaml_dates(value):
    """Ubah tanggal YAML (date/datetime) menjadi string ISO secara rekursif.

    Siklus sudah ditolak oleh `_validate_yaml_tree`, jadi semua kemunculan
    alias ikut dinormalisasi (tanpa `seen`).
    """
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _normalize_yaml_dates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_yaml_dates(v) for v in value]
    return value


def _validate_yaml_tree(data) -> None:
    """Periksa batas & nilai hasil parsing YAML secara iteratif.

    Termasuk pengulangan alias: jumlah simpul, total karakter teks, kedalaman
    bersarang, jenis kunci, rentang bilangan bulat 64-bit, dan tipe nilai.
    Melempar `_YamlFileInvalid` bila ada yang tidak dapat disimpan/diproses.
    """
    stack = [(data, 1)]
    nodes = 0
    chars = 0
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if nodes > YAML_MAX_NODES:
            raise _YamlFileInvalid(
                "Dokumen YAML memakai alias berlebihan sehingga terlalu besar untuk diproses."
            )
        if isinstance(node, str):
            chars += len(node)
            if chars > YAML_MAX_TEXT_CHARS:
                raise _YamlFileInvalid(
                    "Total teks dalam dokumen YAML terlalu besar untuk diproses "
                    f"(maksimal {YAML_MAX_TEXT_CHARS:,} karakter).".replace(",", ".")
                )
            continue
        if node is None or isinstance(node, (bool, float)):
            continue
        if isinstance(node, int):
            if node < YAML_INT_MIN or node > YAML_INT_MAX:
                raise _YamlFileInvalid(
                    "Dokumen YAML berisi bilangan bulat di luar rentang 64-bit bertanda."
                )
            continue
        if isinstance(node, (datetime, date)):
            continue
        if isinstance(node, dict):
            if depth > YAML_MAX_DEPTH:
                raise _YamlFileInvalid(
                    f"Struktur YAML terlalu dalam (maksimal {YAML_MAX_DEPTH} tingkat)."
                )
            for key, val in node.items():
                if not isinstance(key, str):
                    raise _YamlFileInvalid("Kunci mapping YAML harus berupa teks/string.")
                if "\x00" in key:
                    raise _YamlFileInvalid(
                        "Kunci mapping YAML tidak boleh mengandung karakter NUL."
                    )
                stack.append((key, depth + 1))
                stack.append((val, depth + 1))
            continue
        if isinstance(node, list):
            if depth > YAML_MAX_DEPTH:
                raise _YamlFileInvalid(
                    f"Struktur YAML terlalu dalam (maksimal {YAML_MAX_DEPTH} tingkat)."
                )
            for item in node:
                stack.append((item, depth + 1))
            continue
        raise _YamlFileInvalid(
            "Dokumen YAML memuat tipe nilai yang tidak didukung."
        )


def _parse_yaml_content(content: bytes):
    """Parse YAML di threadpool: loader aman, batas nilai, normalisasi tanggal."""
    data = yaml.load(content, Loader=_YamlSafeLoader)
    _validate_yaml_tree(data)
    return _normalize_yaml_dates(data)


async def _read_yaml_upload(file: UploadFile):
    """Satu jalur baca file YAML untuk validate-yaml & import-yaml."""
    content = await file.read(YAML_MAX_BYTES + 1)
    if len(content) > YAML_MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail="File YAML terlalu besar. Ukuran maksimal 512 KB.",
        )
    try:
        return await run_in_threadpool(_parse_yaml_content, content)
    except _YamlFileInvalid:
        raise
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        raise _YamlFileInvalid(str(e), line=mark.line + 1 if mark else None)
    except (RecursionError, ValueError, UnicodeError) as e:
        raise _YamlFileInvalid(str(e) or "Struktur YAML terlalu dalam atau tidak valid.")


def _yaml_structure_errors(data) -> list[dict]:
    """Periksa bentuk struktur sebelum validasi isi. Kembalikan daftar error."""
    errors = []
    if not isinstance(data, dict):
        return [{"field": "root", "message": "File YAML harus berupa objek/mapping di level teratas."}]

    if "metadata" in data:
        meta = data["metadata"]
        if not isinstance(meta, dict):
            errors.append({"field": "metadata", "message": "Field 'metadata' harus berupa objek/mapping."})
        else:
            # null pada field opsional diperlakukan sama dengan tidak ada.
            for field in ("description", "sla"):
                if field in meta and meta[field] is not None and not isinstance(meta[field], dict):
                    errors.append({
                        "field": f"metadata.{field}",
                        "message": f"Field 'metadata.{field}' harus berupa objek/mapping.",
                    })
            for field in ("stakeholders", "quality", "consumer"):
                if field in meta and meta[field] is not None:
                    val = meta[field]
                    if not isinstance(val, list):
                        errors.append({
                            "field": f"metadata.{field}",
                            "message": f"Field 'metadata.{field}' harus berupa daftar/list.",
                        })
                    else:
                        for i, item in enumerate(val):
                            if not isinstance(item, dict):
                                errors.append({
                                    "field": f"metadata.{field}[{i}]",
                                    "message": f"Item metadata.{field}[{i}] harus berupa objek/mapping.",
                                })

    if "model" in data:
        model = data["model"]
        if not isinstance(model, list):
            errors.append({"field": "model", "message": "Field 'model' harus berupa daftar/list."})
        else:
            for i, col in enumerate(model):
                if not isinstance(col, dict):
                    errors.append({
                        "field": f"model[{i}]",
                        "message": f"Item model[{i}] harus berupa objek/mapping.",
                    })
                    continue
                if "quality" in col and col["quality"] is not None:
                    quality = col["quality"]
                    if not isinstance(quality, list):
                        errors.append({
                            "field": f"model[{i}].quality",
                            "message": f"Field 'model[{i}].quality' harus berupa daftar/list.",
                        })
                    else:
                        for j, item in enumerate(quality):
                            if not isinstance(item, dict):
                                errors.append({
                                    "field": f"model[{i}].quality[{j}]",
                                    "message": f"Item model[{i}].quality[{j}] harus berupa objek/mapping.",
                                })
                if "semantic" in col and col["semantic"] is not None and not isinstance(col["semantic"], dict):
                    errors.append({
                        "field": f"model[{i}].semantic",
                        "message": f"Field 'model[{i}].semantic' harus berupa objek/mapping.",
                    })

    if "ports" in data and data["ports"] is not None:
        ports = data["ports"]
        if not isinstance(ports, list):
            errors.append({"field": "ports", "message": "Field 'ports' harus berupa daftar/list."})
        else:
            for i, item in enumerate(ports):
                if not isinstance(item, dict):
                    errors.append({
                        "field": f"ports[{i}]",
                        "message": f"Item ports[{i}] harus berupa objek/mapping.",
                    })

    return errors


def _yaml_convert(data: dict, format: str):
    """Konversi format sumber ke BeeScout; kegagalan input rusak → error struktur."""
    if format == "beescout":
        return data, []
    conv = converter_registry.get_converter(format)
    if conv is None or not conv.can_import:
        raise HTTPException(
            status_code=400,
            detail="Format tidak didukung. Format import tersedia: beescout, "
                   + ", ".join(f for f in converter_registry.available_formats()
                               if converter_registry.get_converter(f).can_import),
        )
    try:
        data, warnings = conv.import_fn(data)
    except HTTPException:
        raise
    except Exception:
        raise _YamlStructureInvalid([{
            "field": "format",
            "message": f"File tidak valid untuk format '{format}': input tidak dapat dikonversi.",
        }])
    if not isinstance(data, dict):
        raise _YamlStructureInvalid([{
            "field": "root",
            "message": "Hasil konversi format harus berupa objek/mapping.",
        }])
    return data, warnings


def _pydantic_errors(exc: ValidationError) -> list[dict]:
    """Format ValidationError Pydantic menjadi daftar {field, message} rapi."""
    errors = []
    for item in exc.errors():
        parts = []
        for loc in item.get("loc", ()):
            if isinstance(loc, int):
                parts.append(f"[{loc}]")
            else:
                parts.append(f".{loc}" if parts else str(loc))
        errors.append({
            "field": "".join(parts) or "root",
            "message": item.get("msg", "Nilai tidak valid."),
        })
    return errors


def _yaml_structure_response(errors: list[dict], warnings: list[dict]):
    return {
        "valid": False,
        "layer": "yaml_structure",
        "errors": errors,
        "warnings": warnings,
        "suggestions": [e["suggestion"] for e in errors if e.get("suggestion")],
    }


# # # ======================= Read API untuk aplikasi luar (#145 / M2) =======================

_CONTRACT_NOT_FOUND = "Kontrak tidak ditemukan."

# Kolom yang benar-benar dipakai GET /contracts. Dokumen rusak (metadata bukan
# dict, dst.) tetap aman karena ekstraksi di Python memeriksa tipe.
_CONTRACT_LIST_PROJECTION = {
    "_id": 0,
    "contract_number": 1,
    "updated_at": 1,
    "metadata.name": 1,
    "metadata.owner": 1,
    "metadata.type": 1,
    "metadata.version": 1,
    "metadata.effective_date": 1,
    "metadata.expiry_date": 1,
    "metadata.sla.effective_date": 1,
    "metadata.sla.expiry_date": 1,
}

_CANONICAL_UPDATED_AT_RE = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z$"
)


def _combine_mongo_filters(*filters):
    parts = [f for f in filters if f]
    if not parts:
        return {}
    if len(parts) == 1:
        return parts[0]
    return {"$and": parts}


async def _contract_visibility_filter(current_user: dict) -> dict:
    """Filter izin yang sama persis untuk daftar dan detail.

    admin/root → semua kontrak. Selain itu: dibuat oleh user, dikelola user,
    atau ada stakeholder consumer/producer yang username-nya milik user aktif
    ber-data_domain sama dengan tim peminta (setara derive_team_scope()).
    """
    if current_user.get("lvl") in grplvladmin:
        return {}

    username = current_user.get("usr")
    clauses = [
        {"created_by": username},
        {"managers": username},
    ]

    team = current_user.get("tim")
    if isinstance(team, str) and team.strip():
        cursor = usrcollection.find(
            {"data_domain": team, "is_active": True},
            {"_id": 0, "username": 1},
        )
        users = await cursor.to_list(None)
        team_usernames = [
            u.get("username")
            for u in (users or [])
            if isinstance(u, dict)
            and isinstance(u.get("username"), str)
            and u.get("username")
        ]
        if team_usernames:
            clauses.append({
                "metadata.stakeholders": {
                    "$elemMatch": {
                        "role": {"$in": ["consumer", "producer"]},
                        "username": {"$in": team_usernames},
                    }
                }
            })
    return {"$or": clauses}


def _updated_since_db_filter(since_norm: str) -> dict:
    """Filter kasar di DB; dokumen kosong/rusak selalu ikut.

    Superset yang aman: nilai >= batas, field bukan string/kosong, atau string
    yang bukan format kanonik (bisa jadi tidak terbaca atau format lain).
    Penyaringan persis dilakukan ulang di Python.
    """
    return {
        "$or": [
            {"updated_at": {"$gte": since_norm}},
            {"updated_at": None},
            {"updated_at": {"$not": {"$type": "string"}}},
            {"updated_at": {"$not": {"$regex": _CANONICAL_UPDATED_AT_RE}}},
        ]
    }


def _updated_since_matches(doc: dict, since_norm: str) -> bool:
    """Kontrak tanpa updated_at yang terbaca selalu lolos (tidak terlewat)."""
    raw = doc.get("updated_at")
    if not isinstance(raw, str) or not raw.strip():
        return True
    parsed = parse_utc(raw)
    if parsed is None:
        return True
    return format_utc(parsed) >= since_norm


def _str_or_none(value):
    return value if isinstance(value, str) else None


def _parse_contract_date(value):
    """Tanggal (YYYY-MM-DD) atau datetime ISO → date; None bila tidak terbaca."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) < 10:
        return None
    try:
        day = date.fromisoformat(text[:10])
        if len(text) > 10:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
        return day
    except ValueError:
        return None


def _is_empty_date(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _contract_period_dates(meta: dict):
    """effective_date & expiry_date; fallback ke metadata.sla bila top-level kosong."""
    sla = meta.get("sla") if isinstance(meta.get("sla"), dict) else {}
    effective_raw = meta.get("effective_date")
    if _is_empty_date(effective_raw):
        effective_raw = sla.get("effective_date")
    expiry_raw = meta.get("expiry_date")
    if _is_empty_date(expiry_raw):
        expiry_raw = sla.get("expiry_date")
    return _parse_contract_date(effective_raw), _parse_contract_date(expiry_raw)


def _contract_status(meta: dict, today: date) -> str:
    effective, expiry = _contract_period_dates(meta)
    if effective is not None and effective > today:
        return "upcoming"
    if expiry is not None and expiry < today:
        return "expired"
    return "active"


def _contract_summary(doc: dict, today: date) -> dict:
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    owner = _str_or_none(meta.get("owner"))
    updated_at = _str_or_none(doc.get("updated_at"))
    if updated_at is not None and not updated_at.strip():
        updated_at = None
    return {
        "id": doc.get("contract_number"),
        "name": _str_or_none(meta.get("name")),
        "owner": owner,
        "domain": owner,
        "type": _str_or_none(meta.get("type")),
        "version": _str_or_none(meta.get("version")),
        "status": _contract_status(meta, today),
        "updatedAt": updated_at,
    }


@app.get("/contracts", tags=["contracts"])
async def list_contracts(
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    domain: Optional[str] = Query(None),
    status: Optional[Literal["upcoming", "active", "expired"]] = Query(None),
    updatedSince: Optional[str] = Query(None),
    current_user: dict = Depends(token_verification),
):
    """Daftar ringkas kontrak yang terlihat oleh pemanggil (#145)."""
    await access_verification(
        current_user["lvl"], current_user["sts"], grplvlall
    )

    since_norm = None
    if updatedSince is not None:
        parsed_since = parse_utc(updatedSince)
        if parsed_since is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Parameter updatedSince tidak valid: '{updatedSince}' "
                    "bukan tanggal atau tanggal-waktu ISO-8601."
                ),
            )
        since_norm = format_utc(parsed_since)

    visibility = await _contract_visibility_filter(current_user)
    query = _combine_mongo_filters(
        visibility,
        _updated_since_db_filter(since_norm) if since_norm else None,
    )
    docs = await dccollection.find(query, _CONTRACT_LIST_PROJECTION).to_list(None)

    domain_norm = domain.strip().casefold() if domain is not None else None
    today = datetime.now(timezone.utc).date()

    items = []
    for doc in docs or []:
        if not isinstance(doc, dict):
            continue
        contract_number = doc.get("contract_number")
        if not isinstance(contract_number, str) or not contract_number.strip():
            continue
        if since_norm and not _updated_since_matches(doc, since_norm):
            continue
        meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
        if domain_norm is not None:
            owner = _str_or_none(meta.get("owner"))
            if owner is None or owner.strip().casefold() != domain_norm:
                continue
        summary = _contract_summary(doc, today)
        if status is not None and summary["status"] != status:
            continue
        items.append(summary)

    items.sort(key=lambda item: item["id"])
    total = len(items)
    start = (page - 1) * limit
    return {
        "items": items[start:start + limit],
        "total": total,
        "page": page,
        "limit": limit,
    }


@app.get("/contracts/{contract_id:path}", tags=["contracts"])
async def get_contract_detail(
    contract_id: str,
    current_user: dict = Depends(token_verification),
):
    """Satu kontrak sebagai dokumen ODCS utuh (#145)."""
    await access_verification(
        current_user["lvl"], current_user["sts"], grplvlall
    )

    visibility = await _contract_visibility_filter(current_user)
    query = _combine_mongo_filters(visibility, {"contract_number": contract_id})
    doc = await dccollection.find_one(
        query, {"_id": 0, "pending_changes": 0}
    )
    if not doc:
        raise HTTPException(status_code=404, detail=_CONTRACT_NOT_FOUND)

    doc = dict(doc)
    doc.pop("pending_changes", None)
    try:
        return beescout_to_odcs_dict(doc)
    except Exception:
        raise HTTPException(
            status_code=422,
            detail=(
                "Kontrak tidak dapat ditampilkan karena datanya rusak atau "
                "tidak dapat dikonversi ke ODCS."
            ),
        )


@app.post("/token/verify", tags=["integration"])
async def verify_user_token(
    payload: TokenVerifyRequest,
    current_user: dict = Depends(require_users_verify),
):
    """Verifikasi token user untuk aplikasi luar (#146).

    Hanya token yang ditandatangani secret & algoritma token user yang sah.
    Semua kegagalan dijawab `{"active": false}` tanpa rincian sebab.
    """
    token = payload.token
    if token.startswith("Bearer "):
        token = token[len("Bearer "):]
    headers = {"Cache-Control": "no-store"}
    inactive = JSONResponse(content={"active": False}, headers=headers)

    try:
        decoded = jwt.decode(
            token,
            tkn_secret,
            algorithms=[tkn_alg],
            options={"require": ["exp"]},
        )
    except jwt.PyJWTError:
        return inactive
    if decoded.get("typ") != "user":
        return inactive
    username = decoded.get("usr")
    if not isinstance(username, str) or not username:
        return inactive

    user = await find_active_user(username)
    if not user:
        return inactive

    body = {
        "active": True,
        "username": user.get("username"),
        "name": user.get("name"),
        "role": user.get("group_access"),
        "domain": user.get("data_domain"),
    }
    email = user.get("email")
    if isinstance(email, str) and email.strip():
        body["email"] = email
    return JSONResponse(content=body, headers=headers)


@app.get("/converters", tags=["contracts"])
async def list_converters(user=Depends(require_any)):
    """Daftar converter format eksternal yang tersedia (#154).

    Tiap entri: format_id (dipakai di query param `format=`), label,
    file_extension, can_export, can_import. Format native `beescout`
    tidak ikut terdaftar — ia bukan converter (tanpa konversi).
    """
    return [conv.describe()
            for _, conv in sorted(converter_registry.all_converters().items())]


@app.post("/contracts/validate-yaml", tags=["contracts"])
async def validate_yaml_import(
    file: UploadFile = File(...),
    format: str = "beescout",
    user=Depends(require_admin),
):
    """
    Validasi file YAML data contract sebelum diimport.
    Hanya root dan admin.

    `format=<id>` (#100, digeneralisasi #154): YAML dikonversi <format>→BeeScout
    dulu via converter registry, lalu divalidasi dengan aturan yang sama.
    Warning konversi (field di-drop / default) digabung ke `warnings` response.
    `format=beescout` (default) = tanpa konversi.
    """
    # ── Layer 1: YAML syntax
    try:
        data = await _read_yaml_upload(file)
    except _YamlFileInvalid as e:
        err = {"message": e.message}
        if e.line is not None:
            err["line"] = e.line
        return {
            "valid": False,
            "layer": "yaml_syntax",
            "errors": [err],
            "suggestions": ["Periksa indentasi YAML — gunakan spasi, bukan tab.",
                            "Pastikan setiap key diikuti tanda titik dua dan spasi: 'key: value'"],
        }

    if not isinstance(data, dict):
        return {"valid": False, "layer": "yaml_syntax",
                "errors": [{"message": "File YAML harus berupa objek/mapping di level teratas."}],
                "suggestions": []}

    # #100/#154: konversi <format> → BeeScout sebelum validasi. Sisanya jalur sama.
    try:
        data, convert_warnings = _yaml_convert(data, format)
    except _YamlStructureInvalid as e:
        return _yaml_structure_response(e.errors, [])

    warnings = [{"field": "format", "message": w} for w in convert_warnings]
    structure_errors = _yaml_structure_errors(data)
    if structure_errors:
        return _yaml_structure_response(structure_errors, warnings)

    # ── Layer 2: BeeScout schema (lihat data-contract/docs/README.md;
    #           komparasi vs ODCS di data-contract/docs/comparison-odcs.md).
    errors = []

    for field in ["standard_version", "metadata"]:
        if field not in data:
            errors.append({"field": field, "message": f"Field wajib '{field}' tidak ditemukan."})

    metadata = data.get("metadata", {})
    if isinstance(metadata, dict):
        for mf in ["name", "owner", "version", "type"]:
            if not metadata.get(mf):
                errors.append({"field": f"metadata.{mf}",
                                "message": f"Field wajib 'metadata.{mf}' tidak ditemukan atau kosong."})

        # Lifecycle kontrak (#103, standard_version 0.5.0). Terima legacy
        # `metadata.sla.effective_date` / `metadata.sla.end_of_contract`
        # sebagai pengganti — Pydantic compat shim akan auto-promote.
        sla_for_period = metadata.get("sla") or {}
        if not metadata.get("effective_date") and not sla_for_period.get("effective_date"):
            errors.append({
                "field": "metadata.effective_date",
                "message": "Field wajib 'metadata.effective_date' tidak ditemukan atau kosong.",
                "suggestion": "Isi tanggal mulai berlakunya kontrak (ISO-8601, contoh: 2026-01-01).",
            })
        if not metadata.get("expiry_date") and not sla_for_period.get("end_of_contract"):
            errors.append({
                "field": "metadata.expiry_date",
                "message": "Field wajib 'metadata.expiry_date' tidak ditemukan atau kosong.",
                "suggestion": "Isi tanggal berakhirnya kontrak (ISO-8601, contoh: 2027-12-31).",
            })

        if not data.get("contract_number"):
            warnings.append({"field": "contract_number",
                             "message": "contract_number tidak ada — akan digenerate otomatis oleh sistem."})

        # #102 Phase 3: description.purpose + usage wajib (mirrors write-path #102 PR-B slice 1).
        _desc = metadata.get("description") or {}
        if not _yaml_text_ok(_desc.get("purpose")):
            errors.append({
                "field": "metadata.description.purpose",
                "message": "Field wajib 'metadata.description.purpose' tidak ditemukan atau kosong.",
                "suggestion": "Isi tujuan/konteks kontrak (mis. 'Untuk analisis penjualan bulanan tim sales').",
            })
        if not _yaml_text_ok(_desc.get("usage")):
            errors.append({
                "field": "metadata.description.usage",
                "message": "Field wajib 'metadata.description.usage' tidak ditemukan atau kosong.",
                "suggestion": "Isi mode penggunaan: 'private' atau 'public'.",
            })

        # Strict ke BeeScout spec (data-contract/docs/README.md line 94):
        # enum closed 4 nilai. role = fungsi terhadap kontrak (bukan job
        # title user). 1 user dengan job title sama bisa beda role di
        # kontrak berbeda. Lihat docs/glossary.md.
        valid_roles = {"owner", "producer", "consumer", "reviewer"}
        for i, s in enumerate(metadata.get("stakeholders") or []):
            if s.get("role") and s["role"] not in valid_roles:
                errors.append({
                    "field": f"metadata.stakeholders[{i}].role",
                    "message": f"Nilai role '{s['role']}' tidak valid.",
                    "suggestion": f"Ganti dengan salah satu: {', '.join(sorted(valid_roles))}",
                })
            # #114 T1.3 — date_in wajib di spec untuk track kapan stakeholder
            # bergabung. Hanya check entry yang punya name (skip baris kosong).
            if s.get("name") and not s.get("date_in"):
                errors.append({
                    "field": f"metadata.stakeholders[{i}].date_in",
                    "message": "Field wajib 'date_in' tidak ditemukan atau kosong.",
                    "suggestion": "Isi tanggal mulai bergabungnya stakeholder (ISO-8601, contoh: 2024-01-01).",
                })
            # #102 Phase 3: email wajib per stakeholder ber-name (mirrors write-path #102 PR-B slice 2).
            if s.get("name") and not _yaml_text_ok(s.get("email")):
                errors.append({
                    "field": f"metadata.stakeholders[{i}].email",
                    "message": "Field wajib 'email' tidak ditemukan atau kosong.",
                    "suggestion": "Isi alamat email stakeholder.",
                })

        # ADR-0007 / #102 Phase 3: minimal 1 stakeholder consumer/producer
        # agar kontrak tidak yatim (invisible ke semua role selain admin).
        sh_roles_yaml = {(s or {}).get("role") for s in (metadata.get("stakeholders") or [])}
        if not sh_roles_yaml.intersection(VISIBILITY_STAKEHOLDER_ROLES):
            errors.append({
                "field": "metadata.stakeholders",
                "message": (
                    "Minimal 1 stakeholder harus berperan sebagai 'consumer' atau 'producer' "
                    "agar tim terkait dapat melihat kontrak."
                ),
                "suggestion": "Tambahkan entri di metadata.stakeholders dengan role: consumer atau role: producer.",
            })

        sla = metadata.get("sla") or {}
        if "retention" in sla and not isinstance(sla["retention"], int):
            errors.append({
                "field": "metadata.sla.retention",
                "message": f"'retention' harus berupa angka bulat (integer), ditemukan: {type(sla['retention']).__name__}",
                "suggestion": "Ubah nilai retention menjadi angka: retention: 1 (bukan '1 tahun').",
            })
        # #102 PR-B slice 5: SLA spec-YES fields wajib (mirrors write-path #134).
        for _sla_field in ("availability_start", "availability_end", "frequency"):
            if sla.get(_sla_field) is None:
                errors.append({
                    "field": f"metadata.sla.{_sla_field}",
                    "message": f"Field wajib 'metadata.sla.{_sla_field}' tidak ditemukan atau kosong.",
                    "suggestion": f"Isi field {_sla_field} dengan nilai integer.",
                })
        for _sla_unit in ("availability_unit", "frequency_unit"):
            if not _yaml_text_ok(sla.get(_sla_unit)):
                errors.append({
                    "field": f"metadata.sla.{_sla_unit}",
                    "message": f"Field wajib 'metadata.sla.{_sla_unit}' tidak ditemukan atau kosong.",
                    "suggestion": f"Isi field {_sla_unit}: availability_unit: 'h' atau 'd'; frequency_unit: 'm', 'h', atau 'd'.",
                })

        # #150: satu sumber kebenaran — enum dimensi di model/rule_catalog.py
        valid_dims = set(get_args(DIMENSION_TYPES))
        for i, q in enumerate(metadata.get("quality") or []):
            if q.get("dimension") and q["dimension"] not in valid_dims:
                errors.append({
                    "field": f"metadata.quality[{i}].dimension",
                    "message": f"Dimensi '{q['dimension']}' tidak valid.",
                    "suggestion": f"Gunakan salah satu: {', '.join(sorted(valid_dims))}",
                })
            # #151: on_failure level dataset — skip tidak bermakna di sini.
            if q.get("on_failure") and q["on_failure"] not in ON_FAILURE_DATASET:
                errors.append({
                    "field": f"metadata.quality[{i}].on_failure",
                    "message": f"on_failure '{q['on_failure']}' tidak valid untuk rule dataset.",
                    "suggestion": f"Gunakan salah satu: {' | '.join(ON_FAILURE_DATASET)} "
                                  "(skip hanya untuk rule kolom).",
                })

    for i, col in enumerate(data.get("model") or []):
        if not col.get("column"):
            errors.append({"field": f"model[{i}].column",
                           "message": "Nama kolom tidak boleh kosong."})
        # #102 Phase 3: logical_type, physical_type & description wajib per kolom
        # ber-name (mirrors write-path #102 PR-B slices 3+4).
        col_name = col.get("column") or f"[{i}]"
        if col.get("column") and not _yaml_text_ok(col.get("logical_type")):
            errors.append({
                "field": f"model[{i}].logical_type",
                "message": f"Kolom '{col_name}': field wajib 'logical_type' tidak ditemukan atau kosong.",
                "suggestion": "Isi tipe data bisnis kolom (mis. 'String', 'UUID', 'Integer').",
            })
        if col.get("column") and not _yaml_text_ok(col.get("physical_type")):
            errors.append({
                "field": f"model[{i}].physical_type",
                "message": f"Kolom '{col_name}': field wajib 'physical_type' tidak ditemukan atau kosong.",
                "suggestion": "Isi tipe data teknis kolom (mis. 'VARCHAR(255)', 'INT', 'BIGINT').",
            })
        if col.get("column") and not _yaml_text_ok(col.get("description")):
            errors.append({
                "field": f"model[{i}].description",
                "message": f"Kolom '{col_name}': field wajib 'description' tidak ditemukan atau kosong.",
                "suggestion": "Isi deskripsi bisnis kolom — apa maknanya untuk pengguna non-teknis.",
            })
        # #162 / ADR-0009: enum classification (mirrors write-path). Blok
        # semantic opsional — hanya divalidasi bila ada.
        _sem = col.get("semantic") or {}
        _cls = _sem.get("classification")
        if _cls and _cls not in SEMANTIC_CLASSIFICATIONS:
            errors.append({
                "field": f"model[{i}].semantic.classification",
                "message": f"Klasifikasi '{_cls}' tidak valid.",
                "suggestion": f"Gunakan salah satu: {', '.join(SEMANTIC_CLASSIFICATIONS)}.",
            })
        # Kontradiksi is_pii vs classification — warning, bukan error (ADR-0009).
        if _cls and _cls in SEMANTIC_CLASSIFICATIONS:
            if (_cls in PII_CLASSIFICATIONS) != bool(col.get("is_pii")):
                warnings.append({
                    "field": f"model[{i}].semantic.classification",
                    "message": (
                        f"Kolom '{col_name}': is_pii={bool(col.get('is_pii'))} "
                        f"bertentangan dengan classification '{_cls}'."
                    ),
                    "suggestion": "Selaraskan is_pii dengan classification, atau abaikan bila memang disengaja.",
                })
        for j, q in enumerate(col.get("quality") or []):
            if not q.get("dimension"):
                errors.append({
                    "field": f"model[{i}].quality[{j}].dimension",
                    "message": "Field 'dimension' wajib ada di setiap aturan kualitas kolom.",
                })
            # #151: on_failure level kolom — semua nilai enum boleh (termasuk skip).
            if q.get("on_failure") and q["on_failure"] not in ON_FAILURE_COLUMN:
                errors.append({
                    "field": f"model[{i}].quality[{j}].on_failure",
                    "message": f"on_failure '{q['on_failure']}' tidak valid.",
                    "suggestion": f"Gunakan salah satu: {' | '.join(ON_FAILURE_COLUMN)}.",
                })

    if errors:
        return {
            "valid": False,
            "layer": "odcs_schema",
            "errors": errors,
            "warnings": warnings,
            "suggestions": [e.get("suggestion") for e in errors if e.get("suggestion")],
        }

    # Lapis terakhir: cocokkan dengan model Pydantic `All`.
    validation_data = data
    if not data.get("contract_number"):
        validation_data = {**data, "contract_number": "PENDING"}
    try:
        parsed = All(**validation_data)
    except ValidationError as e:
        return {
            "valid": False,
            "layer": "pydantic_schema",
            "errors": _pydantic_errors(e),
            "warnings": warnings,
            "suggestions": [],
        }

    value_errors = contract_value_errors(parsed)  # #184
    if value_errors:
        return {
            "valid": False,
            "layer": "contract_rules",
            "errors": value_errors,
            "warnings": warnings,
            "suggestions": [],
        }

    summary = {
        "contract_name": metadata.get("name"),
        "owner": metadata.get("owner"),
        "type": metadata.get("type"),
        "version": metadata.get("version"),
        "columns": len(data.get("model") or []),
        "dataset_quality_rules": len(metadata.get("quality") or []),
        "column_quality_rules": sum(len(c.get("quality") or []) for c in (data.get("model") or [])),
        "stakeholders": len(metadata.get("stakeholders") or []),
        "has_contract_number": bool(data.get("contract_number")),
        "raw": data,
    }

    return {
        "valid": True,
        "layer": "passed",
        "warnings": warnings,
        "summary": summary,
    }


@app.post("/contracts/import-yaml", tags=["contracts"], status_code=201)
async def import_yaml_contract(
    file: UploadFile = File(...),
    format: str = "beescout",
    user=Depends(require_admin),
):
    """
    Import data contract dari file YAML.
    Hanya root dan admin.

    `format=<id>` (#100, digeneralisasi #154): YAML dikonversi <format>→BeeScout
    dulu via converter registry, lalu lewat jalur enforcement & insert yang sama
    dengan import BeeScout native (`format=beescout`, default).
    """
    try:
        data = await _read_yaml_upload(file)
    except _YamlFileInvalid as e:
        raise HTTPException(status_code=422, detail=f"YAML syntax error: {e.message}")

    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="File YAML tidak valid.")

    # #100/#154: konversi <format> → BeeScout sebelum enforcement/insert.
    try:
        data, _ = _yaml_convert(data, format)
    except _YamlStructureInvalid as e:
        detail = "; ".join(f"{err['field']}: {err['message']}" for err in e.errors)
        raise HTTPException(status_code=422, detail=detail)

    structure_errors = _yaml_structure_errors(data)
    if structure_errors:
        detail = "; ".join(
            f"{err['field']}: {err['message']}" for err in structure_errors
        )
        raise HTTPException(status_code=422, detail=detail)

    # Write-time enforcement (#102 Phase 3): mirrors /datacontract/add checks
    # agar YAML import tidak bisa bypass validasi yang berlaku di write-path biasa.
    _meta_imp = data.get("metadata") or {}

    _desc_imp = _meta_imp.get("description") or {}
    if not _yaml_text_ok(_desc_imp.get("purpose")) or not _yaml_text_ok(_desc_imp.get("usage")):
        raise HTTPException(
            status_code=422,
            detail="metadata.description.purpose dan metadata.description.usage wajib diisi (#102).",
        )

    for i, s in enumerate(_meta_imp.get("stakeholders") or []):
        if s.get("name") and not s.get("date_in"):
            raise HTTPException(
                status_code=422,
                detail=f"metadata.stakeholders[{i}].date_in wajib diisi (#114).",
            )
        if s.get("name") and not _yaml_text_ok(s.get("email")):
            raise HTTPException(
                status_code=422,
                detail=f"metadata.stakeholders[{i}].email wajib diisi (#102).",
            )

    for i, col in enumerate(data.get("model") or []):
        if col.get("column") and (
            not _yaml_text_ok(col.get("logical_type"))
            or not _yaml_text_ok(col.get("physical_type"))
            or not _yaml_text_ok(col.get("description"))
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"model[{i}] (kolom '{col['column']}'): logical_type, "
                    "physical_type & description wajib diisi (#102)."
                ),
            )

    # #102 PR-B slice 5: SLA spec-YES fields wajib di YAML import — mirrors /add.
    _sla_imp = _meta_imp.get("sla") or {}
    _sla_imp_missing = []
    for _f in ("availability_start", "availability_end", "frequency"):
        if _sla_imp.get(_f) is None:
            _sla_imp_missing.append(_f)
    for _f in ("availability_unit", "frequency_unit"):
        if not _yaml_text_ok(_sla_imp.get(_f)):
            _sla_imp_missing.append(_f)
    if _sla_imp_missing:
        raise HTTPException(
            status_code=422,
            detail=f"Field SLA wajib diisi: {', '.join(_sla_imp_missing)} (#102).",
        )

    # #151: enum on_failure — mirrors /add (skip hanya di rule kolom).
    for i, q in enumerate(_meta_imp.get("quality") or []):
        of = (q or {}).get("on_failure")
        if of and of not in ON_FAILURE_DATASET:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"metadata.quality[{i}].on_failure '{of}' tidak valid — "
                    f"level dataset: {' | '.join(ON_FAILURE_DATASET)} (#151)."
                ),
            )
    for i, col in enumerate(data.get("model") or []):
        for j, q in enumerate((col or {}).get("quality") or []):
            of = (q or {}).get("on_failure")
            if of and of not in ON_FAILURE_COLUMN:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"model[{i}].quality[{j}].on_failure '{of}' tidak valid — "
                        f"gunakan: {' | '.join(ON_FAILURE_COLUMN)} (#151)."
                    ),
                )

    # #162: enum classification — mirrors /add. Blok semantic opsional.
    for i, col in enumerate(data.get("model") or []):
        _cls = ((col or {}).get("semantic") or {}).get("classification")
        if _cls and _cls not in SEMANTIC_CLASSIFICATIONS:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"model[{i}].semantic.classification '{_cls}' tidak valid — "
                    f"gunakan: {' | '.join(SEMANTIC_CLASSIFICATIONS)} (#162)."
                ),
            )

    # ADR-0007: minimal 1 stakeholder dengan role consumer/producer.
    # YAML import jalur sendiri (bypass Pydantic), jadi cek manual via dict access.
    sh_roles = {
        (s or {}).get("role")
        for s in (_meta_imp.get("stakeholders") or [])
    }
    if not sh_roles.intersection(VISIBILITY_STAKEHOLDER_ROLES):
        raise HTTPException(
            status_code=422,
            detail=VISIBILITY_STAKEHOLDER_REQ_MSG,
        )

    # Field milik server diabaikan dari file; samakan dengan /datacontract/add.
    for key in list(data.keys()):
        if key in ("created_by", "managers", "approval_status", "approval_id", "updated_at") or key.startswith("pending_"):
            data.pop(key, None)
    data["created_by"] = user["usr"]
    data["updated_at"] = utc_now()
    data["managers"] = []
    data["approval_status"] = None
    data["pending_changes"] = None
    data["pending_by"] = None

    # Lapis terakhir: cocokkan dengan model Pydantic `All` sebelum insert.
    validation_data = data
    if not data.get("contract_number"):
        validation_data = {**data, "contract_number": "PENDING"}
    try:
        parsed = All(**validation_data)
    except ValidationError as e:
        detail = "; ".join(
            f"{err['field']}: {err['message']}" for err in _pydantic_errors(e)
        )
        raise HTTPException(status_code=422, detail=f"Kontrak tidak valid: {detail}")

    _raise_contract_value_errors(parsed)  # #184

    if not data.get("contract_number"):
        data["contract_number"] = await cn_generator()

    existing = await dccollection.find_one({"contract_number": data["contract_number"]})
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Kontrak dengan nomor '{data['contract_number']}' sudah ada."
        )

    await dccollection.insert_one(data)
    await _queue_contract_event(
        "contract.created",
        data["contract_number"],
        _contract_metadata_version(data),
        data["updated_at"],
    )
    saved = await dccollection.find_one(
        {"contract_number": data["contract_number"]}, {"_id": 0}
    )
    return saved


# # # ======================= Approval Endpoints =======================

@app.get("/approval/pending", tags=["approval"])
async def get_pending_approvals(current_user: dict = Depends(token_verification)):
    """Daftar approval yang menunggu vote dari user yang sedang login."""
    username = current_user["usr"]
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvlall)

    docs = await aprcollection.find(
        {"approvers": username, "status": "pending", "votes.username": {"$ne": username}},
        {"_id": 0}
    ).to_list(None)
    return docs


@app.get("/approval/mine", tags=["approval"])
async def get_my_approvals(current_user: dict = Depends(token_verification)):
    """Daftar approval yang diajukan oleh user yang sedang login."""
    username = current_user["usr"]
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvlall)

    docs = await aprcollection.find(
        {"requested_by": username},
        {"_id": 0}
    ).to_list(None)
    return docs


@app.post("/approval/{approval_id}/vote", tags=["approval"])
async def vote_approval(
    approval_id: str,
    vote_data: VoteRequest,
    current_user: dict = Depends(token_verification),
):
    """Cast approve/reject vote. Jika semua setuju → terapkan perubahan."""
    username = current_user["usr"]
    user_level = current_user["lvl"]
    user_status = current_user["sts"]
    await access_verification(user_level, user_status, grplvlall)

    record = await aprcollection.find_one({"approval_id": approval_id})
    if not record:
        raise HTTPException(status_code=404, detail="Approval tidak ditemukan.")
    if record["status"] != "pending":
        raise HTTPException(status_code=409, detail=f"Approval sudah {record['status']}.")
    if username not in record["approvers"]:
        raise HTTPException(status_code=403, detail=random.choice(usrnotallowed))

    votes = record.get("votes", [])
    has_valid_vote = any(
        v.get("username") == username and v.get("vote") in ("approved", "rejected")
        for v in votes
    )
    if has_valid_vote:
        raise HTTPException(status_code=409, detail="Anda sudah memberikan vote.")

    new_vote = {
        "username": username,
        "vote": vote_data.vote,
        "reason": vote_data.reason,
        "voted_at": datetime.now().isoformat(),
    }
    # #186: vote disimpan atomik — hanya bila approval masih pending dan user
    # belum punya vote valid. Vote lama yang nilainya tak dikenal diganti.
    has_unknown_vote = any(v.get("username") == username for v in votes)
    if has_unknown_vote:
        vote_filter = {
            "approval_id": approval_id,
            "status": "pending",
            "votes": {"$elemMatch": {
                "username": username,
                "vote": {"$nin": ["approved", "rejected"]},
            }},
        }
        vote_update = [{
            "$set": {
                "votes": {
                    "$concatArrays": [
                        {"$filter": {
                            "input": "$votes",
                            "as": "v",
                            "cond": {"$ne": ["$$v.username", {"$literal": username}]},
                        }},
                        [{"$literal": new_vote}],
                    ]
                }
            }
        }]
    else:
        vote_filter = {
            "approval_id": approval_id,
            "status": "pending",
            "votes.username": {"$ne": username},
        }
        vote_update = {"$push": {"votes": new_vote}}

    vote_result = await aprcollection.update_one(vote_filter, vote_update)
    if getattr(vote_result, "modified_count", 0) == 0:
        current = await aprcollection.find_one({"approval_id": approval_id})
        if not current:
            raise HTTPException(status_code=404, detail="Approval tidak ditemukan.")
        if current.get("status") != "pending":
            raise HTTPException(status_code=409, detail=f"Approval sudah {current['status']}.")
        raise HTTPException(status_code=409, detail="Anda sudah memberikan vote.")

    # Tipe pengajuan — default contract_change untuk approval lama (issue #69).
    approval_type = record.get("type", "contract_change")

    if vote_data.vote == "rejected":
        # Klaim status kondisional: hanya satu request yang boleh mengubahnya.
        claim = await aprcollection.update_one(
            {"approval_id": approval_id, "status": "pending"},
            {"$set": {"status": "rejected", "resolved_at": datetime.now().isoformat()}},
        )
        if getattr(claim, "modified_count", 0) == 0:
            current = await aprcollection.find_one({"approval_id": approval_id})
            status = current.get("status") if current else "tidak diketahui"
            raise HTTPException(status_code=409, detail=f"Approval sudah {status}.")
        # Reset state pending hanya untuk perubahan kontrak. Untuk rule
        # catalog, tidak ada side-effect lain yang perlu di-rollback.
        if approval_type == "contract_change":
            await dccollection.update_one(
                {"contract_number": record.get("contract_number")},
                {"$set": {"approval_status": "rejected", "pending_changes": None, "pending_by": None, "approval_id": None}},
            )
        return {"message": "Pengajuan ditolak."}

    updated = await aprcollection.find_one({"approval_id": approval_id})
    # ADR-0004/0005: konsensus berbasis peran untuk approval baru;
    # fallback ke logika lama (unanimous count) untuk approval in-flight
    # yang dibuat sebelum migrasi.
    approvers_by_role = updated.get("approvers_by_role")
    if approvers_by_role:
        consensus = is_consensus_reached(approvers_by_role, updated["votes"])
    else:
        approved_votes = [v for v in updated["votes"] if v["vote"] == "approved"]
        consensus = len(approved_votes) == len(record["approvers"])

    if not consensus:
        return {"message": "Vote diterima. Menunggu persetujuan anggota lain."}

    # Konsensus tercapai → klaim status dulu, baru terapkan hasilnya.
    claim = await aprcollection.update_one(
        {"approval_id": approval_id, "status": "pending"},
        {"$set": {"status": "approved", "resolved_at": datetime.now().isoformat()}},
    )
    if getattr(claim, "modified_count", 0) == 0:
        current = await aprcollection.find_one({"approval_id": approval_id})
        status = current.get("status") if current else "tidak diketahui"
        raise HTTPException(status_code=409, detail=f"Approval sudah {status}.")

    try:
        if approval_type == "contract_change":
            _allowed = {"standard_version", "metadata", "model", "ports", "examples"}
            changes = {k: v for k, v in record["proposed_changes"].items() if k in _allowed}
            changes["approval_status"] = None
            changes["pending_changes"] = None
            changes["pending_by"] = None
            changes["approval_id"] = None
            changes["updated_at"] = utc_now()
            await dccollection.update_one(
                {"contract_number": record.get("contract_number")},
                {"$set": changes},
            )
            await _queue_contract_event(
                "contract.updated",
                record.get("contract_number"),
                _contract_metadata_version(changes),
                changes["updated_at"],
            )
            return {"message": "Semua setuju. Perubahan kontrak berhasil diterapkan."}

        if approval_type == "rule_catalog_create":
            # Cek konflik code baru terhadap katalog saat ini — bila admin sempat
            # membuat modul dengan code sama setelah pengajuan diajukan, batalkan
            # apply supaya tidak ada duplikat (tanpa unique index DB).
            rule = record["proposed_changes"]
            code = rule.get("code") or record.get("target_id")
            existing = await catalogcollection.find_one({"code": code})
            if existing:
                await aprcollection.update_one(
                    {"approval_id": approval_id, "status": "approved"},
                    {"$set": {
                        "status": "rejected",
                        "resolved_at": datetime.now().isoformat(),
                        "rejection_reason": f"Modul dengan code '{code}' sudah ada di katalog saat pengajuan disetujui.",
                    }},
                )
                raise HTTPException(
                    status_code=409,
                    detail=f"Modul '{code}' sudah ada di katalog. Pengajuan otomatis ditolak.",
                )
            await catalogcollection.insert_one(rule)
            return {"message": f"Semua setuju. Modul '{code}' ditambahkan ke katalog."}

        # Unknown type — defensif, jangan biarkan approval nyangkut di pending.
        raise HTTPException(
            status_code=500,
            detail=f"Tipe approval '{approval_type}' tidak dikenal. Hubungi administrator.",
        )
    except HTTPException:
        if approval_type not in ("contract_change", "rule_catalog_create"):
            # Hapus vote pemicu supaya user bisa vote ulang.
            await aprcollection.update_one(
                {"approval_id": approval_id, "status": "approved"},
                {
                    "$set": {"status": "pending", "resolved_at": None},
                    "$pull": {"votes": {
                        "username": username,
                        "voted_at": new_vote["voted_at"],
                    }},
                },
            )
        raise
    except Exception:
        # Penerapan gagal — kembalikan ke pending dan hapus vote pemicu
        # supaya pengajuan tidak hilang dan user bisa vote ulang.
        await aprcollection.update_one(
            {"approval_id": approval_id, "status": "approved"},
            {
                "$set": {"status": "pending", "resolved_at": None},
                "$pull": {"votes": {
                    "username": username,
                    "voted_at": new_vote["voted_at"],
                }},
            },
        )
        raise
