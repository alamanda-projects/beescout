#!/usr/bin/env bash
# Cek apakah PR wajib memperbarui CHANGELOG.md bagian [Unreleased].
#
# Aturan:
#   - Wajib bila judul PR bertipe `feat` atau `fix` (huruf besar/kecil dan
#     scope apa pun), atau ada `!` sebelum titik dua pada tipe apa pun, atau
#     isi PR punya baris yang diawali `BREAKING CHANGE:`.
#   - Terpenuhi bila diff terhadap BASE menambah minimal satu baris tidak
#     kosong di dalam bagian [Unreleased] CHANGELOG.md.
#   - Label `skip-changelog` (cocok persis) meluluskan dengan keterangan.
#   - Judul yang bukan conventional commit lulus dengan peringatan.
#
# Input lewat environment (jangan lewat interpolasi shell):
#   PR_TITLE, PR_BODY, PR_LABELS (JSON array nama label), BASE_REF (opsional).
#
# Jalankan dari root repo:
#   bash scripts/check-changelog.sh
#
# Exit 0 bila lulus, 1 bila CHANGELOG belum diperbarui, 2 bila git gagal.

set -u

# ── Sanitasi input untuk ditampilkan ─────────────────────────────────────────
# Judul bisa berisi baris baru atau `::error::` / `::set-output` — jangan pernah
# dicetak mentah dengan cara yang bisa dibaca sebagai workflow command.
safe_text() {
  printf '%s' "$1" | tr '\r\n\t' '   ' | sed 's/::/\\:\\:/g'
}

PR_TITLE="${PR_TITLE:-}"
PR_BODY="${PR_BODY:-}"
PR_LABELS="${PR_LABELS:-}"
BASE_REF="${BASE_REF:-}"
SAFE_TITLE="$(safe_text "$PR_TITLE")"

echo "── Cek CHANGELOG ───────────────────────────────────────────────"

# ── BASE harus ada — jangan pernah lulus diam-diam bila git gagal ───────────
BASE="${BASE_REF:-HEAD^1}"
if ! BASE_SHA="$(git rev-parse --verify --quiet "${BASE}^{commit}" 2>/dev/null)"; then
  echo "✗ Gagal membaca BASE '${BASE}' dari repository git." >&2
  echo "  Pastikan dijalankan di dalam repo dengan riwayat cukup (workflow memakai fetch-depth: 2)," >&2
  echo "  atau set BASE_REF ke commit/branch pembanding." >&2
  exit 2
fi

# ── Label skip-changelog (cocok persis) ──────────────────────────────────────
has_skip_label=0
if [ -n "$PR_LABELS" ]; then
  if printf '%s' "$PR_LABELS" | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(1)
if isinstance(data, list) and any(isinstance(x, str) and x == "skip-changelog" for x in data):
    sys.exit(0)
sys.exit(1)
' 2>/dev/null; then
    has_skip_label=1
  fi
fi

if [ "$has_skip_label" -eq 1 ]; then
  echo "✓ Label skip-changelog ditemukan — pemeriksaan CHANGELOG dilewati."
  echo "  Judul: ${SAFE_TITLE}"
  exit 0
fi

# ── Judul conventional commit ────────────────────────────────────────────────
# Hanya baris pertama judul yang dianggap judul conventional.
FIRST_LINE="${PR_TITLE%%$'\n'*}"
CONVENTIONAL_RE='^([A-Za-z][A-Za-z0-9_-]*)(\([^)]*\))?(!)?:[[:space:]]+[^[:space:]]'

if [[ "$FIRST_LINE" =~ $CONVENTIONAL_RE ]]; then
  TITLE_TYPE="${BASH_REMATCH[1]}"
  TITLE_BANG="${BASH_REMATCH[3]}"
  TYPE_LOWER="$(printf '%s' "$TITLE_TYPE" | tr '[:upper:]' '[:lower:]')"
else
  echo "! Judul PR bukan conventional commit: ${SAFE_TITLE}"
  echo "  Pemeriksaan CHANGELOG dilewati. Contoh judul yang benar:"
  echo "    feat(contract): tambah filter domain pada daftar kontrak"
  echo "    fix(ui): perbaiki tombol simpan yang tidak menampilkan pesan"
  exit 0
fi

# ── Apakah PR wajib mengubah CHANGELOG? ─────────────────────────────────────
REASON=""
if [ "$TYPE_LOWER" = "feat" ] || [ "$TYPE_LOWER" = "fix" ]; then
  REASON="judul bertipe ${TITLE_TYPE}"
elif [ -n "$TITLE_BANG" ]; then
  REASON="judul bertanda breaking '!'"
else
  body_lower="$(printf '%s' "$PR_BODY" | tr -d '\r')"
  if printf '%s\n' "$body_lower" | grep -q '^BREAKING CHANGE:'; then
    REASON="isi PR memuat baris BREAKING CHANGE:"
  fi
fi

if [ -z "$REASON" ]; then
  echo "✓ PR tidak wajib memperbarui CHANGELOG (bukan feat/fix/breaking)."
  echo "  Judul: ${SAFE_TITLE}"
  exit 0
fi

if [ ! -f CHANGELOG.md ]; then
  echo "✗ CHANGELOG.md tidak ditemukan di direktori kerja." >&2
  exit 1
fi

# ── Rentang baris bagian [Unreleased] di CHANGELOG saat ini ──────────────────
START="$(grep -n '^## \[Unreleased\]' CHANGELOG.md | head -n 1 | cut -d: -f1)"
if [ -z "$START" ]; then
  echo "✗ Bagian '## [Unreleased]' tidak ditemukan di CHANGELOG.md." >&2
  echo "  Tambahkan bagian tersebut, lalu isi entri perubahan di dalamnya." >&2
  exit 1
fi

END="$(awk -v s="$START" 'NR > s && /^## \[/ { print NR - 1; exit }' CHANGELOG.md)"
if [ -z "$END" ]; then
  END="$(wc -l < CHANGELOG.md | tr -d ' ')"
fi

# ── Ada tambahan baris tidak kosong di dalam [Unreleased]? ───────────────────
if git --no-pager diff --no-color --unified=0 "$BASE_SHA" -- CHANGELOG.md 2>/dev/null | awk -v start="$START" -v end="$END" '
  /^@@ / {
    split($3, a, ",")
    n = substr(a[1], 2) + 0
    next
  }
  /^\+/ && !/^\+\+\+/ {
    line = substr($0, 2)
    if (n > start && n <= end && line ~ /[^[:space:]]/) {
      found = 1
    }
    n++
    next
  }
  /^-/ { next }
  { if (n > 0) n++ }
  END { exit(found ? 0 : 1) }
'; then
  echo "✓ CHANGELOG.md menambah entri di bagian [Unreleased] (${REASON})."
  echo "  Judul: ${SAFE_TITLE}"
  exit 0
fi

# ── Gagal — beri petunjuk perbaikan ─────────────────────────────────────────
echo "✗ CHANGELOG.md belum diperbarui."
echo "  PR ini wajib menambah minimal satu baris baru yang tidak kosong di bagian [Unreleased]"
echo "  CHANGELOG.md karena ${REASON}."
echo "  Contoh entri yang bisa ditambahkan di bawah '## [Unreleased]':"
echo "    ### Fixed"
echo "    - **Perbaikan singkat** (#123): apa yang rusak dan apa yang berubah bagi pengguna."
echo "  Bila perubahan ini memang tidak perlu dicatat (mis. hanya dokumen/internal),"
echo "  tambahkan label skip-changelog pada PR (harus cocok persis)."
echo "  Judul: ${SAFE_TITLE}"
exit 1
