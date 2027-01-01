"""M5 — Pemberitahuan webhook saat kontrak berubah (#147).

Cakupan:
- Modul webhooks: validasi konfigurasi, tanda tangan HMAC, isi pesan, antrean,
  worker dengan sewa atomik, jadwal coba ulang, berhenti di 6 kali, loop tahan
  exception, dan index saat startup.
- Pengiriman nyata ke server HTTP lokal: 2xx, 500, 302 tidak diikuti, timeout,
  dan verifikasi tanda tangan dari byte mentah yang diterima.
- Endpoint: empat titik tulis memanggil enqueue_contract_event dengan argumen
  benar; pengajuan, penolakan, vote sebagian, modul katalog, dan /setup tidak.
"""

import asyncio
import copy
import hashlib
import hmac
import io
import json
import logging
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml

from app.core import webhooks as wh
from app.core.timestamps import utc_now_dt


# ── Fixture & helper ─────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _reset_webhook_state():
    wh._config = wh.WebhookConfig()
    yield
    wh._config = wh.WebhookConfig()


def _activate(url="http://127.0.0.1:9/hook?x=1", secret="rahasia-uji"):
    active, message = wh.configure_webhooks(url, secret)
    assert active, message


# ── Server HTTP lokal sungguhan ──────────────────────────────────────────────


class _RecordingHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        self.server.requests.append({
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        })
        if self.server.delay:
            time.sleep(self.server.delay)
        try:
            self.send_response(self.server.status)
            if self.server.redirect_to:
                self.send_header("Location", self.server.redirect_to)
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


class _LocalServer:
    def __init__(self, status=200, delay=0.0, redirect_to=None):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _RecordingHandler)
        self.httpd.requests = []
        self.httpd.status = status
        self.httpd.delay = delay
        self.httpd.redirect_to = redirect_to
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self):
        host, port = self.httpd.server_address
        return f"http://{host}:{port}"

    @property
    def requests(self):
        return self.httpd.requests

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


class _DripServer:
    """Server TCP yang meneteskan satu byte header secara berkala.

    Setiap byte mengatur ulang timeout socket pembaca, sehingga penerima
    seperti ini bisa menahan pengiriman jauh melewati HTTP_TIMEOUT_SECONDS.
    """

    def __init__(self, interval=0.05):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(0.1)
        self.interval = interval
        self.stop = threading.Event()
        self.connections = []
        self.thread = threading.Thread(target=self._serve, daemon=True)

    @property
    def url(self):
        host, port = self.sock.getsockname()
        return f"http://{host}:{port}"

    def _serve(self):
        while not self.stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self.connections.append(conn)
            threading.Thread(target=self._drip, args=(conn,), daemon=True).start()

    def _drip(self, conn):
        payload = (
            b"HTTP/1.1 200 OK\r\n"
            b"Content-Type: text/plain\r\n"
            b"Content-Length: 100000\r\n\r\n"
        )
        try:
            index = 0
            while not self.stop.is_set():
                conn.sendall(payload[index % len(payload)].to_bytes(1, "big"))
                index += 1
                self.stop.wait(self.interval)
        except OSError:
            pass

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        for conn in self.connections:
            try:
                conn.close()
            except OSError:
                pass
        self.thread.join(timeout=2)


# ── Konfigurasi & data emas ──────────────────────────────────────────────────


def test_M5_L1_golden_signature():
    assert wh.compute_signature("rahasia-uji", b'{"a":1}') == (
        "982c0b2097b07fd5a314f560a82ed94962bf709b1f727bdb748718677201fb3e"
    )


def test_M5_L1_validate_empty_url_is_off_without_message():
    assert wh.validate_webhook_config("", "") == (False, "")
    assert wh.validate_webhook_config(None, None) == (False, "")
    assert wh.validate_webhook_config("   ", "apa-saja") == (False, "")


@pytest.mark.parametrize(
    "url,secret,expected_word",
    [
        ("http://example.com/hook", "", "WEBHOOK_SECRET"),
        ("http://example.com/hook", "   ", "WEBHOOK_SECRET"),
        ("ftp://example.com/hook", "SECRET-UJI", "http://"),
        ("http:///hook", "SECRET-UJI", "host"),
        ("http://example.com:99999/hook", "SECRET-UJI", "port"),
        ("http://example.com:abc/hook", "SECRET-UJI", "port"),
        ("http://example.com:0/hook", "SECRET-UJI", "port"),
        ("http://user:pass-super@example.com/hook?token=RAHASIA", "SECRET-UJI", "user:password"),
        ("http://example.com/ho ok?token=RAHASIA", "SECRET-UJI", "spasi"),
        ("http://example.com/hook\n?token=RAHASIA", "SECRET-UJI", "kontrol"),
    ],
)
def test_M5_N3_invalid_config_off_with_clear_message(url, secret, expected_word):
    active, message = wh.validate_webhook_config(url, secret)
    assert active is False
    assert expected_word in message
    assert "WEBHOOK_URL" in message or "WEBHOOK_SECRET" in message
    # Pesan tidak memuat secret, path, atau query URL.
    assert "SECRET-UJI" not in message
    assert "pass-super" not in message
    assert "/hook" not in message
    assert "token=" not in message
    assert "RAHASIA" not in message


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/é/masuk",
        "http://éxample.com/hook",
        "http://example.com/hook?q=日本",
    ],
)
def test_M5_R2_validate_rejects_non_ascii_url(url):
    active, message = wh.validate_webhook_config(url, "SECRET-UJI")
    assert active is False
    assert "non-ASCII" in message
    assert "WEBHOOK_URL" in message
    assert "SECRET-UJI" not in message
    assert "/hook" not in message


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/hook",
        "https://example.com:8443/hook?x=1",
        "http://127.0.0.1:8080/a/b",
    ],
)
def test_M5_L1_valid_config_active(url):
    active, message = wh.validate_webhook_config(url, "rahasia-uji")
    assert active is True
    assert message == ""


@pytest.mark.asyncio
async def test_M5_N3_startup_logs_warning_once_and_keeps_webhook_off(monkeypatch, caplog):
    monkeypatch.setenv("WEBHOOK_URL", "ftp://example.com/lokasi-rahasia?token=TOKEN-UJI")
    monkeypatch.setenv("WEBHOOK_SECRET", "SECRET-UJI")
    fake_col = MagicMock()
    fake_col.create_index = AsyncMock()
    monkeypatch.setattr(wh, "whcollection", fake_col)

    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        active = await wh.startup_webhooks()

    assert active is False
    fake_col.create_index.assert_not_called()
    assert wh._worker_task is None
    messages = [r.getMessage() for r in caplog.records if "Webhook dimatikan" in r.getMessage()]
    assert len(messages) == 1
    text = messages[0]
    assert "WEBHOOK_URL" in text
    assert "SECRET-UJI" not in text
    assert "lokasi-rahasia" not in text
    assert "TOKEN-UJI" not in text


@pytest.mark.asyncio
async def test_M5_L3_startup_creates_indexes_and_index_failure_is_logged(monkeypatch, caplog):
    monkeypatch.setenv("WEBHOOK_URL", "http://example.com/hook")
    monkeypatch.setenv("WEBHOOK_SECRET", "rahasia-uji")
    fake_col = MagicMock()
    fake_col.create_index = AsyncMock(side_effect=RuntimeError("db down"))
    monkeypatch.setattr(wh, "whcollection", fake_col)

    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        active = await wh.startup_webhooks()

    assert active is True
    assert fake_col.create_index.await_count == 2
    assert any("index" in r.getMessage().lower() for r in caplog.records)
    await wh.shutdown_webhooks()
    assert wh._worker_task is None


# ── Pengiriman nyata ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_M5_L1_send_2xx_signature_headers_and_query_preserved():
    body = '{"eventId":"EVT-1","contractId":"CN1","version":"1.0.0","updatedAt":"2026-01-01T00:00:00.000Z","changeType":"contract.created"}'
    with _LocalServer(status=200) as srv:
        status = await wh.send_webhook(
            srv.url + "/hook?x=1&y=dua",
            "rahasia-uji",
            "EVT-1",
            "contract.created",
            body,
        )
        assert status == 200
        assert len(srv.requests) == 1
        req = srv.requests[0]
        assert req["path"] == "/hook?x=1&y=dua"
        headers = req["headers"]
        assert headers["content-type"].startswith("application/json")
        assert headers["user-agent"] == "BeeScout-Webhook"
        assert headers["x-beescout-event"] == "contract.created"
        assert headers["x-beescout-delivery"] == "EVT-1"
        expected = hmac.new(b"rahasia-uji", req["body"], hashlib.sha256).hexdigest()
        received = headers["x-beescout-signature"]
        assert received.startswith("sha256=")
        assert hmac.compare_digest(received[len("sha256="):], expected)
        assert req["body"] == body.encode("utf-8")


@pytest.mark.asyncio
async def test_M5_L2_send_500_returns_status():
    with _LocalServer(status=500) as srv:
        status = await wh.send_webhook(srv.url + "/", "rahasia-uji", "EVT-500", "contract.updated", "{}")
    assert status == 500


@pytest.mark.asyncio
async def test_M5_N4_redirect_is_not_followed():
    with _LocalServer(status=200) as target, _LocalServer(status=302, redirect_to="TARGET") as redirector:
        redirector.httpd.redirect_to = target.url + "/lain"
        status = await wh.send_webhook(
            redirector.url + "/hook",
            "rahasia-uji",
            "EVT-302",
            "contract.updated",
            "{}",
        )
        time.sleep(0.05)
    assert status == 302
    assert len(redirector.requests) == 1
    assert target.requests == []


@pytest.mark.asyncio
async def test_M5_N1_slow_receiver_times_out(monkeypatch):
    monkeypatch.setattr(wh, "HTTP_TIMEOUT_SECONDS", 0.1)
    with _LocalServer(status=200, delay=0.5) as srv:
        with pytest.raises(Exception) as excinfo:
            await wh.send_webhook(
                srv.url + "/hook",
                "rahasia-uji",
                "EVT-SLOW",
                "contract.created",
                "{}",
            )
    assert type(excinfo.value).__name__ in ("TimeoutError", "socket.timeout")


@pytest.mark.asyncio
async def test_M5_R1_drip_receiver_is_aborted_and_executor_freed(monkeypatch):
    monkeypatch.setattr(wh, "REQUEST_HARD_TIMEOUT_SECONDS", 0.25)
    monkeypatch.setattr(wh, "TOTAL_TIMEOUT_SECONDS", 2)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tes-webhook")
    monkeypatch.setattr(wh, "_executor", executor)
    try:
        with _DripServer(interval=0.05) as drip, _LocalServer(status=200) as ok:
            started = time.monotonic()
            with pytest.raises(TimeoutError):
                await wh.send_webhook(
                    drip.url + "/hook",
                    "rahasia-uji",
                    "EVT-DRIP",
                    "contract.created",
                    "{}",
                )
            elapsed = time.monotonic() - started
            assert elapsed < 1.5

            # Thread executor sudah bebas: penerima normal berikutnya berhasil.
            status = await wh.send_webhook(
                ok.url + "/hook",
                "rahasia-uji",
                "EVT-OK",
                "contract.created",
                "{}",
            )
            assert status == 200
            assert len(ok.requests) == 1
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


# ── Antrean & worker ─────────────────────────────────────────────────────────


def _match_filter(doc, flt):
    for key, cond in flt.items():
        value = doc.get(key)
        if isinstance(cond, dict):
            for op, arg in cond.items():
                if op == "$lte":
                    if value is None or value > arg:
                        return False
                elif op == "$lt":
                    if value is None or value >= arg:
                        return False
                elif op == "$gte":
                    if value is None or value < arg:
                        return False
                else:
                    raise AssertionError(f"operator tidak didukung: {op}")
        else:
            if value != cond:
                return False
    return True


def _apply_update(doc, update):
    if "$inc" in update:
        for key, amount in update["$inc"].items():
            doc[key] = (doc.get(key) or 0) + amount
    if "$set" in update:
        for key, value in update["$set"].items():
            doc[key] = copy.deepcopy(value)


class FakeWebhookCollection:
    def __init__(self, docs=None, fail_insert=False):
        self.docs = [copy.deepcopy(d) for d in (docs or [])]
        self.inserted = []
        self.fail_insert = fail_insert

    async def insert_one(self, doc):
        if self.fail_insert:
            raise RuntimeError("db down")
        self.docs.append(copy.deepcopy(doc))
        self.inserted.append(copy.deepcopy(doc))

    async def find_one_and_update(self, flt, update, sort=None, return_document=None):
        candidates = [d for d in self.docs if _match_filter(d, flt)]
        if not candidates:
            return None
        if sort:
            key = sort[0][0]
            candidates.sort(key=lambda d: d.get(key))
        doc = candidates[0]
        _apply_update(doc, update)
        return copy.deepcopy(doc)

    async def update_one(self, flt, update):
        for doc in self.docs:
            if _match_filter(doc, flt):
                _apply_update(doc, update)
                return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)


def _pending_doc(**overrides):
    base = datetime(2026, 1, 1, 0, 0, 0)
    doc = {
        "eventId": "EVT1",
        "change_type": "contract.created",
        "contract_id": "CN1",
        "body": '{"a":1}',
        "status": "pending",
        "attempts": 0,
        "next_attempt_at": base - timedelta(seconds=1),
        "created_at": base - timedelta(seconds=1),
        "finished_at": None,
        "last_error": None,
        "expire_at": None,
    }
    doc.update(overrides)
    return doc


@pytest.mark.asyncio
async def test_M5_L2_enqueue_builds_exact_payload_and_document(monkeypatch):
    _activate()
    fake = FakeWebhookCollection()
    monkeypatch.setattr(wh, "whcollection", fake)
    before = utc_now_dt()
    event_id = await wh.enqueue_contract_event(
        "contract.created",
        "CN1",
        "1.2.3",
        "2026-01-01T08:00:00.000Z",
    )
    assert event_id
    assert len(fake.inserted) == 1
    doc = fake.inserted[0]
    assert doc["eventId"] == event_id
    assert doc["change_type"] == "contract.created"
    assert doc["contract_id"] == "CN1"
    assert doc["status"] == "pending"
    assert doc["attempts"] == 0
    assert doc["finished_at"] is None
    assert doc["last_error"] is None
    assert doc["expire_at"] is None
    assert isinstance(doc["created_at"], datetime)
    assert isinstance(doc["next_attempt_at"], datetime)
    assert doc["next_attempt_at"] >= before - timedelta(seconds=2)
    assert isinstance(doc["body"], str)

    payload = json.loads(doc["body"])
    assert set(payload.keys()) == {
        "eventId",
        "contractId",
        "version",
        "updatedAt",
        "changeType",
    }
    assert payload == {
        "eventId": event_id,
        "contractId": "CN1",
        "version": "1.2.3",
        "updatedAt": "2026-01-01T08:00:00.000Z",
        "changeType": "contract.created",
    }


@pytest.mark.asyncio
async def test_M5_L1_enqueue_version_missing_is_null(monkeypatch):
    _activate()
    fake = FakeWebhookCollection()
    monkeypatch.setattr(wh, "whcollection", fake)
    await wh.enqueue_contract_event("contract.updated", "CN2", None, "2026-01-01T00:00:00.000Z")
    assert json.loads(fake.inserted[0]["body"])["version"] is None


@pytest.mark.asyncio
async def test_M5_L1_enqueue_inactive_does_nothing(monkeypatch):
    wh.configure_webhooks("", "")
    fake = FakeWebhookCollection(fail_insert=True)
    monkeypatch.setattr(wh, "whcollection", fake)
    assert await wh.enqueue_contract_event("contract.created", "CN1", "1", "x") is None
    assert fake.inserted == []


@pytest.mark.asyncio
async def test_M5_L1_enqueue_never_raises_and_logs_without_secret(monkeypatch, caplog):
    _activate(url="http://example.com/path-rahasia?token=TOK", secret="SECRET-UJI")
    fake = FakeWebhookCollection(fail_insert=True)
    monkeypatch.setattr(wh, "whcollection", fake)
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        result = await wh.enqueue_contract_event(
            "contract.created", "CN1", "1.0.0", "2026-01-01T00:00:00.000Z"
        )
    assert result is None
    text = caplog.text
    assert "SECRET-UJI" not in text
    assert "path-rahasia" not in text
    assert "TOKEN" not in text


@pytest.mark.asyncio
async def test_M5_L3_retry_schedule_same_event_and_body_stops_after_six(monkeypatch, caplog):
    _activate()
    base = datetime(2026, 1, 1, 0, 0, 0)
    fake = FakeWebhookCollection([_pending_doc(next_attempt_at=base - timedelta(seconds=1))])
    calls = []

    async def fake_send(url, secret, event_id, change_type, body):
        calls.append((event_id, change_type, body))
        return 500

    monkeypatch.setattr(wh, "send_webhook", fake_send)
    expected_delays = [10, 60, 300, 1800, 7200]
    now = base
    monkeypatch.setattr(wh, "utc_now_dt", lambda: now)

    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        for index, delay in enumerate(expected_delays, start=1):
            assert await wh.process_webhook_once(now=now, collection=fake) is True
            doc = fake.docs[0]
            assert doc["attempts"] == index
            assert doc["status"] == "pending"
            assert doc["next_attempt_at"] == now + timedelta(seconds=delay)
            assert doc["last_error"] == "HTTP 500"
            now = doc["next_attempt_at"]

        assert await wh.process_webhook_once(now=now, collection=fake) is True
        doc = fake.docs[0]
        assert doc["attempts"] == 6
        assert doc["status"] == "failed"
        assert doc["last_error"] == "HTTP 500"
        assert doc["finished_at"] == now
        assert doc["expire_at"] == now + timedelta(days=30)

        assert await wh.process_webhook_once(now=now + timedelta(days=40), collection=fake) is False

    assert len(calls) == 6
    assert {c[0] for c in calls} == {"EVT1"}
    assert {c[1] for c in calls} == {"contract.created"}
    assert {c[2] for c in calls} == {'{"a":1}'}
    assert any("EVT1" in r.getMessage() and "CN1" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_M5_P2_fail_twice_then_200_marks_sent_with_same_event(monkeypatch):
    _activate()
    base = datetime(2026, 1, 1, 0, 0, 0)
    fake = FakeWebhookCollection([_pending_doc(next_attempt_at=base - timedelta(seconds=1))])
    calls = []
    responses = [500, 500, 200]

    async def fake_send(url, secret, event_id, change_type, body):
        calls.append((event_id, body))
        return responses[len(calls) - 1]

    monkeypatch.setattr(wh, "send_webhook", fake_send)
    now = base
    monkeypatch.setattr(wh, "utc_now_dt", lambda: now)
    for _ in range(3):
        assert await wh.process_webhook_once(now=now, collection=fake) is True
        now = fake.docs[0]["next_attempt_at"]

    doc = fake.docs[0]
    assert doc["status"] == "sent"
    assert doc["attempts"] == 3
    assert doc["last_error"] is None
    assert doc["finished_at"] is not None
    assert doc["expire_at"] == doc["finished_at"] + timedelta(days=30)
    assert len({c[0] for c in calls}) == 1
    assert len({c[1] for c in calls}) == 1


@pytest.mark.asyncio
async def test_M5_R2_retry_delay_counted_from_completion(monkeypatch):
    _activate()
    base = datetime(2026, 1, 1, 0, 0, 0)
    completion = base + timedelta(seconds=4)
    fake = FakeWebhookCollection([_pending_doc(next_attempt_at=base - timedelta(seconds=1))])

    async def fake_send(url, secret, event_id, change_type, body):
        return 500

    monkeypatch.setattr(wh, "send_webhook", fake_send)
    monkeypatch.setattr(wh, "utc_now_dt", lambda: completion)

    assert await wh.process_webhook_once(now=base, collection=fake) is True
    doc = fake.docs[0]
    assert doc["next_attempt_at"] == completion + timedelta(seconds=10)


@pytest.mark.asyncio
async def test_M5_R2_final_failure_timestamps_counted_from_completion(monkeypatch):
    _activate()
    base = datetime(2026, 1, 1, 0, 0, 0)
    completion = base + timedelta(seconds=4)
    fake = FakeWebhookCollection([
        _pending_doc(attempts=5, next_attempt_at=base - timedelta(seconds=1))
    ])

    async def fake_send(url, secret, event_id, change_type, body):
        return 500

    monkeypatch.setattr(wh, "send_webhook", fake_send)
    monkeypatch.setattr(wh, "utc_now_dt", lambda: completion)

    assert await wh.process_webhook_once(now=base, collection=fake) is True
    doc = fake.docs[0]
    assert doc["status"] == "failed"
    assert doc["attempts"] == 6
    assert doc["finished_at"] == completion
    assert doc["expire_at"] == completion + timedelta(days=30)


class _FailingSentUpdateCollection(FakeWebhookCollection):
    def __init__(self, docs=None, fail_times=1):
        super().__init__(docs=docs)
        self.fail_times = fail_times
        self.sent_update_attempts = 0

    async def update_one(self, flt, update):
        if update.get("$set", {}).get("status") == "sent":
            self.sent_update_attempts += 1
            if self.sent_update_attempts <= self.fail_times:
                raise RuntimeError("db putus sebentar")
        return await super().update_one(flt, update)


@pytest.mark.asyncio
async def test_M5_R2_db_failure_after_200_is_not_recorded_as_delivery_failure(monkeypatch):
    _activate()
    base = datetime(2026, 1, 1, 0, 0, 0)
    fake = _FailingSentUpdateCollection([
        _pending_doc(attempts=5, next_attempt_at=base - timedelta(seconds=1))
    ])

    async def fake_send(url, secret, event_id, change_type, body):
        return 200

    monkeypatch.setattr(wh, "send_webhook", fake_send)
    monkeypatch.setattr(wh, "utc_now_dt", lambda: base + timedelta(seconds=1))

    with pytest.raises(RuntimeError):
        await wh.process_webhook_once(now=base, collection=fake)

    doc = fake.docs[0]
    assert doc["status"] == "pending"
    assert doc["attempts"] == 6
    assert doc["last_error"] is None
    assert doc["finished_at"] is None
    assert doc["next_attempt_at"] == base + timedelta(seconds=60)


@pytest.mark.asyncio
async def test_M5_R2_db_failure_after_200_retried_after_lease(monkeypatch):
    _activate()
    base = datetime(2026, 1, 1, 0, 0, 0)
    completion = base + timedelta(seconds=1)
    fake = _FailingSentUpdateCollection([
        _pending_doc(next_attempt_at=base - timedelta(seconds=1))
    ])

    async def fake_send(url, secret, event_id, change_type, body):
        return 200

    monkeypatch.setattr(wh, "send_webhook", fake_send)
    monkeypatch.setattr(wh, "utc_now_dt", lambda: completion)

    with pytest.raises(RuntimeError):
        await wh.process_webhook_once(now=base, collection=fake)
    doc = fake.docs[0]
    assert doc["status"] == "pending"
    assert doc["attempts"] == 1
    assert doc["next_attempt_at"] == base + timedelta(seconds=60)

    retry_time = base + timedelta(seconds=60)
    assert await wh.process_webhook_once(now=retry_time, collection=fake) is True
    doc = fake.docs[0]
    assert doc["status"] == "sent"
    assert doc["attempts"] == 2
    assert doc["finished_at"] == completion
    assert doc["expire_at"] == completion + timedelta(days=30)


@pytest.mark.asyncio
async def test_M5_L3_exhausted_pending_lease_expired_marked_failed(monkeypatch):
    _activate()
    base = datetime(2026, 1, 1, 0, 0, 0)
    fake = FakeWebhookCollection([
        _pending_doc(
            attempts=6,
            next_attempt_at=base - timedelta(seconds=1),
        )
    ])
    called = False

    async def fake_send(*args, **kwargs):
        nonlocal called
        called = True
        return 200

    monkeypatch.setattr(wh, "send_webhook", fake_send)
    assert await wh.process_webhook_once(now=base, collection=fake) is False
    doc = fake.docs[0]
    assert doc["status"] == "failed"
    assert doc["finished_at"] == base
    assert doc["expire_at"] == base + timedelta(days=30)
    assert called is False


@pytest.mark.asyncio
async def test_M5_L3_worker_loop_survives_exception(monkeypatch):
    _activate()
    calls = {"n": 0}

    async def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("db putus sebentar")
        return False

    monkeypatch.setattr(wh, "process_webhook_once", flaky)
    monkeypatch.setattr(wh, "POLL_INTERVAL_SECONDS", 0.01)
    task = asyncio.create_task(wh._worker_loop())
    for _ in range(100):
        if calls["n"] >= 2:
            break
        await asyncio.sleep(0.01)

    assert not task.done()
    assert calls["n"] >= 2
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# ── Endpoint: empat titik memanggil enqueue_contract_event ───────────────────


def _base_contract(contract_number="CN-UPD-1"):
    return {
        "standard_version": "0.5.0",
        "contract_number": contract_number,
        "metadata": {
            "version": "1.0.0",
            "type": "CSV",
            "name": "Kontrak Webhook",
            "owner": "Tim Data",
            "effective_date": "2024-01-01",
            "expiry_date": "2025-12-31",
            "description": {"purpose": "Uji webhook", "usage": "private"},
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
    from app.main import app
    from fastapi import Request
    from app.core.verificator import token_verification, access_verification

    _, mocks = client
    mocks["dgr"].reset_mock()

    async def fake_user(request: Request):
        username = request.headers.get("x-test-user", "tester")
        level = "admin" if username in ("tester", "retno", "siti", "bambang") else "developer"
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


def _cursor(docs):
    cur = MagicMock()
    cur.to_list = AsyncMock(return_value=list(docs))
    return cur


@pytest.mark.asyncio
async def test_M5_L1_add_enqueues_contract_created(client, auth_bypass):
    ac, mocks = client
    mocks["dgr"].find_one.return_value = None
    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
        res = await ac.post("/datacontract/add", json=_base_contract())
    assert res.status_code == 200, res.text
    inserted = mocks["dgr"].insert_one.await_args.args[0]
    enq.assert_awaited_once_with(
        "contract.created",
        "CN-UPD-1",
        "1.0.0",
        inserted["updated_at"],
    )


@pytest.mark.asyncio
async def test_M5_L1_import_yaml_enqueues_contract_created(client, admin_bypass):
    ac, mocks = client
    mocks["dgr"].find_one.side_effect = [None, {"contract_number": "CN-UPD-1"}]
    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
        res = await ac.post(
            "/contracts/import-yaml",
            files={"file": ("t.yaml", io.BytesIO(_dump(_base_contract())), "text/yaml")},
        )
    assert res.status_code == 201, res.text
    inserted = mocks["dgr"].insert_one.call_args.args[0]
    enq.assert_awaited_once_with(
        "contract.created",
        "CN-UPD-1",
        "1.0.0",
        inserted["updated_at"],
    )


@pytest.mark.asyncio
async def test_M5_L1_admin_update_enqueues_contract_updated(client, auth_bypass):
    ac, mocks = client
    mocks["dgr"].find_one.return_value = {
        "_id": "d1",
        "contract_number": "CN-UPD-1",
        "created_by": "pembuat",
        "managers": [],
        "updated_at": "2026-01-01T00:00:00.000Z",
    }
    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
        res = await ac.put(
            "/datacontract/update",
            params={"contract_number": "CN-UPD-1"},
            json=_base_contract(),
        )
    assert res.status_code == 200, res.text
    set_doc = mocks["dgr"].update_one.await_args.args[1]["$set"]
    enq.assert_awaited_once_with(
        "contract.updated",
        "CN-UPD-1",
        "1.0.0",
        set_doc["updated_at"],
    )


def _approval_contract_change():
    return {
        "approval_id": "APR1",
        "type": "contract_change",
        "contract_number": "CN1",
        "requested_by": "dev",
        "approvers": ["retno", "siti"],
        "approvers_by_role": {"owner": ["retno"], "consumer": ["siti"]},
        "fallback_roles": [],
        "votes": [{"username": "retno", "vote": "approved"}],
        "status": "pending",
        "created_at": "2026-01-01T00:00:00",
        "resolved_at": None,
        "proposed_changes": {
            "standard_version": "0.5.0",
            "metadata": {**_base_contract()["metadata"], "version": "2.3.4"},
            "model": _base_contract()["model"],
        },
    }


@pytest.mark.asyncio
async def test_M5_L1_approved_contract_change_enqueues_contract_updated(client, auth_bypass):
    ac, mocks = client
    existing = _approval_contract_change()
    updated = {
        **existing,
        "votes": existing["votes"] + [{"username": "siti", "vote": "approved"}],
    }
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, updated])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))

    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
        res = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "siti"},
        )
    assert res.status_code == 200, res.text
    applied = mocks["dgr"].update_one.await_args.args[1]["$set"]
    enq.assert_awaited_once_with(
        "contract.updated",
        "CN1",
        "2.3.4",
        applied["updated_at"],
    )


# ── Endpoint: tidak memanggil pada jalur lain ────────────────────────────────


@pytest.mark.asyncio
async def test_M5_N5_submission_does_not_enqueue(client, auth_bypass):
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

    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
        res = await ac.put(
            "/datacontract/update",
            params={"contract_number": "CN-UPD-1"},
            json=_base_contract(),
            headers={"x-test-user": "dev"},
        )
    assert res.status_code == 200, res.text
    enq.assert_not_awaited()


@pytest.mark.asyncio
async def test_M5_N5_rejected_vote_does_not_enqueue(client, auth_bypass):
    ac, mocks = client
    record = {
        **_approval_contract_change(),
        "votes": [],
    }
    mocks["apr"].find_one = AsyncMock(return_value=record)
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))

    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
        res = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "rejected", "reason": "tidak setuju"},
            headers={"x-test-user": "retno"},
        )
    assert res.status_code == 200, res.text
    enq.assert_not_awaited()


@pytest.mark.asyncio
async def test_M5_L1_partial_vote_does_not_enqueue(client, auth_bypass):
    ac, mocks = client
    existing = {**_approval_contract_change(), "votes": []}
    updated = {
        **existing,
        "votes": [{"username": "retno", "vote": "approved"}],
    }
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, updated])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one = AsyncMock()

    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
        res = await ac.post(
            "/approval/APR1/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "retno"},
        )
    assert res.status_code == 200, res.text
    enq.assert_not_awaited()
    mocks["dgr"].update_one.assert_not_called()


@pytest.mark.asyncio
async def test_M5_L1_rule_catalog_approval_does_not_enqueue(client, auth_bypass):
    ac, mocks = client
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
    existing = {
        "approval_id": "APR_RULE",
        "type": "rule_catalog_create",
        "target_id": "min_length",
        "contract_number": None,
        "status": "pending",
        "approvers": ["bambang"],
        "approvers_by_role": {"steward": ["bambang"]},
        "fallback_roles": [],
        "votes": [],
        "proposed_changes": rule,
    }
    updated = {**existing, "votes": [{"username": "bambang", "vote": "approved"}]}
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, updated])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    catalog = AsyncMock()
    catalog.find_one = AsyncMock(return_value=None)
    catalog.insert_one = AsyncMock()

    with patch("app.main.catalogcollection", catalog), patch(
        "app.main.enqueue_contract_event", new_callable=AsyncMock
    ) as enq:
        res = await ac.post(
            "/approval/APR_RULE/vote",
            json={"vote": "approved"},
            headers={"x-test-user": "bambang"},
        )
    assert res.status_code == 200, res.text
    enq.assert_not_awaited()


@pytest.mark.asyncio
async def test_M5_L1_setup_sample_contracts_do_not_enqueue(client):
    ac, mocks = client
    mocks["usr"].find_one.return_value = None
    mocks["usr"].insert_one.return_value = None
    mocks["dgr"].insert_one.reset_mock()
    mocks["dgr"].insert_one.return_value = None

    with patch("app.main.enqueue_contract_event", new_callable=AsyncMock) as enq:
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
    assert mocks["dgr"].insert_one.await_count >= 1
    enq.assert_not_awaited()


# ── Endpoint: enqueue gagal tidak menggagalkan/me-rollback simpan ────────────


@pytest.mark.asyncio
async def test_M5_R2_main_imports_enqueue_directly_without_wrappers():
    import app.main as main_module

    assert main_module.enqueue_contract_event is wh.enqueue_contract_event
    assert not hasattr(main_module, "_queue_contract_event")


@pytest.mark.asyncio
async def test_M5_N1_enqueue_failure_keeps_add_success(client, auth_bypass, monkeypatch):
    ac, mocks = client
    _activate()
    fail = FakeWebhookCollection(fail_insert=True)
    monkeypatch.setattr(wh, "whcollection", fail)
    mocks["dgr"].find_one.return_value = None
    res = await ac.post("/datacontract/add", json=_base_contract())
    assert res.status_code == 200, res.text
    mocks["dgr"].insert_one.assert_awaited_once()
    assert fail.inserted == []


@pytest.mark.asyncio
async def test_M5_N1_enqueue_failure_does_not_rollback_vote_apply(client, auth_bypass, monkeypatch):
    ac, mocks = client
    _activate()
    fail = FakeWebhookCollection(fail_insert=True)
    monkeypatch.setattr(wh, "whcollection", fail)
    existing = _approval_contract_change()
    updated = {
        **existing,
        "votes": existing["votes"] + [{"username": "siti", "vote": "approved"}],
    }
    mocks["apr"].find_one = AsyncMock(side_effect=[existing, updated])
    mocks["apr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))
    mocks["dgr"].update_one = AsyncMock(return_value=MagicMock(modified_count=1))

    res = await ac.post(
        "/approval/APR1/vote",
        json={"vote": "approved"},
        headers={"x-test-user": "siti"},
    )
    assert res.status_code == 200, res.text
    assert fail.inserted == []
    # Hanya push vote + klaim status; tidak ada update rollback ke pending.
    assert mocks["apr"].update_one.await_count == 2
    mocks["dgr"].update_one.assert_awaited_once()
