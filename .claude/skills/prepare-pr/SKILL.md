---
name: prepare-pr
description: Jalankan Definition of Done BeeScout lalu buka PR — tests + tsc + qa scripts + (regen postman bila perlu) + branch + commit (conventional) + PR (test plan). Pakai saat perubahan sudah siap dan user minta "buka PR", "siapkan PR", atau setelah implementasi selesai.
---

# Prepare PR (Definition of Done)

## 1. QA gauntlet — semua harus hijau dulu

**Backend tests** — pakai virtualenv di root repo:

```bash
cd repository && ../.venv/bin/python -m pytest tests/ -q
```

(`make test-backend` juga bisa dipakai, tetapi butuh `pip` yang terpasang global.)

**Frontend typecheck** (kalau FE berubah):

```bash
make test-fe-admin    # cd frontend-admin && npx tsc --noEmit
make test-fe-user     # cd frontend-user && npx tsc --noEmit
```

**QA scripts** (dua ini jalan di CI — harus exit 0):

```bash
bash scripts/qa-form-buttons.sh
bash scripts/qa-prod-readiness.sh
```

> `qa-prod-readiness.sh` bisa gagal di **lokal** karena `.env` dev (`COOKIE_SECURE=false`, `ALLOWED_ORIGINS http://`). Itu **pre-existing**, bukan regresi — di CI (tanpa `.env`) auto-skip. Laporkan apa adanya, jangan "perbaiki" .env.

**Postman** — regen HANYA bila endpoint berubah (path/method/request/response/description di `main.py` atau `repository/app/model/`):

```bash
make regen-postman   # butuh docker; commit docs/api/beescout.postman_collection.json bila ada diff
```

Penambahan logika internal/422 yang tidak mengubah OpenAPI → **tidak** perlu regen.

**CHANGELOG** — wajib untuk PR berjudul `feat`, `fix`, atau breaking: tambahkan minimal satu baris tidak kosong di bagian `[Unreleased]` `CHANGELOG.md`. CI memeriksanya lewat `scripts/check-changelog.sh` (workflow `changelog.yml`); PR yang memang tidak perlu dicatat pengguna (mis. hanya dokumen atau internal) diberi label `skip-changelog`. Jalankan pemeriksaan yang sama secara lokal:

```bash
BASE_REF=origin/main PR_TITLE="fix: ..." PR_BODY="" PR_LABELS='[]' \
  bash scripts/check-changelog.sh
```

**Dependensi** — bila `package.json`/`package-lock.json` atau `repository/infra/python/packages/*.txt` berubah, jalankan `make audit` (sama dengan job `audit-npm` dan `audit-pip` di CI) sampai hijau.

## 2. Bukti runtime (kalau perilaku UI/API berubah)

Test dan `tsc` hijau belum cukup. Jalankan `make dev`, coba perubahannya (UI: sebagai persona terdampak, lihat `docs/sdlc.md` → QA Process; API: `curl`), lalu simpan output/screenshot untuk body PR. Kalau tidak bisa dijalankan, tulis terus terang di PR beserta alasannya.

Untuk bug fix: pastikan ada test reproduksi yang gagal sebelum fix dan lulus sesudahnya.

## 3. Branch

`<type>/<issue#>-<slug>`, type ∈ `fix|feat|chore|docs|refactor`. Cabang dari `main` terbaru:

```bash
git checkout main && git pull --ff-only && git checkout -b feat/<N>-<slug>
```

## 4. Commit (conventional, body Indonesia OK)

Subject English conventional-commit. Jelaskan WHY + pendekatan (mis. "strict-write/lenient-read"). Jika agent menambahkan trailer `Co-Authored-By`, sebutkan nama model yang sebenarnya dipakai.

## 5. Review diff sendiri (sebelum push)

Maintainer review dari HP, jadi jangan mengandalkan review itu untuk menangkap hal yang bisa kamu tangkap sendiri. Ikuti `AGENTS.md` — Definition of Done, konvensi Backend/Frontend, dan bagian "Bug fix, self-review, and runtime evidence". Baca `git diff main...HEAD` utuh, cek:

- **Correctness**: edge case, jalur error, apakah test-nya benar-benar menguji perubahan ini.
- **Keterbacaan**: nama jelas, tidak ada sisa debug / kode mati, tidak ada perubahan di luar scope.
- **Arsitektur**: mengikuti pola yang ada, tidak menduplikasi helper.
- **Security**: validasi input, role gating, tidak ada secret.
- **Performa**: query tanpa batas, N+1.

Temuan diperbaiki (commit lagi) sebelum push. Yang sengaja dibiarkan, tulis di body PR.

## 6. PR

```bash
git push -u origin <branch>
gh pr create --base main --title "<conventional title>" --body "<...>"
```

Body wajib memuat:
- Ringkasan + **pendekatan** (kalau menyimpang dari draft audit, jelaskan kenapa).
- **`Closes #N`** kalau issue tuntas; **`Refs #N`** kalau masih ada fase tersisa.
- Test plan checklist (hasil QA di atas, termasuk catatan qa-prod-readiness bila relevan).
- **AI Usage Disclosure** sesuai template PR.

## 7. Merge

Squash-merge only (default repo); branch dihapus saat merge. **Jangan merge sendiri** kecuali maintainer eksplisit minta. Bila branch protection memblok dan maintainer (admin) sudah memerintahkan merge:

```bash
gh pr merge <N> --squash --delete-branch --admin   # --admin hanya atas instruksi eksplisit; laporkan transparan
```

Setelah merge → jalankan `cleanup-branches`.
