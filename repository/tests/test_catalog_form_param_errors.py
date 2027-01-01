"""
#231 — form katalog memberi tahu isian parameter yang salah (M1-L1, M1-L2).

Frontend tidak punya test runner sendiri, jadi penjaga ini membaca sumber
ketiga halaman form katalog (admin baru, admin ubah, user baru) dan memastikan
pesan zod yang sudah ada ditampilkan di layar — skema tidak dilonggarkan.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FORMS = (
    "frontend-admin/src/app/(protected)/catalog/new/page.tsx",
    "frontend-admin/src/app/(protected)/catalog/[code]/edit/page.tsx",
    "frontend-user/src/app/(protected)/catalog/new/page.tsx",
)
PARAM_FIELDS = ("key", "label", "min_value", "max_value")
TOAST_TEXT = (
    "Ada isian yang belum valid. Periksa kembali form, termasuk bagian parameter."
)


def _flat(rel_path: str) -> str:
    """Sumber dengan spasi dirapatkan supaya pencocokan tidak peka format."""
    return re.sub(r"\s+", " ", (ROOT / rel_path).read_text())


def _shows_field_message(flat: str, field: str) -> bool:
    """Pesan per-isian: guard `?.<field> &&` lalu `<p className="text-xs text-red-500">` berisi `.message`."""
    return bool(
        re.search(
            r'\{ ?[\w?.]*?(?<![\w])'
            + re.escape(field)
            + r' ?&& ?\( ?<p className="text-xs text-red-500"> ?\{ ?[^}]*\.'
            + re.escape(field)
            + r'\.message ?\} ?</p> ?\) ?\}',
            flat,
        )
    )


@pytest.mark.parametrize("form_path", FORMS)
def test_M1_L1_param_schema_messages_unchanged(form_path):
    """Skema zod tidak diubah: pesan wajib tetap ada apa adanya."""
    src = _flat(form_path)
    for msg in (
        "Key wajib diisi",
        "Label wajib diisi",
        "Hanya huruf kecil dan underscore",
        "Harus berupa angka",
    ):
        assert msg in src, f"{form_path}: pesan skema {msg!r} hilang"


@pytest.mark.parametrize("form_path", FORMS)
def test_M1_N1_key_and_label_messages_shown_under_their_input(form_path):
    """Key dan Label kosong: "Key wajib diisi" dan "Label wajib diisi" muncul di bawah isiannya."""
    flat = _flat(form_path)
    for field in ("key", "label"):
        assert _shows_field_message(flat, field), f"{form_path}: pesan {field} tidak ditampilkan"


@pytest.mark.parametrize("form_path", FORMS)
def test_M1_N2_invalid_key_uses_schema_rule_message(form_path):
    """Key `Panjang 1` memakai pesan aturan skema, bukan pesan baru."""
    flat = _flat(form_path)
    assert "Hanya huruf kecil dan underscore" in flat
    assert _shows_field_message(flat, "key")


@pytest.mark.parametrize("form_path", FORMS)
def test_M1_N3_messages_are_scoped_per_parameter_index(form_path):
    """Pesan dibaca per indeks parameter, jadi hanya parameter yang salah yang menampilkannya."""
    flat = _flat(form_path)
    assert re.search(r"errors\.params\?\.\[ ?i ?\]", flat), (
        f"{form_path}: kesalahan parameter tidak dibaca per indeks"
    )


@pytest.mark.parametrize("form_path", FORMS)
def test_M1_L1_min_max_and_options_errors_shown(form_path):
    """min_value/max_value punya pesan sendiri; `options` (tanpa isian di layar) jadi satu baris di parameter."""
    flat = _flat(form_path)
    for field in ("min_value", "max_value"):
        assert _shows_field_message(flat, field), f"{form_path}: pesan {field} tidak ditampilkan"
    assert re.search(
        r'\.options ?&& ?\( ?<p className="text-xs text-red-500"> ?[^{<][^<]*?</p> ?\)',
        flat,
    ), f"{form_path}: kesalahan options tidak ditampilkan sebagai satu baris"


@pytest.mark.parametrize("form_path", FORMS)
def test_M1_L2_invalid_submit_shows_toast(form_path):
    """handleSubmit punya penangan kedua yang memunculkan notifikasi saat form tidak sah dikirim."""
    flat = _flat(form_path)
    assert re.search(
        r"handleSubmit\( ?onSubmit ?, ?\(\) ?=> ?\{ ?toast\.error\( ?'" + re.escape(TOAST_TEXT) + r"'",
        flat,
    ), f"{form_path}: notifikasi saat form tidak sah tidak ada"
