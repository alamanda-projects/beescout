# Integrasi API untuk Aplikasi Luar

Panduan ini untuk developer aplikasi lain (mis. HoneyGrade atau layanan
internal) yang perlu **membaca** data contract dari BeeScout secara otomatis.

Di production, seluruh endpoint backend tersedia di bawah awalan `/api`.
Contoh alamat:

```text
https://admin.example.com/api/contracts
```

Ganti `admin.example.com` dengan domain BeeScout Anda. Semua contoh di bawah
memakai placeholder (`CLIENT_ID`, `PRIVATE_KEY`, `https://...`) — jangan
menulis kredensial sungguhan ke dalam kode, repo, atau log.

## 1. Membuat SA Key ber-scope

SA Key dibuat oleh akun berperan `developer`, `admin`, atau `root` lewat sesi
biasa (cookie login), bukan dengan memanggil `POST /sakey/create` tanpa sesi.

1. Login sebagai user yang berhak:

```bash
curl -s -c sesi.txt \
  -X POST "https://admin.example.com/api/login" \
  -H "Content-Type: application/json" \
  -d '{"username":"USERNAME_ANDA","password":"PASSWORD_ANDA"}'
```

Respons sukses menyimpan cookie `access_token` (HttpOnly) ke `sesi.txt`.

2. Buat key dengan scope hanya-baca kontrak:

```bash
curl -s -b sesi.txt \
  -X POST "https://admin.example.com/api/sakey/create?scope=contracts:read"
```

Contoh respons (nilai rahasia disembunyikan):

```json
{
  "client_id": "CLIENT_ID",
  "scopes": ["contracts:read"],
  "private_key": "PRIVATE_KEY",
  "generated_by": "USERNAME_ANDA",
  "generated_at": "2026-01-01T00:00:00Z"
}
```

Simpan `client_id` dan `private_key` di secret store aplikasi Anda.
`private_key` hanya ditampilkan sekali dan **bukan** token sesi — tukarkan
lewat `/login/midware` (langkah 2).

Tanpa parameter `scope`, key mendapat akses penuh sesuai peran pembuatnya.
Dengan `scope=contracts:read`, key hanya boleh memanggil endpoint baca yang
terdaftar (lihat bagian [Scope](#4-scope-dan-hak-terlihat)). Endpoint tulis
tetap ditolak `403`.

## 2. Login dengan SA Key

Tukarkan `client_id` dan `private_key` menjadi sesi cookie:

```bash
curl -s -c sesi-sa.txt \
  -X POST "https://admin.example.com/api/login/midware" \
  -H "Content-Type: application/json" \
  -d '{"client_id":"CLIENT_ID","private_key":"PRIVATE_KEY"}'
```

Respons sukses mengisi cookie `access_token` (HttpOnly). Selama sesi berlaku,
kirim cookie itu di setiap permintaan berikutnya (`-b sesi-sa.txt` pada curl,
atau cookie jar pada HTTP client). Sesi SA mengikuti masa berlaku key dan
hak pembuatnya saat ini; bila key dicabut atau pembuatnya dinonaktifkan,
sesi langsung ditolak `401`. Untuk mengakhiri sesi:

```bash
curl -s -b sesi-sa.txt -X POST "https://admin.example.com/api/logout"
```

## 3. Endpoint baca

Keduanya membutuhkan sesi (cookie) yang sah dan scope `contracts:read`.

### 3.1 Daftar kontrak — `GET /api/contracts`

```bash
curl -s -b sesi-sa.txt \
  "https://admin.example.com/api/contracts?page=1&limit=50"
```

Parameter query:

| Parameter | Bawaan | Aturan |
|---|---|---|
| `page` | `1` | Bilangan bulat `>= 1` |
| `limit` | `50` | Bilangan bulat `1..200` |
| `domain` | — | Cocok persis dengan `metadata.owner` (spasi di awal/akhir dipangkas, huruf besar/kecil tidak dibedakan) |
| `status` | — | Salah satu: `upcoming`, `active`, `expired` |
| `updatedSince` | — | Tanggal atau tanggal-waktu ISO-8601. Tanpa zona waktu dibaca sebagai UTC |

Nilai parameter yang tidak sah dijawab `422` dengan pesan yang menyebut nama
parameternya.

Contoh respons:

```json
{
  "items": [
    {
      "id": "3oxinjpVbBefh",
      "name": "customer list",
      "owner": "marketing division",
      "domain": "marketing division",
      "type": "CSV",
      "version": "1.0.0",
      "status": "active",
      "updatedAt": "2026-01-01T08:00:00.000Z"
    }
  ],
  "total": 1,
  "page": 1,
  "limit": 50
}
```

- `total` adalah jumlah seluruh kontrak sesudah semua filter, bukan hanya
  halaman ini.
- Urutan tetap berdasarkan `id`, sehingga membuka halaman berikutnya tidak
  menghasilkan kontrak ganda atau terlewat selama data tidak berubah.
- `updatedAt` bisa `null` untuk kontrak lama yang belum punya `updated_at`.

Arti `status` (dihitung terhadap tanggal hari ini UTC):

- `upcoming` — `effective_date` masih di masa depan.
- `active` — sudah berlaku dan belum kedaluwarsa. **Hari terakhir
  `expiry_date` masih `active`.**
- `expired` — `expiry_date` sudah lewat.

Tanggal yang kosong atau tidak terbaca dianggap tidak membatasi, sehingga
kontrak tersebut berstatus `active` kecuali `effective_date`-nya masih di
masa depan.

### 3.2 Detail kontrak — `GET /api/contracts/{id}`

```bash
curl -s -b sesi-sa.txt \
  "https://admin.example.com/api/contracts/3oxinjpVbBefh"
```

Respons adalah dokumen ODCS v3 utuh dalam JSON (field `apiVersion`, `kind`,
`schema`, `quality`, `customProperties`, dst.), termasuk aturan kualitas
dataset dan kolom. Nomor kontrak yang mengandung `/` tetap bisa dibuka
dengan menuliskan nomor apa adanya di path:

```bash
curl -s -b sesi-sa.txt \
  "https://admin.example.com/api/contracts/CN/2026/001"
```

- Kontrak yang tidak ada dan kontrak yang tidak boleh Anda lihat sama-sama
  dijawab `404` dengan pesan yang sama persis.
- Dokumen yang tersimpan rusak sehingga tidak bisa dikonversi ke ODCS
  dijawab `422` dengan pesan yang menjelaskan masalahnya.
- Data pengajuan perubahan yang belum disetujui (`pending_changes`) tidak
  pernah ikut dikirim.

### 3.3 Kode jawaban umum

| Kode | Arti |
|---|---|
| `200` | Berhasil |
| `401` | Sesi tidak ada, tidak sah, kedaluwarsa, atau key dicabut |
| `403` | Peran tidak berhak, atau endpoint di luar scope key |
| `404` | Kontrak tidak ada atau tidak terlihat oleh Anda |
| `422` | Parameter tidak sah, atau dokumen tidak bisa dikonversi ke ODCS |
| `429` | Terlalu banyak permintaan — tunggu lalu coba lagi |

## 4. Scope dan hak terlihat

`contracts:read` mengizinkan endpoint baca berikut:

- `GET /api/contracts`
- `GET /api/contracts/{id}`
- `GET /api/datacontract/lists`
- `GET /api/datacontract/{contract_number}/export`

Endpoint tulis (mis. `POST /api/contracts/validate-yaml`,
`POST /api/contracts/import-yaml`, `POST /api/datacontract/add`) selalu
ditolak `403` untuk key ber-scope ini.

Scope hanya mempersempit endpoint, bukan data. Kontrak yang terlihat tetap
mengikuti peran dan tim pembuat key:

- `admin`/`root` melihat semua kontrak.
- Peran lain melihat kontrak yang **dibuat** atau **dikelolanya**, ditambah
  kontrak yang timnya tercantum sebagai stakeholder `consumer` atau
  `producer`. Stakeholder `reviewer` atau `owner` tidak memberi akses tim.

Untuk integrasi yang hanya boleh melihat sebagian data, buat key dari akun
`developer` tim yang bersangkutan, bukan dari `admin`.

## 5. Pola sinkron dengan `updatedSince`

`GET /api/contracts` cocok untuk sinkron bertahap. Simpan satu nilai keadaan
di aplikasi Anda, sebut saja `TERAKHIR` — nilai `MULAI` dari sinkron yang
terakhir **berhasil**.

1. Sinkron pertama: panggil daftar **tanpa** `updatedSince`, ambil semua
   halaman, lalu proses semua item.
2. Sinkron berikutnya:
   1. Catat `MULAI` = waktu sekarang (sebelum permintaan pertama), dalam
      format ISO-8601 UTC, mis. `2026-01-01T08:00:00Z`.
   2. Ambil semua halaman dengan `updatedSince=TERAKHIR` (nilai `MULAI` dari
      sinkron sukses sebelumnya; kosong pada sinkron pertama):

```bash
curl -s -b sesi-sa.txt \
  "https://admin.example.com/api/contracts?updatedSince=2026-01-01T08%3A00%3A00Z&page=1&limit=200"
```

   3. Untuk setiap item di `items`, buka detail `GET /api/contracts/{id}`
      lalu simpan/perbarui salinan Anda.
   4. Setelah **seluruh halaman selesai diproses**, baru simpan
      `TERAKHIR = MULAI`.

Bila sinkron gagal di tengah jalan (permintaan error atau pemrosesan
terhenti), `TERAKHIR` tidak berubah — ulangi dari nilai sebelumnya.

Yang perlu diketahui:

- `updatedSince` memilih kontrak dengan `updated_at >= TERAKHIR`. Nilai yang
  tepat sama dengan `TERAKHIR` ikut muncul.
- **Kontrak bisa muncul lagi.** Kontrak yang sudah Anda proses pada putaran
  sebelumnya dapat muncul kembali karena diubah lagi; tulis ulang salinan
  Anda secara idempoten (berdasarkan `id`) dan jangan menganggap item adalah
  data baru.
- **Daftar bisa bergeser antarhalaman.** Bila daftar berubah saat halaman
  sedang dibuka, kontrak bisa bergeser antarhalaman (terlewat atau ganda
  dalam satu putaran); perubahan itu terambil pada sinkron berikutnya.
  Karena `TERAKHIR` dimajukan ke `MULAI` (diambil sebelum halaman pertama),
  bukan ke waktu setelah halaman terakhir.
- **Kontrak yang dihapus tidak dikabarkan.** API baca ini tidak punya
  peristiwa hapus; untuk mendeteksi penghapusan, bandingkan daftar `id` hasil
  sinkron penuh (tanpa `updatedSince`) secara berkala dengan salinan Anda.
- **Kontrak lama tanpa `updated_at`** (atau dengan nilai yang tidak
  terbaca) selalu ikut dikembalikan, berapa pun nilai `updatedSince`, supaya
  tidak ada kontrak yang tidak pernah tersinkron. Karena itu item dengan
  `updatedAt: null` wajar muncul setiap kali; proses ulang secara idempoten.
- Jangan memakai waktu lokal mesin Anda tanpa zona waktu. Tanpa zona, server
  membacanya sebagai UTC; kirim akhiran `Z` atau offset seperti `+07:00`
  supaya tidak ambigu. Bila memakai offset, tanda `+` harus ditulis `%2B` di
  URL (lebih mudah pakai akhiran `Z`).
- Nomor kontrak yang mengandung `?`, `#`, `%`, atau spasi harus di-encode
  saat dipakai di path detail, mis. `CN%3F1`, `CN%231`, `CN%251`, `CN%20A`.
  Garis miring `/` boleh ditulis apa adanya.
- Bila ada halaman yang gagal di tengah jalan, jangan majukan `TERAKHIR` —
  ulangi dari `TERAKHIR` sebelumnya. Item yang sudah terproses akan muncul
  lagi dan aman ditulis ulang.
- `429` berarti terlalu banyak permintaan; tunggu lalu coba lagi.

## 6. Contoh alur lengkap (curl)

```bash
BASE="https://admin.example.com/api"

# 1) Login sebagai user pembuat key (sekali saja, atau saat rotasi key)
curl -s -c sesi-user.txt -X POST "$BASE/login" \
  -H "Content-Type: application/json" \
  -d '{"username":"USERNAME_ANDA","password":"PASSWORD_ANDA"}'

# 2) Buat SA key hanya-baca kontrak (simpan private_key dari respons)
curl -s -b sesi-user.txt -X POST "$BASE/sakey/create?scope=contracts:read"

# 3) Tukar key menjadi sesi SA untuk aplikasi
curl -s -c sesi-sa.txt -X POST "$BASE/login/midware" \
  -H "Content-Type: application/json" \
  -d '{"client_id":"CLIENT_ID","private_key":"PRIVATE_KEY"}'

# 4) Baca daftar dan detail
curl -s -b sesi-sa.txt "$BASE/contracts?limit=50&status=active"
curl -s -b sesi-sa.txt "$BASE/contracts/3oxinjpVbBefh"
```
