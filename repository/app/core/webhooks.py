"""#147 — Pemberitahuan webhook saat kontrak dibuat atau diubah.

Fitur mati total bila `WEBHOOK_URL` kosong. Bila aktif, peristiwa
`contract.created` / `contract.updated` disimpan di koleksi `webhook_events`
lebih dulu (outbox), lalu seorang worker mengirimnya dengan HMAC-SHA256 dan
mencoba ulang dengan jeda makin panjang.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import http.client
import json
import logging
import os
import socket
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional
from urllib.parse import urlsplit

from nanoid import generate as nanoid_generate
from pymongo import ReturnDocument

from app.core.connection import database, col_whk
from app.core.timestamps import utc_now_dt

# Logger uvicorn supaya pesan konfigurasi benar-benar tampil di `docker logs`.
logger = logging.getLogger("uvicorn.error")

whcollection = database[col_whk]

MAX_ATTEMPTS = 6
# Jeda sesudah kegagalan ke-1..ke-5 (detik): 10 dtk, 60 dtk, 5 mnt, 30 mnt, 2 jam.
RETRY_DELAYS = (10, 60, 300, 1800, 7200)
LEASE_SECONDS = 60
EXPIRE_DAYS = 30
POLL_INTERVAL_SECONDS = 2.0
HTTP_TIMEOUT_SECONDS = 5
# Batas keras total di dalam _send_request: socket diputus paksa walau penerima
# terus meneteskan byte sehingga timeout per-baca 5 detik tidak pernah tercapai.
REQUEST_HARD_TIMEOUT_SECONDS = 10
TOTAL_TIMEOUT_SECONDS = 15
DELIVERY_CONCURRENCY = 2

USER_AGENT = "BeeScout-Webhook"


@dataclass(frozen=True)
class WebhookConfig:
    active: bool = False
    url: str = ""
    secret: str = ""
    host: str = ""


_config = WebhookConfig()
_worker_task: Optional[asyncio.Task] = None
_executor: Optional[ThreadPoolExecutor] = None


def validate_webhook_config(url, secret) -> tuple[bool, str]:
    """Validasi konfigurasi webhook tanpa efek samping.

    Mengembalikan `(aktif, pesan)`. URL kosong berarti fitur mati tanpa pesan.
    Konfigurasi salah dimatikan dengan pesan yang menyebut nama variabel dan
    cara memperbaikinya. Pesan tidak pernah memuat secret maupun path/query URL.
    """
    raw_url = "" if url is None else str(url)
    raw_secret = "" if secret is None else str(secret)

    if not raw_url.strip():
        return False, ""

    if not raw_secret.strip():
        return False, (
            "Webhook dimatikan: WEBHOOK_SECRET kosong atau hanya spasi. "
            "Isi WEBHOOK_SECRET (buat dengan: openssl rand -hex 32) atau "
            "kosongkan WEBHOOK_URL untuk mematikan webhook."
        )

    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw_url):
        return False, (
            "Webhook dimatikan: WEBHOOK_URL memuat spasi atau karakter kontrol. "
            "Perbaiki WEBHOOK_URL tanpa spasi/karakter kontrol, atau kosongkan "
            "WEBHOOK_URL untuk mematikan webhook."
        )

    if any(ord(ch) > 127 for ch in raw_url):
        return False, (
            "Webhook dimatikan: WEBHOOK_URL memuat karakter non-ASCII. "
            "http.client tidak bisa mengirim URL seperti itu; pakai nama host "
            "punycode dan path ber-ASCII/percent-encoded, atau kosongkan "
            "WEBHOOK_URL untuk mematikan webhook."
        )

    try:
        parts = urlsplit(raw_url)
    except ValueError:
        return False, (
            "Webhook dimatikan: WEBHOOK_URL bukan URL yang sah. "
            "Perbaiki WEBHOOK_URL menjadi alamat http:// atau https:// yang valid."
        )

    if parts.scheme.lower() not in ("http", "https"):
        return False, (
            "Webhook dimatikan: WEBHOOK_URL harus memakai skema http:// atau "
            "https://. Perbaiki WEBHOOK_URL atau kosongkan untuk mematikan webhook."
        )

    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return False, (
            "Webhook dimatikan: WEBHOOK_URL tidak boleh memuat user:password. "
            "Hapus kredensial dari WEBHOOK_URL, atau kosongkan untuk mematikan webhook."
        )

    try:
        host = parts.hostname
    except ValueError:
        host = None
    if not host:
        return False, (
            "Webhook dimatikan: WEBHOOK_URL tidak memuat nama host. "
            "Perbaiki WEBHOOK_URL menjadi http://host/... atau kosongkan untuk "
            "mematikan webhook."
        )

    try:
        port = parts.port
    except ValueError:
        return False, (
            "Webhook dimatikan: port pada WEBHOOK_URL tidak sah. "
            "Gunakan port 1-65535 atau hilangkan port dari WEBHOOK_URL."
        )
    if port is not None and not (1 <= port <= 65535):
        return False, (
            "Webhook dimatikan: port pada WEBHOOK_URL tidak sah. "
            "Gunakan port 1-65535 atau hilangkan port dari WEBHOOK_URL."
        )

    return True, ""


def configure_webhooks(url, secret) -> tuple[bool, str]:
    """Validasi lalu pasang konfigurasi aktif di memori (tanpa logging)."""
    global _config
    active, message = validate_webhook_config(url, secret)
    if active:
        parts = urlsplit(str(url))
        _config = WebhookConfig(
            active=True,
            url=str(url),
            secret=str(secret),
            host=parts.hostname or "",
        )
    else:
        _config = WebhookConfig()
    return active, message


def init_webhooks_from_env() -> tuple[bool, str]:
    """Baca env, pasang konfigurasi, dan catat sekali di log."""
    active, message = configure_webhooks(
        os.environ.get("WEBHOOK_URL", ""),
        os.environ.get("WEBHOOK_SECRET", ""),
    )
    if message:
        logger.warning(message)
    elif active:
        logger.info(
            "Webhook aktif: pemberitahuan kontrak dikirim ke host %s.",
            _config.host,
        )
    return active, message


def compute_signature(secret: str, body: bytes) -> str:
    """Hex HMAC-SHA256 atas byte body."""
    return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def build_event_payload(
    event_id: str,
    contract_id: str,
    version,
    updated_at,
    change_type: str,
) -> dict:
    """Isi pesan persis lima kunci — bukan isi kontrak."""
    return {
        "eventId": event_id,
        "contractId": contract_id,
        "version": version,
        "updatedAt": updated_at,
        "changeType": change_type,
    }


def _build_headers(secret: str, event_id: str, change_type: str, body: bytes) -> dict:
    return {
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "X-BeeScout-Event": change_type,
        "X-BeeScout-Delivery": event_id,
        "X-BeeScout-Signature": "sha256=" + compute_signature(secret, body),
    }


def _send_request(url: str, secret: str, event_id: str, change_type: str, body) -> int:
    body_bytes = body.encode("utf-8") if isinstance(body, str) else bytes(body)
    parts = urlsplit(url)
    host = parts.hostname
    port = parts.port
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    if not path.startswith("/"):
        path = "/" + path

    if parts.scheme.lower() == "https":
        conn = http.client.HTTPSConnection(
            host,
            port,
            timeout=HTTP_TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        )
    else:
        conn = http.client.HTTPConnection(
            host,
            port,
            timeout=HTTP_TIMEOUT_SECONDS,
        )

    timed_out = threading.Event()
    sock_ref = {}
    timer = None

    def _abort():
        timed_out.set()
        sock = sock_ref.get("sock") or getattr(conn, "sock", None)
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    try:
        conn.connect()
        # http.client dapat melepas conn.sock; pegang referensi socket sendiri
        # supaya Timer tetap bisa memutus koneksi yang sedang dipegang getresponse.
        sock_ref["sock"] = conn.sock
        timer = threading.Timer(REQUEST_HARD_TIMEOUT_SECONDS, _abort)
        timer.daemon = True
        timer.start()
        conn.request(
            "POST",
            path,
            body=body_bytes,
            headers=_build_headers(secret, event_id, change_type, body_bytes),
        )
        response = conn.getresponse()
        if timed_out.is_set():
            raise TimeoutError(
                f"Pengiriman webhook melewati batas total {REQUEST_HARD_TIMEOUT_SECONDS} detik."
            )
        # Sengaja tidak membaca body jawaban; koneksi selalu ditutup di finally.
        return response.status
    except Exception:
        if timed_out.is_set():
            raise TimeoutError(
                f"Pengiriman webhook melewati batas total {REQUEST_HARD_TIMEOUT_SECONDS} detik."
            ) from None
        raise
    finally:
        if timer is not None:
            timer.cancel()
        try:
            conn.close()
        except Exception:
            pass


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(
            max_workers=DELIVERY_CONCURRENCY,
            thread_name_prefix="beescout-webhook",
        )
    return _executor


def _consume_future(fut) -> None:
    if fut.cancelled():
        return
    try:
        fut.exception()
    except Exception:
        pass


async def send_webhook(
    url: str,
    secret: str,
    event_id: str,
    change_type: str,
    body,
) -> int:
    """Kirim satu percobaan di executor khusus dengan batas total 15 detik."""
    loop = asyncio.get_running_loop()
    fut = loop.run_in_executor(
        _get_executor(),
        _send_request,
        url,
        secret,
        event_id,
        change_type,
        body,
    )
    try:
        return await asyncio.wait_for(fut, timeout=TOTAL_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        if not fut.done():
            fut.cancel()
        fut.add_done_callback(_consume_future)
        raise


async def enqueue_contract_event(
    change_type: str,
    contract_id: str,
    version,
    updated_at,
) -> Optional[str]:
    """Simpan peristiwa ke antrean. Tidak pernah melempar ke pemanggil."""
    if not _config.active:
        return None
    try:
        event_id = nanoid_generate(size=21)
        now = utc_now_dt()
        payload = build_event_payload(
            event_id=event_id,
            contract_id=contract_id,
            version=version,
            updated_at=updated_at,
            change_type=change_type,
        )
        # Diserialisasi sekali di sini; byte yang sama dikirim di tiap percobaan.
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        doc = {
            "eventId": event_id,
            "change_type": change_type,
            "contract_id": contract_id,
            "body": body,
            "status": "pending",
            "attempts": 0,
            "next_attempt_at": now,
            "created_at": now,
            "finished_at": None,
            "last_error": None,
            "expire_at": None,
        }
        await whcollection.insert_one(doc)
        return event_id
    except Exception as exc:
        logger.warning(
            "Gagal mengantrekan peristiwa webhook %s untuk kontrak %s: %s",
            change_type,
            contract_id,
            type(exc).__name__,
        )
        return None


async def _fail_exhausted(col, now) -> None:
    """Pending dengan attempts >= 6 yang sewanya habis ditandai failed."""
    while True:
        doc = await col.find_one_and_update(
            {
                "status": "pending",
                "attempts": {"$gte": MAX_ATTEMPTS},
                "next_attempt_at": {"$lte": now},
            },
            {
                "$set": {
                    "status": "failed",
                    "finished_at": now,
                    "expire_at": now + timedelta(days=EXPIRE_DAYS),
                }
            },
            sort=[("next_attempt_at", 1)],
            return_document=ReturnDocument.AFTER,
        )
        if not doc:
            return
        logger.warning(
            "Webhook gagal permanen untuk eventId %s (kontrak %s): "
            "batas percobaan habis.",
            doc.get("eventId"),
            doc.get("contract_id"),
        )


async def _claim_next(col, now):
    return await col.find_one_and_update(
        {
            "status": "pending",
            "next_attempt_at": {"$lte": now},
            "attempts": {"$lt": MAX_ATTEMPTS},
        },
        {
            "$inc": {"attempts": 1},
            "$set": {"next_attempt_at": now + timedelta(seconds=LEASE_SECONDS)},
        },
        sort=[("next_attempt_at", 1)],
        return_document=ReturnDocument.AFTER,
    )


async def _deliver_claimed(col, doc, now) -> None:
    event_id = doc.get("eventId")
    contract_id = doc.get("contract_id")
    body = doc.get("body")
    change_type = doc.get("change_type")
    attempts = int(doc.get("attempts") or 0)
    if attempts < 1:
        attempts = 1

    last_error: Optional[str] = None
    status = None
    try:
        status = await send_webhook(
            _config.url,
            _config.secret,
            str(event_id or ""),
            str(change_type or ""),
            body,
        )
    except Exception as exc:
        last_error = type(exc).__name__ or "Error"

    # Waktu selesai pengiriman dipakai untuk semua cap waktu & jeda coba ulang:
    # jeda 10 detik harus dihitung sejak kegagalan, bukan sejak klaim.
    completed_at = utc_now_dt()

    if status is not None and 200 <= status < 300:
        # Di luar try: kegagalan DB sesaat dibiarkan naik ke loop pekerja dan
        # diambil ulang setelah sewa habis, bukan dicatat sebagai gagal kirim.
        await col.update_one(
            {"eventId": event_id, "attempts": attempts},
            {
                "$set": {
                    "status": "sent",
                    "finished_at": completed_at,
                    "expire_at": completed_at + timedelta(days=EXPIRE_DAYS),
                    "last_error": None,
                }
            },
        )
        return

    if status is not None:
        last_error = f"HTTP {status}"

    if attempts >= MAX_ATTEMPTS:
        await col.update_one(
            {"eventId": event_id, "attempts": attempts},
            {
                "$set": {
                    "status": "failed",
                    "finished_at": completed_at,
                    "expire_at": completed_at + timedelta(days=EXPIRE_DAYS),
                    "last_error": last_error,
                }
            },
        )
        logger.warning(
            "Webhook gagal permanen untuk eventId %s (kontrak %s) "
            "setelah %d percobaan: %s",
            event_id,
            contract_id,
            attempts,
            last_error,
        )
        return

    delay_index = min(max(attempts - 1, 0), len(RETRY_DELAYS) - 1)
    delay = RETRY_DELAYS[delay_index]
    await col.update_one(
        {"eventId": event_id, "attempts": attempts},
        {
            "$set": {
                "next_attempt_at": completed_at + timedelta(seconds=delay),
                "last_error": last_error,
            }
        },
    )


async def process_webhook_once(now=None, collection=None) -> bool:
    """Proses paling banyak satu pesan yang siap dikirim."""
    col = collection if collection is not None else whcollection
    current = now or utc_now_dt()
    await _fail_exhausted(col, current)
    doc = await _claim_next(col, current)
    if not doc:
        return False
    await _deliver_claimed(col, doc, current)
    return True


async def _worker_loop() -> None:
    while True:
        try:
            while await process_webhook_once():
                pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "Worker webhook gagal memeriksa antrean: %s",
                type(exc).__name__,
            )
        try:
            await asyncio.sleep(POLL_INTERVAL_SECONDS)
        except asyncio.CancelledError:
            raise


def _ensure_worker_started() -> None:
    global _worker_task
    if _worker_task is not None and not _worker_task.done():
        return
    _worker_task = asyncio.create_task(_worker_loop())


async def startup_webhooks() -> bool:
    """Dipanggil saat startup: baca env, catat sekali, index, mulai worker."""
    active, _ = init_webhooks_from_env()
    if not active:
        return False
    try:
        await whcollection.create_index([("status", 1), ("next_attempt_at", 1)])
    except Exception as exc:
        logger.warning(
            "Gagal membuat index (status, next_attempt_at) koleksi webhook: %s",
            type(exc).__name__,
        )
    try:
        await whcollection.create_index("expire_at", expireAfterSeconds=0)
    except Exception as exc:
        logger.warning(
            "Gagal membuat index TTL expire_at koleksi webhook: %s",
            type(exc).__name__,
        )
    _ensure_worker_started()
    return True


async def shutdown_webhooks() -> None:
    """Hentikan worker dengan rapi saat shutdown."""
    global _worker_task, _executor
    task = _worker_task
    _worker_task = None
    if task is not None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:
            pass
    if _executor is not None:
        executor = _executor
        _executor = None
        executor.shutdown(wait=False, cancel_futures=True)
