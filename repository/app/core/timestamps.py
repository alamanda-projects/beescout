"""Format waktu UTC lebar tetap untuk `updated_at` kontrak.

Bentuk `YYYY-MM-DDTHH:MM:SS.mmmZ` (3 digit milidetik) dipilih supaya nilainya
bisa dibandingkan dan diurutkan sebagai teks, baik di database maupun klien.
Nilai UTC naif (tanpa tzinfo) selalu dibaca sebagai UTC, bukan waktu lokal.
"""

from datetime import datetime, timezone


def parse_utc(value) -> datetime | None:
    """Baca datetime / string ISO sebagai UTC naif. None bila tidak bisa."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            value = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is not None:
        try:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        except (OverflowError, ValueError):
            return None
    return value


def format_utc(value: datetime) -> str:
    """Serialisasi datetime (naif = UTC) ke `YYYY-MM-DDTHH:MM:SS.mmmZ`."""
    dt = parse_utc(value)
    if dt is None:
        raise ValueError(f"Waktu tidak valid: {value!r}")
    return dt.isoformat(timespec="milliseconds") + "Z"


def utc_now_dt() -> datetime:
    """Waktu sekarang sebagai UTC naif — panggil per request."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_now() -> str:
    """Waktu sekarang dalam format lebar tetap UTC — panggil per request."""
    return format_utc(utc_now_dt())
