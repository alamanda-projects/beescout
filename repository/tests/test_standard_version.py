"""M6 (#165) — satu angka versi standar dan penjaganya.

- `data-contract/VERSION` adalah sumber tunggal, berformat x.y.z.
- Semua rujukan runtime (kedua frontend, full.yaml, contoh add-on, converter
  ODCS) sama dengan isi VERSION.
- Pemindaian repo gagal bila ada file yang menulis nilai standard_version lain,
  dengan menyebut file:baris dan nilai yang ditemukan.
- Kontrak lama berversi lain tetap bisa disimpan tanpa diubah nilainya.
"""

import json
import os
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
VERSION_PATH = ROOT / "data-contract/VERSION"
FRONTENDS = ("frontend-admin", "frontend-user")
SAMPLE_CONTRACTS = json.loads(
    (ROOT / "repository/app/addons/sample_contracts/default.json").read_text()
)
SAMPLE = SAMPLE_CONTRACTS[0]
FULL_YAML = yaml.safe_load((ROOT / "data-contract/examples/full.yaml").read_text())

SCAN_SUFFIXES = {".md", ".yaml", ".yml", ".json", ".ts", ".tsx", ".py"}
SKIP_DIR_NAMES = {
    ".git",
    "node_modules",
    ".next",
    ".venv",
    ".claude",
    ".opencode",
    "__pycache__",
}
SKIP_REL_DIRS = {
    Path("docs/adr"),          # sejarah versi
    Path("repository/tests"),  # data uji bebas
}
EXEMPT_FILES = {
    Path("repository/file/example_data/dgrdb.dgr.json"):
        "contoh data lama berbentuk standar 0.1.0",
    Path("repository/file/postman_collection/Repository.postman_collection.json"):
        "koleksi Postman lama berbentuk standar 0.1.0",
}

# Bentuk tulisan nilai standard_version yang dijaga:
#   standard_version: X
#   "standard_version": "X"  (termasuk JSON ber-escape \"standard_version\": \"X\")
#   STANDARD_VERSION = 'X'   (termasuk DEFAULT_STANDARD_VERSION)
VERSION_PATTERNS = (
    re.compile(
        r"""(?<![A-Za-z])STANDARD_VERSION\s*=\s*['"]([0-9][0-9A-Za-z.+-]*)['"]"""
    ),
    re.compile(
        r"""\\?["']?standard_version\\?["']?\s*:\s*(?:\\?["'])?([0-9][0-9A-Za-z.+-]*)"""
    ),
)


def _expected_version() -> str:
    return VERSION_PATH.read_text().strip()


def iter_standard_version_values(root: Path, exempt_files=()):
    """Telusuri `root` dan hasilkan (path_relatif, baris, nilai) yang ditemukan."""
    root = Path(root)
    exempt = {Path(p) for p in exempt_files}
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIR_NAMES and (rel_dir / d) not in SKIP_REL_DIRS
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(root)
            if path.suffix not in SCAN_SUFFIXES or rel in exempt:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for lineno, line in enumerate(text.splitlines(), start=1):
                for pattern in VERSION_PATTERNS:
                    for match in pattern.finditer(line):
                        yield rel.as_posix(), lineno, match.group(1)


def find_version_mismatches(root: Path, expected: str, exempt_files=()):
    return [
        (rel, lineno, value)
        for rel, lineno, value in iter_standard_version_values(root, exempt_files)
        if value != expected
    ]


def test_M6_L2_version_file_is_semver_with_single_newline():
    raw = VERSION_PATH.read_text()

    assert raw.endswith("\n")
    assert raw.count("\n") == 1
    assert re.fullmatch(r"\d+\.\d+\.\d+", raw.strip())


@pytest.mark.parametrize("app", FRONTENDS)
def test_M6_P1_frontend_standard_version_matches_version_file(app):
    text = (ROOT / app / "src/types/contract.ts").read_text()
    found = re.search(r"export const STANDARD_VERSION = '([^']+)'", text)

    assert found is not None
    assert found.group(1) == _expected_version()


def test_M6_P1_examples_and_converter_match_version_file():
    expected = _expected_version()

    assert FULL_YAML["standard_version"] == expected
    assert [c["standard_version"] for c in SAMPLE_CONTRACTS] == [expected] * len(
        SAMPLE_CONTRACTS
    )

    from app.addons.converters.odcs import DEFAULT_STANDARD_VERSION

    assert DEFAULT_STANDARD_VERSION == expected


def test_M6_N1_repo_has_no_standard_version_drift():
    expected = _expected_version()
    mismatches = find_version_mismatches(ROOT, expected, EXEMPT_FILES)

    assert not mismatches, "\n".join(
        f"{rel}:{lineno}: found {value}, expected {expected}"
        for rel, lineno, value in mismatches
    )


def test_M6_N1_scanner_reports_file_line_and_value(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/guide.md").write_text(
        "# Panduan\nstandard_version: 0.4.0\n"
    )
    (tmp_path / "frontend/src/types").mkdir(parents=True)
    (tmp_path / "frontend/src/types/contract.ts").write_text(
        "export const STANDARD_VERSION = '0.3.0'\n"
    )
    (tmp_path / "data.json").write_text(
        '{\n  "standard_version": "0.2.0"\n}\n'
    )
    (tmp_path / "escaped.json").write_text(
        '{"raw": "{\\n  \\"standard_version\\": \\"0.1.0\\"\\n}"}\n'
    )
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules/ignored.json").write_text(
        '{"standard_version": "0.0.0"}\n'
    )

    mismatches = find_version_mismatches(tmp_path, "0.5.0")

    assert ("docs/guide.md", 2, "0.4.0") in mismatches
    assert ("frontend/src/types/contract.ts", 1, "0.3.0") in mismatches
    assert ("data.json", 2, "0.2.0") in mismatches
    assert ("escaped.json", 1, "0.1.0") in mismatches
    assert all("node_modules" not in rel for rel, _, _ in mismatches)


def test_M6_L2_exempt_files_still_exist():
    for rel, reason in EXEMPT_FILES.items():
        assert (ROOT / rel).exists(), f"{rel} dikecualikan karena {reason}, tetapi tidak ada"


@pytest.fixture
def admin_user(client):
    from app.main import app
    from app.core.verificator import token_verification

    _, mocks = client
    mocks["dgr"].reset_mock()

    async def fake_admin():
        return {"usr": "admin", "lvl": "admin", "sts": True}

    app.dependency_overrides[token_verification] = fake_admin
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_M6_N2_old_standard_version_contract_can_be_saved(client, admin_user):
    ac, mocks = client
    old_contract = {
        **SAMPLE,
        "standard_version": "0.1.0",
        "created_by": "pembuat",
    }
    mocks["dgr"].find_one.return_value = old_contract
    body = {
        k: v for k, v in old_contract.items() if k not in ("created_by", "approval_status")
    }

    res = await ac.put(
        "/datacontract/update",
        params={"contract_number": old_contract["contract_number"]},
        json=body,
    )

    assert res.status_code == 200, res.text
    saved = mocks["dgr"].update_one.await_args.args[1]["$set"]
    assert saved["standard_version"] == "0.1.0"
