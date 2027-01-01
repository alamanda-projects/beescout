# Panduan Rilis BeeScout

Untuk **maintainer** yang pertama kali merilis BeeScout. Hanya maintainer yang boleh membuat tag dan GitHub Release (lihat [GOVERNANCE.md](../GOVERNANCE.md)).

Versi aplikasi memakai git tag `vX.Y.Z`; repository ini belum punya tag dan rilis pertama mengikuti penomoran milestone di [docs/sdlc.md](sdlc.md) tahap 7 (mulai 0.1, mis. `v0.1.0`). Versi ini berbeda dari [`data-contract/VERSION`](../data-contract/VERSION) yang menandai versi standar data contract, bukan versi aplikasi.

BeeScout di-self-host dengan Docker Compose; rollout bertahap berbasis persentase pengguna dan feature flag umumnya tidak berlaku di sini.

## Aturan berhenti

- **Satu gerbang gagal = rilis berhenti.** Jangan membuat tag.
- Tidak ada pengecualian "nanti diperbaiki" dan tidak ada gerbang yang boleh dilewati.
- Perbaiki lewat PR, merge, lalu **ulangi dari gerbang pertama**. Jangan melanjutkan dari gerbang yang gagal.

## Gerbang sebelum tag

Jalankan berurutan di `main`. Semuanya harus lulus sebelum langkah rilis dimulai.

### 1. `main` bersih dan sama dengan `origin/main`

```bash
git switch main
git fetch origin --prune
git status --short
git rev-parse HEAD origin/main
```

**Hasil yang diharapkan**: `git status --short` kosong; dua hash yang dicetak sama.

**Bila gagal: berhenti, jangan membuat tag.** Pastikan perubahan ada di branch PR, selesaikan sampai `main` bersih dan sinkron dengan `origin/main`, lalu ulangi dari gerbang 1.

### 2. Semua job CI di commit itu hijau

```bash
gh run list --workflow ci.yml --branch main --limit 1
gh run view <run-id> --exit-status
```

**Hasil yang diharapkan**: run terbaru untuk commit di `main` berstatus `success` dan perintah `gh run view` keluar dengan kode 0 (semua job di `ci.yml`, termasuk matriks `docker-build` dan audit, hijau). Workflow `changelog.yml` hanya berjalan di PR; periksa statusnya lewat `gh pr checks <nomor-PR>` pada PR terakhir sebelum merge.

**Bila gagal: berhenti, jangan membuat tag.** Perbaiki lewat PR, merge, lalu ulangi dari gerbang 1.

### 3. `make test`

```bash
make test
# bila pip/pytest hanya ada di venv root repo:
PATH="$PWD/.venv/bin:$PATH" make test
```

**Hasil yang diharapkan**: seluruh test backend dan kedua typecheck frontend lulus, diakhiri `All tests passed.`

**Bila gagal: berhenti, jangan membuat tag.** Perbaiki test atau kodenya lewat PR, merge, lalu ulangi dari gerbang 1.

### 4. `make audit`

```bash
make audit
```

**Hasil yang diharapkan**: `npm audit --audit-level=high` untuk kedua frontend dan `pip-audit` untuk `stdpack.txt`/`addpack.txt` keluar dengan kode 0 tanpa temuan high/critical.

**Bila gagal: berhenti, jangan membuat tag.** Perbarui paket terdampak lewat PR (atau lewat PR Dependabot yang sesuai), merge, lalu ulangi dari gerbang 1.

### 5. `scripts/qa-*.sh` yang dijalankan CI

```bash
bash scripts/qa-form-buttons.sh
bash scripts/qa-prod-readiness.sh
```

**Hasil yang diharapkan**: keduanya keluar dengan kode 0. Di laptop dengan `.env` dev lokal, `qa-prod-readiness.sh` boleh gagal hanya pada cek `COOKIE_SECURE` dan `ALLOWED_ORIGINS` (nilai dev `false`/`http://`); pastikan `.env` produksi sudah sesuai [docs/deploy-production.md](deploy-production.md) bagian 4. Temuan lain tetap dihitung gagal.

**Bila gagal: berhenti, jangan membuat tag.** Perbaiki lewat PR, merge, lalu ulangi dari gerbang 1.

### 6. `docker compose build`

```bash
docker compose build
```

**Hasil yang diharapkan**: build image `backend`, `frontend-admin`, `frontend-user`, dan `nginx` semuanya sukses.

**Bila gagal: berhenti, jangan membuat tag.** Perbaiki Dockerfile atau dependensinya lewat PR, merge, lalu ulangi dari gerbang 1.

### 7. `CHANGELOG.md` bagian `[Unreleased]` tidak kosong

```bash
awk '/^## \[Unreleased\]/{f=1;next} /^## \[/{f=0} f && NF' CHANGELOG.md
```

**Hasil yang diharapkan**: tampil minimal satu baris entri (di bawah `### Added`/`Changed`/`Fixed`/`Security` dan seterusnya) yang mewakili perubahan rilis ini.

**Bila gagal atau ada perubahan yang belum tercatat: berhenti, jangan membuat tag.** Lengkapi `[Unreleased]` lewat PR, merge, lalu ulangi dari gerbang 1.

### 8. Tidak ada advisory keamanan yang masih menunggu patch

Cek **privat** di GitHub: halaman keamanan repository (Dependabot alerts dan Security advisories, termasuk laporan kerentanan privat). Jangan menulis rinciannya di issue, PR, commit, atau catatan rilis sebelum rilis terbit. `make audit` di gerbang 4 hanya memeriksa advisory paket yang dikenal.

**Hasil yang diharapkan**: tidak ada advisory atau laporan kerentanan terbuka yang belum ditambal. Advisory yang sudah ditambal dan ter-merge tidak menghalangi.

**Bila ada yang masih menunggu patch: berhenti, jangan membuat tag.** Tangani sesuai [SECURITY.md](../SECURITY.md) (koordinasi privat), merge tambalan lewat PR, lalu ulangi dari gerbang 1.

### 9. Migrasi yang harus dijalankan pengguna sudah disebut

```bash
grep -nE '^(migrate-[a-z0-9-]+|dedupe-contracts):' Makefile
```

**Hasil yang diharapkan**: setiap migrasi yang wajib dijalankan pengguna pada rilis ini (target `migrate-*`/`dedupe-contracts` yang relevan dengan perubahan di `[Unreleased]`) disebut dengan perintah `make`-nya di catatan rilis/`CHANGELOG.md`, termasuk sifat dry-run bawaan dan `APPLY=1` untuk menjalankannya. Bila rilis memuat migrasi, catatan rilis juga wajib menyebut **backup database sebelum migrasi** dan **cara kembali ke versi lama** (tag stabil sebelumnya dan restore dump bila data berubah), sesuai bagian [Membatalkan rilis](#5-membatalkan-rilis).

**Bila ada migrasi yang belum disebut, atau backup dan cara kembali ke versi lama tidak tercantum: berhenti, jangan membuat tag.** Tambahkan ke `CHANGELOG.md`/catatan rilis lewat PR, merge, lalu ulangi dari gerbang 1.

### 10. Uji coba per persona

```bash
make dev
```

Jalankan skenario **QA Process — Persona-Based Smoke Test** di [docs/sdlc.md](sdlc.md#qa-process--persona-based-smoke-test): Pak Bambang (`root`), Bu Retno (`admin`), Mas Dimas (`developer`), Mbak Indah (`business_user`).

**Hasil yang diharapkan**: semua skenario persona lulus tanpa friction baru.

**Bila gagal: berhenti, jangan membuat tag.** Catat temuannya, perbaiki lewat PR, merge, lalu ulangi dari gerbang 1.

## Langkah rilis

Semua gerbang di atas sudah hijau.

### 1. Pindahkan `[Unreleased]` ke versi bertanggal (lewat PR)

1. Di `CHANGELOG.md`, pindahkan isi `[Unreleased]` ke bagian baru `## [X.Y.Z] - YYYY-MM-DD`; sisakan `## [Unreleased]` kosong di atasnya untuk perubahan berikutnya.
2. Bila perlu, perbarui [ROADMAP.md](../ROADMAP.md) ("Now" → "Done").
3. Buka PR ke `main`, tunggu CI hijau dan review sesuai [GOVERNANCE.md](../GOVERNANCE.md), lalu squash-merge (hanya maintainer yang merge).

### 2. Tunggu CI hijau di commit hasil merge, lalu tag

Sebelum membuat tag, pastikan CI di commit hasil merge CHANGELOG sudah hijau — perintah yang sama dengan gerbang 2:

```bash
gh run list --workflow ci.yml --branch main --limit 1
gh run view <run-id> --exit-status
```

**Bila merah: berhenti, jangan membuat tag, dan kembali ke gerbang 1.** Perbaiki lewat PR, merge, lalu ulangi dari gerbang pertama.

Setelah CI hijau dan `main` sudah berisi commit hasil merge:

```bash
git switch main
git pull --ff-only
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
```

Pastikan tag menunjuk commit hasil merge: `git rev-parse vX.Y.Z^{commit}` harus sama dengan `git rev-parse HEAD` (yang juga sudah dicek sama dengan `origin/main`).

### 3. GitHub Release dari CHANGELOG

Buat GitHub Release untuk tag `vX.Y.Z` (GitHub → Releases → Draft a new release), judul `vX.Y.Z`, dan isi catatan rilis disalin dari bagian `[X.Y.Z]` di `CHANGELOG.md`. Bisa juga lewat CLI:

```bash
gh release create vX.Y.Z --title "vX.Y.Z" --notes "<isi bagian [X.Y.Z] dari CHANGELOG.md>"
```

### 4. Cek sesudah deploy

Ikuti [docs/deploy-production.md](deploy-production.md): prosedur deploy (`make up`), verifikasi `docker compose ps` dan health check, lalu checklist Go-Live untuk instance baru. Untuk instance yang sudah berjalan, terapkan migrasi yang disebut di catatan rilis **setelah backup** (lihat bagian berikut).

### 5. Membatalkan rilis

- **Backup database sebelum migrasi.** Sebelum menjalankan migrasi apa pun di data produksi, ambil dump sesuai [docs/deploy-production.md](deploy-production.md#7-mongodb-hardening):
  ```bash
  docker exec beescout-db-1 mongodump --archive --gzip \
    --uri "mongodb://$MONGODB_USER:$MONGODB_PASS@localhost:27017/$MONGODB_DB?authSource=admin" \
    > backup-$(date +%F).archive.gz
  ```
- **Kembali ke tag sebelumnya.** Ikuti bagian Rollback di [docs/deploy-production.md](deploy-production.md#rollback): checkout tag stabil sebelumnya lalu `make up`. Bila rilis menjalankan migrasi yang mengubah data, restore dump pra-migrasi (`mongorestore --archive --gzip`).
- Jangan menimpa atau menghapus tag yang sudah terbit; rilis perbaikan dibuat sebagai versi baru setelah melewati gerbang lagi.
