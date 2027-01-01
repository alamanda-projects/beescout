"""
#232 — Menu samping di layar HP.

Skenario M1 yang bisa diverifikasi langsung dari sumber kedua frontend.
Perilaku di peramban (lebar nyata, fokus, Tab) tetap diuji QA.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APPS = ("frontend-admin", "frontend-user")


def _read(app: str, *parts: str) -> str:
    return (ROOT / app / "src" / Path(*parts)).read_text()


def _sidebar(app: str) -> str:
    return _read(app, "components/layout/sidebar.tsx")


def _header(app: str) -> str:
    return _read(app, "components/layout/header.tsx")


def _layout(app: str) -> str:
    return _read(app, "app/(protected)/layout.tsx")


@pytest.mark.parametrize("app", APPS)
def test_m1_p1_menu_tersembunyi_di_layar_sempit(app):
    sidebar = _sidebar(app)
    # Di bawah md: display:none. Di md ke atas: tetap flex seperti sebelumnya.
    assert "'hidden md:flex'" in sidebar
    # Isi halaman mengisi seluruh lebar layar di HP: padding ikut mengecil.
    assert "flex-1 overflow-y-auto p-4 md:p-6" in _layout(app)


def test_m1_p1_kerangka_muat_admin_tanpa_kotak_menu():
    layout = _layout("frontend-admin")
    assert "hidden md:block w-60 bg-slate-900 shrink-0" in layout


@pytest.mark.parametrize("app", APPS)
def test_m1_p3_tampilan_desktop_tidak_berubah(app):
    sidebar = _sidebar(app)
    assert "w-60" in sidebar
    # Panel di layar sempit tidak menggeser layout di md ke atas.
    assert "md:static" in sidebar
    assert "hidden md:flex" in sidebar
    # Header: tombol menu hanya untuk layar sempit.
    header = _header(app)
    assert "md:hidden" in header
    # main md ke atas tetap p-6.
    assert "p-4 md:p-6" in _layout(app)


def test_m1_p3_bingkai_merah_admin_tetap_ada():
    layout = _layout("frontend-admin")
    assert "border-8 border-red-600" in layout


@pytest.mark.parametrize("app", APPS)
def test_m1_n1_tautan_menu_tidak_terjangkau_saat_tertutup(app):
    sidebar = _sidebar(app)
    # Tertutup berarti benar-benar display:none, bukan sekadar digeser keluar layar.
    assert "'hidden md:flex'" in sidebar
    assert "translate-x" not in sidebar


@pytest.mark.parametrize("app", APPS)
def test_m1_p2_pindah_halaman_menutup_panel(app):
    layout = _layout(app)
    assert "usePathname" in layout
    assert re.search(r"useEffect\(\(\) => \{\s*setMenuOpen\(false\)\s*\}, \[pathname\]\)", layout)
    sidebar = _sidebar(app)
    # Tautan menu menutup panel tanpa merebut fokus (halaman sedang berpindah).
    assert "onClick={() => onClose(false)}" in sidebar


@pytest.mark.parametrize("app", APPS)
def test_m1_n2_tiga_cara_menutup_dan_fokus_kembali(app):
    sidebar = _sidebar(app)
    assert 'aria-label="Tutup menu"' in sidebar
    assert "onClose(true)" in sidebar
    # Area gelap di belakang panel menutup menu saat diklik.
    assert "bg-black/50" in sidebar
    assert re.search(r"bg-black/50[^>]*onClick|onClick[^>]*bg-black/50", sidebar, re.S)
    # Escape menutup menu.
    assert "event.key === 'Escape'" in sidebar
    # Fokus dikembalikan ke tombol menu di header.
    layout = _layout(app)
    assert "menuButtonRef" in layout
    assert "menuButtonRef.current?.focus()" in layout


@pytest.mark.parametrize("app", APPS)
def test_m1_n3_melebar_ke_desktop_menutup_panel(app):
    layout = _layout(app)
    assert "matchMedia('(min-width: 768px)')" in layout
    assert "setMenuOpen(false)" in layout
    # Latar gelap tidak pernah tampil di md ke atas.
    assert "md:hidden" in _sidebar(app)


@pytest.mark.parametrize("app", APPS)
def test_m1_tombol_menu_di_kiri_header(app):
    header = _header(app)
    assert 'aria-label="Buka menu"' in header
    assert "aria-expanded={menuOpen}" in header
    assert "aria-controls={SIDEBAR_ID}" in header
    assert re.search(r"import \{[^}]*\bMenu\b[^}]*\} from 'lucide-react'", header)
    assert re.search(r'<button\b[^>]*\btype="button"', header, re.S)


@pytest.mark.parametrize("app", APPS)
def test_m1_status_di_layout_dan_satu_sidebar(app):
    layout = _layout(app)
    assert layout.count("<Sidebar") == 1
    assert "useState(false)" in layout
    assert "<Sidebar open={menuOpen} onClose={closeMenu} />" in layout
    header_tag = re.search(r"<Header[^>]*/>", layout, re.S).group(0)
    assert "menuOpen={menuOpen}" in header_tag
    assert "onOpenMenu={openMenu}" in header_tag
    assert "menuButtonRef={menuButtonRef}" in header_tag
    # Satu Sidebar = satu permintaan data persetujuan di admin.
    if app == "frontend-admin":
        assert _sidebar(app).count("useQuery(") == 1


@pytest.mark.parametrize("app", APPS)
def test_m1_fokus_masuk_dan_terkurung_di_panel(app):
    sidebar = _sidebar(app)
    assert "document.activeElement" in sidebar
    assert "event.key !== 'Tab'" in sidebar
    assert "closeButtonRef.current?.focus()" in sidebar
