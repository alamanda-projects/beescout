# CI/CD & Testing

BeeScout menggunakan alur kerja otomatis untuk memastikan kualitas kode dan stabilitas sistem sebelum perubahan digabungkan ke branch utama.

## 🧪 Testing Lokal

Sangat disarankan untuk menjalankan test secara lokal sebelum membuat Pull Request.

### Backend (Python/FastAPI)
Menggunakan `pytest` dan `httpx` untuk simulasi API calls.
```bash
make test-backend
```

### Frontend (Next.js/TypeScript)
Menggunakan `tsc` untuk pengecekan tipe statis.
```bash
make test-fe-admin
make test-fe-user
```

### Full Test Suite
Menjalankan semua test backend dan frontend sekaligus.
```bash
make test
```

## 🚀 GitHub Actions

Setiap Push dan Pull Request ke branch `main` akan memicu workflow otomatis:
1. **Linting**: Pengecekan gaya penulisan kode.
2. **Testing**: Menjalankan seluruh test suite di lingkungan Docker terisolasi.
3. **Build Check**: Memastikan Docker image dapat di-build tanpa error.

## 📝 Pemeriksaan CHANGELOG

Workflow terpisah [`.github/workflows/changelog.yml`](../.github/workflows/changelog.yml) berjalan pada setiap PR ke `main` dan memeriksa apakah `CHANGELOG.md` perlu diperbarui:

- Wajib bila judul PR bertipe `feat` atau `fix` (huruf besar/kecil dan scope apa pun), atau bertanda `!` sebelum titik dua, atau isi PR memuat baris yang diawali `BREAKING CHANGE:`.
- Terpenuhi bila PR menambah minimal satu baris tidak kosong di bagian `[Unreleased]` `CHANGELOG.md`.
- Label `skip-changelog` (cocok persis) meluluskan PR yang memang tidak perlu dicatat pengguna.
- Judul yang bukan conventional commit lulus dengan peringatan.

Jalankan pemeriksaan yang sama secara lokal dari root repo:

```bash
BASE_REF=origin/main PR_TITLE="fix: perbaiki tombol simpan" PR_BODY="" PR_LABELS='[]' \
  bash scripts/check-changelog.sh
```

## 🛠️ Linting & Formatting

Kami menggunakan:
- **Backend**: `flake8` atau `ruff` (cek `Makefile`).
- **Frontend**: `eslint` dan `prettier`.

Pastikan tidak ada error linting dengan menjalankan:
```bash
# Menjalankan linting (jika dikonfigurasi di Makefile)
make lint
```
