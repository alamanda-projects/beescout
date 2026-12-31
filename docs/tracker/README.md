# Tracker Pengembangan

Tempat memulai untuk siapa pun, orang atau AI, yang melanjutkan pengembangan BeeScout.

- **Lihat status:** buka [`index.html`](index.html) di browser. Tidak perlu server atau internet.
- **Ubah status:** edit [`data.js`](data.js). Dashboard tidak perlu disentuh.

Detail masalah tetap di GitHub Issues. Tracker berisi urutan, rencana, status, dan keputusan yang ditunggu.

## Melanjutkan pekerjaan

1. Baca [`CLAUDE.md`](../../CLAUDE.md) untuk aturan teknis. Aturan ini berlaku untuk semua model dan alat, bukan hanya Claude.
2. Buka `data.js`, baca `next`, lalu pilih task berstatus `siap` paling atas yang semua `depends`-nya sudah `selesai`.
3. Baca issue di `refs`. Untuk task `private`, rinciannya di GitHub Security Advisory dan hanya bisa dibuka maintainer.
4. Ubah task menjadi `dikerjakan` dan isi `branch`.
5. Kerjakan sesuai `plan`: tulis test yang gagal, perbaiki, lalu jalankan `make test`.
6. Buka PR, isi `pr`, dan ubah status menjadi `review`.
7. Setelah PR di-merge, ubah menjadi `selesai`.

Setiap kali berhenti, walau belum selesai: perbarui `next`, `notes` di task, dan tambahkan satu baris di `log`. Tulis supaya orang yang tidak melihat percakapan Anda bisa langsung melanjutkan.

## Status

| Status | Arti |
|---|---|
| `backlog` | Belum bisa dimulai, menunggu task lain |
| `siap` | Rencana jelas, boleh diambil |
| `dikerjakan` | Ada yang mengerjakan di `branch` |
| `review` | PR terbuka, menunggu maintainer |
| `terblokir` | Menunggu keputusan di `decisions` |
| `selesai` | Sudah di-merge ke `main` |

## Aturan isi

- `refs` berisi nomor issue atau URL advisory. `pr` berisi nomor PR atau `null`.
- Repo ini publik. Task `private` hanya memuat judul umum dan tautan: jangan menulis celah, langkah reproduksi, atau dampaknya. Lihat [`SECURITY.md`](../../SECURITY.md).
- Jangan menulis password, token, atau nama akun.
- Setelah mengedit, jalankan `bash scripts/qa-tracker.sh`.
