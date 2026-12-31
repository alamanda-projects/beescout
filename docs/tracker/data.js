// Sumber data tracker. Isinya harus JSON valid setelah "=". Panduan: README.md di folder ini.
window.TRACKER = {
  "project": "BeeScout",
  "updated": "2026-12-31 14:43",
  "goal": "Menutup semua temuan QA 31 Desember 2026, lalu membuktikannya dengan QA ulang sebelum rilis pertama.",
  "baseline": {
    "commit": "90efb40",
    "scenarios": 83,
    "passed": 33,
    "failed": 50
  },
  "next": "Tinjau PR dengan urutan #189, #190, #192, #191, #194, #198, #193, #196, #195, #197, lalu #199. QA ulang 108 skenario sedang berjalan di branch gabungan.",
  "milestones": [
    {
      "id": "M0",
      "title": "Tracker",
      "goal": "Status dan rencana bisa dilanjutkan siapa pun dari repo."
    },
    {
      "id": "M1",
      "title": "Akses dan login",
      "goal": "Pengerasan akses akun dan login."
    },
    {
      "id": "M2",
      "title": "Daftar user",
      "goal": "Halaman Users stabil dan hanya berisi user."
    },
    {
      "id": "M3",
      "title": "Ganti akun",
      "goal": "Pengerasan sesi di kedua app."
    },
    {
      "id": "M4",
      "title": "Import YAML",
      "goal": "File YAML yang salah dijawab dengan pesan yang jelas."
    },
    {
      "id": "M5",
      "title": "Integritas data",
      "goal": "Data yang salah ditolak di semua jalur tulis."
    },
    {
      "id": "M6",
      "title": "SA key",
      "goal": "Pembuatan key aman dan statusnya benar."
    },
    {
      "id": "M7",
      "title": "Kejelasan UI",
      "goal": "UI hanya menawarkan aksi yang bisa dilakukan."
    },
    {
      "id": "M8",
      "title": "Dependency",
      "goal": "Tidak ada kerentanan high atau critical yang berdampak."
    },
    {
      "id": "M9",
      "title": "QA ulang",
      "goal": "Skenario lama lulus dan skenario ekstrem baru tidak menjatuhkan aplikasi."
    }
  ],
  "tasks": [
    {
      "id": "T00",
      "milestone": "M0",
      "title": "Tracker, dashboard, dan panduan serah terima",
      "status": "review",
      "priority": "P1",
      "refs": [],
      "branch": "docs/dev-tracker",
      "pr": 189,
      "depends": [],
      "private": false,
      "plan": [
        "Data status di docs/tracker/data.js",
        "Dashboard milestone, mindmap, dan kanban",
        "Panduan untuk orang dan AI",
        "Cek otomatis scripts/qa-tracker.sh"
      ],
      "acceptance": [
        "Dashboard terbuka langsung dari file tanpa server",
        "CLAUDE.md dan README menunjuk ke tracker"
      ],
      "notes": "",
      "updated": "2026-12-31"
    },
    {
      "id": "T01",
      "milestone": "M1",
      "title": "Pengerasan akses akun dan SA key",
      "status": "review",
      "priority": "P0",
      "refs": [
        "https://github.com/alamanda-projects/beescout/security/advisories/GHSA-3phx-cxqp-pfw6"
      ],
      "branch": "fix/access-login-hardening",
      "pr": 190,
      "depends": [],
      "private": true,
      "plan": [
        "Rencana rinci ada di advisory (hanya maintainer). Tanpa akses? Minta ke maintainer, jangan menebak di issue publik."
      ],
      "acceptance": [
        "Kriteria di advisory terpenuhi",
        "Test regresi backend lulus"
      ],
      "notes": "Satu PR dengan T02.",
      "updated": "2026-12-31"
    },
    {
      "id": "T02",
      "milestone": "M1",
      "title": "Pengerasan validasi login",
      "status": "review",
      "priority": "P0",
      "refs": [
        "https://github.com/alamanda-projects/beescout/security/advisories/GHSA-3v4x-xr8q-96m5"
      ],
      "branch": "fix/access-login-hardening",
      "pr": 190,
      "depends": [],
      "private": true,
      "plan": [
        "Rencana rinci ada di advisory (hanya maintainer). Tanpa akses? Minta ke maintainer, jangan menebak di issue publik."
      ],
      "acceptance": [
        "Kriteria di advisory terpenuhi",
        "Test regresi backend lulus"
      ],
      "notes": "Satu PR dengan T01.",
      "updated": "2026-12-31"
    },
    {
      "id": "T03",
      "milestone": "M2",
      "title": "Halaman Users putih saat mencari",
      "status": "review",
      "priority": "P1",
      "refs": [
        183
      ],
      "branch": "fix/183-users-page",
      "pr": 192,
      "depends": [],
      "private": false,
      "plan": [
        "Tampilkan hanya entri bertipe user",
        "Pencarian tahan nilai kosong",
        "Pindahkan setState dari render ke useEffect"
      ],
      "acceptance": [
        "Pencarian tidak membuat halaman putih",
        "Console /users bersih"
      ],
      "notes": "",
      "updated": "2026-12-31"
    },
    {
      "id": "T04",
      "milestone": "M2",
      "title": "Pengerasan daftar user",
      "status": "review",
      "priority": "P2",
      "refs": [
        "https://github.com/alamanda-projects/beescout/security/advisories/GHSA-jvhc-r84p-4jr2"
      ],
      "branch": "fix/183-users-page",
      "pr": 192,
      "depends": [],
      "private": true,
      "plan": [
        "Rencana rinci ada di advisory (hanya maintainer). Tanpa akses? Minta ke maintainer, jangan menebak di issue publik."
      ],
      "acceptance": [
        "Kriteria di advisory terpenuhi"
      ],
      "notes": "Satu PR dengan T03.",
      "updated": "2026-12-31"
    },
    {
      "id": "T05",
      "milestone": "M3",
      "title": "Pengerasan sesi di browser",
      "status": "review",
      "priority": "P0",
      "refs": [
        "https://github.com/alamanda-projects/beescout/security/advisories/GHSA-jfph-7v8p-w29h"
      ],
      "branch": "fix/browser-session-hardening",
      "pr": 191,
      "depends": [],
      "private": true,
      "plan": [
        "Rencana rinci ada di advisory (hanya maintainer). Tanpa akses? Minta ke maintainer, jangan menebak di issue publik."
      ],
      "acceptance": [
        "Kriteria di advisory terpenuhi di kedua app",
        "Bukti browser sebelum dan sesudah"
      ],
      "notes": "",
      "updated": "2026-12-31"
    },
    {
      "id": "T06",
      "milestone": "M4",
      "title": "Pengerasan unggah YAML",
      "status": "review",
      "priority": "P1",
      "refs": [
        "https://github.com/alamanda-projects/beescout/security/advisories/GHSA-r97x-w4gx-2x86"
      ],
      "branch": "fix/185-yaml-import",
      "pr": 194,
      "depends": [],
      "private": true,
      "plan": [
        "Rencana rinci ada di advisory (hanya maintainer). Tanpa akses? Minta ke maintainer, jangan menebak di issue publik."
      ],
      "acceptance": [
        "Kriteria di advisory terpenuhi"
      ],
      "notes": "Satu PR dengan T07.",
      "updated": "2026-12-31 14:38"
    },
    {
      "id": "T07",
      "milestone": "M4",
      "title": "Struktur YAML salah menghasilkan 500 atau kontrak rusak",
      "status": "review",
      "priority": "P1",
      "refs": [
        185
      ],
      "branch": "fix/185-yaml-import",
      "pr": 194,
      "depends": [],
      "private": false,
      "plan": [
        "Periksa tipe struktur di awal validasi",
        "Jalankan hasil import lewat model yang sama dengan /datacontract/add",
        "Satu dokumen rusak tidak menggagalkan daftar"
      ],
      "acceptance": [
        "Struktur salah dijawab valid:false, dan 422 di import",
        "/datacontract/filter tetap 200 walau ada satu dokumen rusak"
      ],
      "notes": "",
      "updated": "2026-12-31 14:38"
    },
    {
      "id": "T08",
      "milestone": "M5",
      "title": "Kontrak dengan nilai tidak valid tersimpan",
      "status": "review",
      "priority": "P1",
      "refs": [
        184
      ],
      "branch": "fix/184-contract-value-rules",
      "pr": 198,
      "depends": [
        "T07"
      ],
      "private": false,
      "plan": [
        "Satu fungsi validasi untuk add, update, validate-yaml, import-yaml",
        "Ketat saat menulis, longgar saat membaca (ADR-0008)"
      ],
      "acceptance": [
        "Semua contoh di #184 dijawab 422 di keempat jalur",
        "Kontrak lama tetap bisa dibaca"
      ],
      "notes": "Ikuti keputusan D1 dan D2.",
      "updated": "2026-12-31 14:40"
    },
    {
      "id": "T09",
      "milestone": "M5",
      "title": "Vote approval sembarang dan ganda",
      "status": "review",
      "priority": "P1",
      "refs": [
        186
      ],
      "branch": "fix/186-187-approval-catalog",
      "pr": 193,
      "depends": [],
      "private": false,
      "plan": [
        "vote dibatasi ke approved dan rejected",
        "Simpan vote dalam satu operasi bersyarat",
        "Hasil hanya diterapkan oleh request yang mengubah status"
      ],
      "acceptance": [
        "Nilai lain dijawab 422",
        "Dua vote bersamaan: satu 200, satu 409",
        "Rule masuk katalog sekali"
      ],
      "notes": "",
      "updated": "2026-12-31 14:32"
    },
    {
      "id": "T10",
      "milestone": "M5",
      "title": "Kode rule katalog tidak divalidasi",
      "status": "review",
      "priority": "P2",
      "refs": [
        187
      ],
      "branch": "fix/186-187-approval-catalog",
      "pr": 193,
      "depends": [],
      "private": false,
      "plan": [
        "Batasi pola code",
        "Cocokkan dengan kode bawaan"
      ],
      "acceptance": [
        "Kode kosong, berspasi, atau berisi / dijawab 422"
      ],
      "notes": "Satu PR dengan T09.",
      "updated": "2026-12-31 14:32"
    },
    {
      "id": "T11",
      "milestone": "M6",
      "title": "Klik ganda membuat dua SA key",
      "status": "review",
      "priority": "P1",
      "refs": [
        177
      ],
      "branch": "fix/176-177-182-api-contracts",
      "pr": 196,
      "depends": [],
      "private": false,
      "plan": [
        "Tahan tombol selama panel private key terbuka",
        "Tombol \"Sudah saya simpan\""
      ],
      "acceptance": [
        "Klik ganda hanya membuat satu key",
        "Private key tidak tertimpa"
      ],
      "notes": "",
      "updated": "2026-12-31 14:38"
    },
    {
      "id": "T12",
      "milestone": "M6",
      "title": "SA key kedaluwarsa tampil Aktif",
      "status": "review",
      "priority": "P1",
      "refs": [
        176
      ],
      "branch": "fix/176-177-182-api-contracts",
      "pr": 196,
      "depends": [],
      "private": false,
      "plan": [
        "Kirim expire_at dengan penanda UTC",
        "Badge Kedaluwarsa di kedua app"
      ],
      "acceptance": [
        "Status benar di zona WIB"
      ],
      "notes": "",
      "updated": "2026-12-31 14:38"
    },
    {
      "id": "T13",
      "milestone": "M6",
      "title": "Pembuatan SA key memakai POST",
      "status": "review",
      "priority": "P2",
      "refs": [
        182
      ],
      "branch": "fix/176-177-182-api-contracts",
      "pr": 196,
      "depends": [],
      "private": false,
      "plan": [
        "POST /sakey/create dengan Cache-Control: no-store",
        "Regenerasi koleksi Postman"
      ],
      "acceptance": [
        "POST membuat key, GET dijawab 405"
      ],
      "notes": "Ikuti keputusan D3.",
      "updated": "2026-12-31 14:38"
    },
    {
      "id": "T14",
      "milestone": "M7",
      "title": "UI menawarkan aksi yang ditolak dan pesan keliru",
      "status": "review",
      "priority": "P2",
      "refs": [
        188
      ],
      "branch": "fix/188-ui-clarity",
      "pr": 195,
      "depends": [],
      "private": false,
      "plan": [
        "Sembunyikan Buat User Baru untuk admin",
        "Sembunyikan Edit untuk yang tidak berhak",
        "Pesan simpan sesuai hasil"
      ],
      "acceptance": [
        "Tidak ada tombol yang pasti berujung 403"
      ],
      "notes": "",
      "updated": "2026-12-31 14:38"
    },
    {
      "id": "T15",
      "milestone": "M8",
      "title": "Audit dan pembaruan dependency",
      "status": "review",
      "priority": "P0",
      "refs": [
        179
      ],
      "branch": "chore/179-dependencies",
      "pr": 197,
      "depends": [],
      "private": false,
      "plan": [
        "Naikkan next ke rilis patch",
        "npm audit fix tanpa major",
        "Nilai dampak paket yang butuh major",
        "Pin dependency Python dan jalankan pip-audit"
      ],
      "acceptance": [
        "Tidak ada high/critical yang berdampak",
        "Kedua frontend tetap build"
      ],
      "notes": "Wajib sebelum rilis.",
      "updated": "2026-12-31 14:40"
    },
    {
      "id": "T16",
      "milestone": "M9",
      "title": "QA ulang 83 skenario dan skenario ekstrem baru",
      "status": "dikerjakan",
      "priority": "P0",
      "refs": [],
      "branch": "qa/integrasi",
      "pr": null,
      "depends": [
        "T01",
        "T02",
        "T03",
        "T04",
        "T05",
        "T06",
        "T07",
        "T09",
        "T10",
        "T11",
        "T12",
        "T14"
      ],
      "private": false,
      "plan": [
        "Gabungkan semua branch perbaikan di branch integrasi lokal",
        "Jalankan ulang K1 sampai K4",
        "Tambah paket K5: input dan perilaku pengguna yang tidak masuk akal"
      ],
      "acceptance": [
        "Semua skenario yang diperbaiki LULUS",
        "K5 tidak menghasilkan 500 atau halaman putih"
      ],
      "notes": "",
      "updated": "2026-12-31 14:43"
    },
    {
      "id": "T17",
      "milestone": "M8",
      "title": "regen-postman tidak boleh menyentuh container database",
      "status": "review",
      "priority": "P1",
      "refs": [],
      "branch": "chore/179-dependencies",
      "pr": 197,
      "depends": [],
      "private": false,
      "plan": [
        "Tambahkan --no-deps pada target regen-postman di Makefile"
      ],
      "acceptance": [
        "Container db dan volumenya tidak berubah setelah make regen-postman saat stack dev menyala"
      ],
      "notes": "Tanpa --no-deps, compose membuat ulang db dengan volume production lokal.",
      "updated": "2026-12-31 14:40"
    }
  ],
  "decisions": [
    {
      "id": "D1",
      "question": "#184: berapa batas atas retensi?",
      "proposal": "100 tahun, atau setara dalam satuan lain.",
      "answer": "Setuju: 100 tahun atau setara (maintainer, 2026-12-31)."
    },
    {
      "id": "D2",
      "question": "#184: bolehkah kontrak lama yang tidak valid disimpan ulang tanpa diperbaiki?",
      "proposal": "Tidak. Form menampilkan field yang harus diperbaiki.",
      "answer": "Setuju: harus diperbaiki sebelum disimpan ulang (maintainer, 2026-12-31)."
    },
    {
      "id": "D3",
      "question": "#182: GET /sakey/create langsung dihapus atau dipertahankan satu rilis?",
      "proposal": "Langsung dihapus, karena belum ada rilis bertag.",
      "answer": "Setuju: GET langsung dihapus (maintainer, 2026-12-31)."
    }
  ],
  "log": [
    {
      "date": "2026-12-31",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "QA 83 skenario selesai: 33 lulus, 50 gagal. Issue #183 sampai #188 dan advisory privat dibuat."
    },
    {
      "date": "2026-12-31",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "Perbaikan dimulai dari M1."
    },
    {
      "date": "2026-12-31",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "Maintainer menyetujui keputusan D1, D2, dan D3."
    },
    {
      "date": "2026-12-31",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "M1 selesai ditulis dan diverifikasi, PR #190 terbuka."
    },
    {
      "date": "2026-12-31",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "M3 diverifikasi di browser, PR #191 terbuka."
    },
    {
      "date": "2026-12-31",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "M2 terbuka sebagai PR #192. Tinjauan M4 menemukan kasus ekstrem yang dikembalikan ke opencode."
    },
    {
      "date": "2026-12-31",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "Tambah T17. Tinjauan M5a menemukan tiga koreksi, dikembalikan ke opencode."
    },
    {
      "date": "2026-12-31 14:38",
      "who": "Claude + opencode (DeepSeek V4.1 Flash)",
      "text": "M4, M6, M7 terverifikasi di stack dev dan PR-nya terbuka."
    },
    {
      "date": "2026-12-31 14:43",
      "who": "Claude (Opus 5.6)",
      "text": "Semua perbaikan ditulis dan PR terbuka. 560 test gabungan lulus. QA ulang dimulai."
    }
  ]
};
