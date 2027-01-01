# Changelog

Semua perubahan signifikan pada proyek BeeScout akan dicatat di file ini.

## 🛡️ Kebijakan Pembaruan

Kami mengikuti standar [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Setiap Kontributor **wajib** memperbarui file ini saat melakukan Pull Request yang menyertakan perubahan fungsional:

- Gunakan kategori: `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`.
- Sertakan tanggal dalam format `YYYY-MM-DD`.
- Deskripsikan perubahan dari sudut pandang nilai bagi pengguna/pengembang.
- CI memeriksa setiap PR berjudul `feat`, `fix`, atau breaking: PR tersebut wajib menambah baris baru di bagian `[Unreleased]` file ini (`scripts/check-changelog.sh` lewat workflow `changelog.yml`).
- Bila perubahan tidak perlu dicatat (mis. hanya dokumen, rapi-rapi internal, atau perkakas pengembangan), beri label `skip-changelog` pada PR agar pemeriksaan CI meluluskannya.

---

## [Unreleased]

### Added
- **Aturan agent bersama, skill bersama, dan panduan rilis** (#181): aturan proyek kini ada di `AGENTS.md` (dibaca semua agent; `CLAUDE.md` hanya mengimpornya), skill agent yang terbukti membantu tersedia di `.claude/skills/` untuk Claude Code dan OpenCode ([ADR-0010](docs/adr/0010-adopt-agent-skills.md)), dan panduan rilis langkah demi langkah ada di [docs/release.md](docs/release.md).
- **Pemantauan paket otomatis dan audit di CI** (#179): Dependabot berjalan mingguan untuk npm, pip, GitHub Actions, dan Docker dengan pengelompokan pembaruan minor/patch, dan CI menjalankan `npm audit --audit-level=high` serta `pip-audit` (tersedia juga lewat `make audit`).
- **Pemberitahuan webhook saat kontrak berubah** (#147): aplikasi luar bisa menerima `contract.created` dan `contract.updated` ke satu URL lewat `WEBHOOK_URL` dan `WEBHOOK_SECRET` (tanda tangan HMAC-SHA256). Pesan hanya memuat `eventId`, `contractId`, `version`, `updatedAt`, dan `changeType`; disimpan di antrean database, dicoba ulang dengan jeda makin panjang paling banyak 6 kali, dan tetap terkirim setelah restart. Tanpa `WEBHOOK_URL`, fitur mati. Panduan: [docs/integration-api.md](docs/integration-api.md).
- **Atur akses SA Key dan cabut key dari halaman Profil** (#144): saat membuat SA Key di halaman Profil sekarang bisa dipilih aksesnya — hanya baca kontrak (bawaan), hanya verifikasi user, keduanya, atau akses penuh — dan daftar key menampilkan kolom akses. Key berstatus Aktif bisa dicabut dengan konfirmasi; sesi yang memakainya langsung ditolak. Berlaku di panel admin dan user.
- **Verifikasi token user untuk aplikasi luar** (#146): `POST /token/verify` memeriksa token sesi user dan mengembalikan `active`, `username`, `name`, `role`, `domain`, serta `email` bila tersimpan. Hanya tersedia untuk SA Key ber-scope `users:verify`; token tidak sah atau akun nonaktif dijawab `{"active": false}` tanpa rincian. Panduan dan peran final: [docs/integration-api.md](docs/integration-api.md).
- **API baca kontrak untuk aplikasi luar** (#145): `GET /contracts` mengembalikan daftar ringkas berpaginasi dengan filter `domain`, `status` (`upcoming`/`active`/`expired`), dan `updatedSince`; `GET /contracts/{id}` mengembalikan dokumen ODCS utuh termasuk aturan kualitas. Keduanya berbagi aturan visibilitas yang sama dengan aplikasi (admin melihat semua; peran lain melihat kontrak timnya serta yang dibuat/dikelolanya) dan tersedia untuk SA Key ber-scope `contracts:read`. Panduan integrasi: [docs/integration-api.md](docs/integration-api.md).
- **Waktu ubah kontrak (`updated_at`)**: setiap kontrak kini menyimpan kapan terakhir diubah dalam format UTC `YYYY-MM-DDTHH:MM:SS.mmmZ`, diperbarui saat dibuat, diimpor, diubah admin, atau saat pengajuan perubahan disetujui. Kontrak lama dapat dilengkapi dengan `make migrate-contract-updated-at` (dry-run bawaan, tambahkan `APPLY=1` untuk menjalankan).
- **Web Setup Page**: Halaman `/setup` di admin panel menggantikan `curl POST /setup` manual. Form memvalidasi password policy + memberi opsi import add-on katalog aturan & contoh kontrak.
- **Add-on Sample Contracts**: Contoh kontrak instalasi awal dipindah ke `repository/app/addons/sample_contracts/default.json`. Organisasi dapat mengganti file ini sebelum fresh install untuk membawa contoh kontrak versi internal.
- **Edit page di user panel** (#25): Halaman edit data contract kini tersedia di user panel (`/contracts/{cn}/edit`). Perubahan yang diajukan oleh `developer` / `user` otomatis masuk approval workflow — tidak langsung tersimpan.
- **Tab JSON Raw di user panel** (#25): Detail kontrak user panel kini punya tab ke-5 "JSON Raw" identik dengan admin panel.
- **Tooltip field-help di user panel** (#25, #19): Step "Struktur Data" pada form tambah/edit kontrak user panel kini punya tooltip penjelasan untuk Tipe Data Bisnis, Tipe Data Teknis, dan 4 column flags (PK, Nullable, PII, Wajib).
- **Section Koneksi (Port) di user panel** (#25): Form edit data contract user panel kini punya section Koneksi (Port) identik dengan admin panel.
- **Import YAML + Edit button di detail page user panel** (#25): Header halaman detail kontrak user panel kini punya tombol Edit dan Import YAML.
- **Ekspor dan impor format ODCS** (#141, #142): kontrak bisa diunduh sebagai YAML ODCS v3 lewat tombol **Export ODCS** di tab YAML, dan berkas ODCS v3 bisa divalidasi serta diimpor lewat modal Import YAML dengan pilihan format sumber BeeScout/ODCS. Konversi bolak-balik mempertahankan field BeeScout lewat `customProperties`, sedangkan field ODCS tanpa padanan dilewati dengan peringatan.
- **Format konverter sebagai add-on** (#158): pilihan format ekspor/impor kini berasal dari registry converter dan daftarnya tersedia di `GET /converters`. Menambah format baru cukup dengan menambah satu modul converter; format yang tidak dikenal dijawab 400 beserta daftar format yang tersedia.
- **Ekspor ke Sling** (#160): kontrak bisa diekspor ke konfigurasi kualitas data Sling (`format=sling`), dengan aturan yang tidak punya padanan ditulis sebagai komentar `# UNMAPPED` di akhir berkas agar tidak hilang.
- **Tindakan saat aturan kualitas gagal (`on_failure`)** (#161): setiap aturan kualitas dataset maupun kolom bisa menyimpan tindakan saat gagal: `abort`, `warn`, `skip`, atau `quiet` (`skip` hanya untuk aturan kolom). Bila kosong berlaku bawaan dari tingkat keparahan (`high` → `abort`, selainnya `warn`), dan kontrak lama tetap sah tanpa migrasi; pilihan "Saat gagal" tersedia di editor aturan kualitas.
- **Makna bisnis (`semantic`) per kolom** (#164, #166): setiap kolom bisa menyimpan entitas, konsep, referensi glosarium, penanda acuan utama, dan klasifikasi data yang dibaca mesin; blok ini opsional dan tidak mengubah kontrak lama. Form tambah/edit menampilkan bagian "Makna Bisnis" (tertutup secara bawaan), halaman detail menampilkannya, dan ekspor ODCS memakai klasifikasi itu bila diisi.
- **Katalog aturan kualitas diperluas** (#152): delapan aturan bawaan baru (`pattern_check`, `enum_check`, `range_check`, `length_range_check`, `unique_check`, `row_count_range_check`, `freshness_check`, `custom_sql_check`) dan dimensi kualitas menjadi tujuh (`uniqueness`, `timeliness`, `consistency`). Instalasi lama bisa menambah aturan bawaan baru lewat `POST /catalog/seed?sync_missing=true` (khusus root) tanpa menyentuh aturan yang sudah ada; pustaka aturan lengkap ada di [data-contract/docs/quality-rules.md](data-contract/docs/quality-rules.md).
- **Penanda kolom Partisi, Cluster, dan Audit di form** (#118): form tambah/edit kontrak kini punya centang Partisi, Cluster, dan Audit untuk tiap kolom (sebelumnya selalu tersimpan `false`), dan ketiganya tampil di halaman detail.
- **Konsumen dokumentasi di form dan validasi SLA** (#138): form kontrak kini punya kartu Konsumen (dokumentasi) berisi nama dan penggunaan, tampil juga di halaman detail, dan format jadwal cron SLA diperiksa saat diisi.

### Changed
- **Validasi form memakai zod 4** (#179): paket zod dan `@hookform/resolvers` di kedua aplikasi diperbarui; pesan validasi berbahasa Indonesia tidak berubah.
- **CHANGELOG dijaga di CI** (#180): PR berjudul `feat`, `fix`, atau breaking wajib menambah entri di bagian `[Unreleased]` `CHANGELOG.md`; pemeriksaan berjalan lewat `scripts/check-changelog.sh` pada workflow `changelog.yml`, dan label `skip-changelog` mengecualikan PR yang memang tidak perlu dicatat. Isi `CHANGELOG.md` juga dilengkapi untuk PR yang sudah merge sejak #115.
- **Satu angka versi standar** (#165): versi standar BeeScout kini bersumber dari satu file `data-contract/VERSION` (`0.5.0`), dan contoh, dokumen, kedua aplikasi, serta hasil konversi ODCS diselaraskan. Tes baru gagal dan menyebut file serta baris bila ada nilai yang menyimpang.
- **BREAKING: Periode kontrak pindah ke tingkat atas metadata** (#116, #117): `effective_date` dan `expiry_date` kini wajib diisi dan berada langsung di `metadata` (bukan di `metadata.sla`), serta bisa diisi dari form tambah/edit kedua aplikasi. Kontrak lama dapat dimigrasikan dengan `make migrate-period-to-toplevel` (dry-run bawaan, tambahkan `APPLY=1` untuk menjalankan); data lama yang belum dimigrasi tetap terbaca lewat jalur kompatibilitas.
- **BREAKING: Akses kontrak hanya dari stakeholder** (#120): visibilitas kontrak tidak lagi memakai cadangan `metadata.consumer[].name`; satu-satunya sumber adalah stakeholder berperan consumer/producer yang punya username. Kontrak lama bisa dilengkapi dengan `make migrate-consumer-to-stakeholders`; `metadata.consumer[]` tetap tersimpan sebagai dokumentasi.
- **BREAKING: Field kontrak wajib dilengkapi** (#119, #124, #126, #127, #128, #132, #133, #135): saat membuat, mengubah, memvalidasi, atau mengimpor kontrak, kini wajib ada deskripsi kontrak (tujuan dan cara penggunaan), minimal satu stakeholder consumer/producer, email dan tanggal mulai pada setiap stakeholder, tipe data bisnis, tipe data teknis, dan deskripsi pada setiap kolom, serta field SLA (ketersediaan, frekuensi, retensi). Kontrak lama tetap bisa dibaca; `make migrate-backfill-model-description` mengisi deskripsi kolom yang kosong dengan penanda untuk dilengkapi.
- **Validasi tanggal dan peran di form kontrak** (#139, #140, #143): form menolak tanggal berakhir kontrak yang sebelum tanggal mulai dan tanggal keluar stakeholder yang sebelum tanggal masuk, serta membatasi peran stakeholder ke pilihan sah sambil tetap menerima peran lama yang sudah tersimpan.
- **Pilihan form kontrak diselaraskan dengan standar** (#171): mode konsumsi memakai `Analytical`/`Operational`, tipe kontrak bertambah `CSV`, `JSON`, `Table`, dan `BigQuery View`, dan versi standar bawaan form `0.5.0`. Nilai lama yang sudah tersimpan tetap ditampilkan dan tidak dimigrasi.
- **BREAKING: SA Key dibatasi scope dan wajib ditukar lewat `/login/midware`** (#172): SA Key bisa dibuat dengan scope tertentu, diverifikasi lewat `GET /sakey/verify`, dan dicabut lewat `DELETE /sakey/{client_id}`; daftar key menampilkan status dan scope-nya. `private_key` tidak bisa lagi dipakai langsung sebagai sesi dan sesi ditolak bila key sudah dicabut atau kedaluwarsa; key lama tetap bisa login. Rotasi tanpa downtime: buat key baru, pindahkan konsumen, cabut key lama.
- **BREAKING: SA Key dibuat dengan `POST /sakey/create`** (#182): `GET` dihapus dan dijawab 405. Ganti method di skrip integrasi; parameter `scope` tidak berubah. Waktu di endpoint SA Key kini dikirim sebagai UTC berakhiran `Z`.
- **Nilai kontrak diperiksa di semua jalur tulis** (#184): Pilihan, tanggal, retensi (maksimal setara 100 tahun), peran stakeholder, dan nama kolom yang tidak sah ditolak 422 di tambah, ubah, validasi YAML, dan import YAML. Kontrak lama yang tidak sah tetap bisa dibaca, tetapi harus diperbaiki sebelum disimpan ulang.
- **Paket diperbarui** (#179): Next.js 15.0.3 ke 15.5.31, dan versi paket Python dikunci.
- **Standar BeeScout `standard_version` 0.4.0 → 0.5.0** (#103, PR-A): Lifecycle kontrak (`effective_date`, `expiry_date`) dinaikkan dari `metadata.sla.*` ke top-level `metadata.*` agar terpisah jelas dari concern SLA (ketersediaan data). Field `end_of_contract` di-rename ke `expiry_date` untuk simetri dengan `effective_date`. Spec doc & contoh kanonik di [`data-contract/`](data-contract/) sudah disesuaikan. **Catatan**: PR-A ini hanya spec/docs — implementasi Pydantic + migration ada di PR-B, expose FE wizard di PR-C.
- **Add-on Loader generalisasi**: `app/core/catalog_addon.py` di-rename ke `app/core/addon_loader.py` dan kini meng-handle dua jenis add-on (catalog rules + sample contracts) dengan helper bersama. Sample contract tidak lagi hardcoded inline di `main.py`.
- **QualityRulesEditor di user panel** (#25): Mode switch biz/eng kini aktif untuk semua user panel — `developer` default eng, `user` default biz, keduanya bisa switch. Sebelumnya locked ke biz mode.
- **Stakeholder role label di user panel** (#25, #19): Kolom Peran di halaman detail kontrak user panel kini menampilkan label cantik ("Data Owner") bukan value mentah (`owner`).
- **Constants di user panel** (#19): `CONTRACT_TYPES`, `CONSUMPTION_MODES`, `RETENTION_UNITS`, `QUALITY_DIMENSIONS` dipindah dari hardcoded inline ke export `frontend-user/src/types/contract.ts` agar sinkron dengan admin panel.
- **Status akun & hak akses langsung berlaku tanpa login ulang**: perubahan peran, domain, atau penonaktifan akun kini dibaca ulang dari basis data pada setiap permintaan. Sesi lama milik akun yang dinonaktifkan atau dihapus langsung ditolak, dan hak SA Key mengikuti peran pembuatnya saat ini.
- **Form login menampilkan pesan validasi dengan benar** (admin & user panel): respons validasi 422 dari server kini ditampilkan sebagai pesan yang terbaca, bukan error tampilan.

### Removed
- **BREAKING: Alias peran `user` dihapus** (#156): peran `user` tidak lagi diterima; gunakan `business_user`. Jalankan `make migrate-role-business-user` (dry-run bawaan, `APPLY=1` untuk menjalankan) untuk mengubah akun lama; pengguna dengan sesi lama akan diminta login ulang.
- **Seed data legacy**: `mongo init/data-contract.js` dan `init/user.js` jadi no-op. Setup awal dilakukan via web setup page, bukan pre-seeded di volume MongoDB.
- **Setup scripts terpisah**: `scripts/install/setup.sh`, `setup.bat`, `setup-mac.command` dihapus — fungsi auto-generate `.env` dipindah ke `start.sh`/`start.bat` saat first run.

### Fixed
- **Batas angka desimal di katalog** (#237): batas minimum dan maksimum pada ketiga form katalog (admin tambah, admin ubah, panel user) serta isian angka di editor aturan kualitas kedua aplikasi kini menerima bilangan desimal seperti `0.25` atau `2.5` dan menyimpannya persis, bukan dibulatkan atau ditolak browser saat disimpan. Batas kosong dan angka bulat tetap seperti sebelumnya.
- **Batas angka kosong di katalog** (#234): Batas minimum dan maksimum yang dikosongkan pada form katalog kini tersimpan kosong (`null`), bukan `0`, dan angka `0` yang diketik tetap tersimpan `0`; berlaku di form tambah dan ubah panel admin serta form pengajuan panel user. Aturan kualitas berparameter angka tanpa batas kini bisa dipakai di kedua aplikasi tanpa pesan "Maksimal null" atau "Minimal null".
- **Form katalog dan isian parameter** (#231): Ketiga form katalog (admin tambah, admin ubah, panel user) kini menampilkan pesan kesalahan di bawah tiap isian parameter yang salah dan memberi tahu saat form yang belum valid dikirim. Aturan buatan sendiri yang punya parameter juga bisa diubah lagi dari panel admin.
- **Menu samping di layar HP** (#232): di layar sempit menu samping kini tersembunyi dan bisa dibuka lewat tombol menu di header, lalu ditutup lewat tombol Tutup, klik area gelap, tombol Escape, atau saat pindah halaman; berlaku di panel admin dan user.
- **Tanggal terbalik di form kontrak** (#230): tanggal berakhir yang sebelum tanggal mulai kini ditegur di langkahnya (Informasi Dasar dan Pemangku Kepentingan) saat klik Selanjutnya, di kedua aplikasi, tanpa menunggu Simpan.
- **Kontrak lama dengan penanda kolom kosong** (#129): kontrak lama yang menyimpan nilai kosong pada `is_nullable`, `is_partition`, `is_clustered`, `is_pii`, atau `is_audit` tetap bisa dibuka dan diedit; nilai kosong dianggap aman (nullable benar, penanda lain salah).
- **Validasi form email dan form admin** (#122, #123): email stakeholder di form kontrak kini harus berformat benar, dan form user, domain, serta setup memeriksa username, kekuatan password, dan slug domain.
- **Aturan kualitas dataset di mode Bisnis** (#149): aturan "Tidak Ada Data Ganda" (`distinct_check`) kini memilih kolom dari daftar kolom kontrak, dan "Data Sensitif Dilindungi" (`pii_check`) mendeteksi kolom PII otomatis.
- **Data hilang saat menyimpan ulang kontrak** (#161, #171): simpan ulang lewat halaman edit tidak lagi menghapus aturan kualitas kolom, parameter aturan dataset, `tags`, `sample_value`, `prev_contract`, `contract_reference`, maupun satuan retensi, dan field milik server (`created_by`, `managers`, `approval_status`, `pending_*`) tidak lagi ditimpa kosong. Kontrak yang sudah terlanjur kehilangan data tidak dipulihkan; periksa `db.dgr.find({created_by: null})`.
- **Waktu pada data baru** (#173): waktu pembuatan SA Key, akun user baru, dan nomor kontrak kini memakai waktu saat permintaan diproses, bukan waktu server dinyalakan. Data lama yang terlanjur menyimpan waktu server tidak diubah.
- **Hot reload backend saat `make dev`** (#174): perubahan berkas Python backend langsung dimuat ulang tanpa build ulang image; jalankan `make dev` sekali setelah pembaruan agar container backend dibuat ulang.
- **Halaman Manajemen User** (#183): Pencarian tidak lagi membuat halaman putih, daftar hanya berisi akun user, dan tab Buat User Baru hanya tampil untuk Super Admin.
- **Import & validasi YAML** (#185): File yang salah dijawab dengan pesan yang menyebut letak masalahnya, dan satu kontrak rusak tidak lagi menggagalkan seluruh daftar.
- **Vote persetujuan** (#186): Hanya `approved` dan `rejected` yang diterima. Vote yang tiba bersamaan menghasilkan satu keputusan saja, dan pengajuan tidak lagi macet karena vote lama yang tidak dikenal.
- **Kode rule katalog** (#187): Hanya huruf, angka, garis bawah, dan tanda hubung, maksimal 64 karakter.
- **Tombol Edit dan pesan simpan** (#188): Edit hanya tampil untuk yang berhak, dan pesan setelah simpan sesuai dengan yang terjadi. Kegagalan simpan tidak lagi dijawab 200.
- **Nomor kontrak dengan tanda khusus** (#188): Kontrak yang nomornya berisi `/`, `?`, `#`, `%`, atau spasi kini bisa dibuka dan diedit dari layar.
- **SA Key di halaman Profil** (#176, #177): Key yang lewat masa berlaku tampil Kedaluwarsa, dan klik ganda hanya membuat satu key.
- **`make regen-postman`** tidak lagi membuat ulang container database saat stack dev menyala.
- **Enter key auto-submit** (#11): Form wizard Data Contract (admin + user panel) kini memblokir Enter key agar tidak men-trigger submit sebelum waktunya. Textarea dikecualikan agar navigasi multi-baris tetap berjalan normal.
- **Duplikat kontrak** (#12): Unique index MongoDB pada `contract_number` ditambahkan saat startup. Backend mengembalikan HTTP 409 jika contract number sudah digunakan — pre-check via `find_one` + `DuplicateKeyError` catch.
- **Redirect & feedback pasca simpan** (#13): Setelah kontrak berhasil disimpan, aplikasi menampilkan `toast.success` dan langsung redirect ke halaman detail kontrak yang baru dibuat.
- **Script deduplifikasi data lama** (`repository/scripts/dedupe_contracts.py`): Tersedia untuk membersihkan data duplikat yang terlanjur masuk sebelum unique index diterapkan.

### Security
- **Batas unggah YAML** (#185): Ukuran file maksimal 512 KB, dengan batas panjang teks, jumlah simpul, dan kedalaman struktur.
- **Sesi di browser**: Data yang tersimpan sementara di browser dikosongkan setiap kali login dan logout.
- **Login dan sesi lebih ketat**: semua kegagalan kredensial kini dijawab dengan satu pesan seragam sehingga tidak membocorkan apakah username ada atau nonaktif, dan input login yang tidak lazim ditolak dengan aman tanpa error server.
- **Respons validasi API lebih ringkas**: detail 422 hanya memuat `type`, `loc`, dan `msg` tanpa menyalin nilai input; permintaan yang terlalu bertingkat dijawab 400 dengan pesan singkat.
- **Form login menangani batas percobaan**: saat server menjawab 429, pengguna diminta menunggu satu menit; tombol kirim baru aktif setelah halaman siap di browser.
- **SA Key mengikuti status pembuatnya**: SA Key berhenti berlaku begitu pembuatnya dinonaktifkan atau dihapus. Sebelum menonaktifkan pembuat key, rotasi atau cabut key lama lebih dulu agar integrasi otomatis tidak terputus.

---

## [1.5.0] - 2024-05-02

### Added
- **Modular Architecture**: Pemisahan repository menjadi backend (FastAPI), frontend-user (Next.js), dan frontend-admin (Next.js).
- **Approval Workflow**: Sistem voting/approval untuk perubahan Data Contract yang diajukan oleh non-admin.
- **Rule Catalog**: Katalog terpusat untuk aturan kualitas data dengan dukungan built-in rules.
- **YAML Import & Validation**: Kemampuan import kontrak via YAML dengan validasi skema BeeScout standard.
- **Nginx Reverse Proxy**: Gateway terpusat dengan dukungan rate limiting dan IP restriction.
- **Makefile**: Otomasi workflow pengembangan (setup, up, dev, test).
- **Service Account Keys**: Dukungan kunci akses programatik untuk role `developer`.

### Changed
- Migrasi frontend ke Next.js 15 (App Router).
- Pembaruan skema Data Contract mengikuti BeeScout standard yang lebih ketat (terinspirasi ODCS sebagai komparasi industri — lihat [data-contract/docs/comparison-odcs.md](data-contract/docs/comparison-odcs.md)).
- Peningkatan keamanan pada endpoint `/setup` untuk bootstrap root user.

### Fixed
- Perbaikan isu CORS pada deployment multi-domain.
- Optimasi performa query MongoDB pada pencarian kontrak real-time.
