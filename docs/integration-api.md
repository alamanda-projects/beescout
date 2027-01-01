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

Scope lain yang tersedia adalah `users:verify` untuk
`POST /api/token/verify` (lihat bagian 5). Kedua scope boleh digabung pada
satu key.

Scope hanya mempersempit endpoint, bukan data. Kontrak yang terlihat tetap
mengikuti peran dan tim pembuat key:

- `admin`/`root` melihat semua kontrak.
- Peran lain melihat kontrak yang **dibuat** atau **dikelolanya**, ditambah
  kontrak yang timnya tercantum sebagai stakeholder `consumer` atau
  `producer`. Stakeholder `reviewer` atau `owner` tidak memberi akses tim.

Untuk integrasi yang hanya boleh melihat sebagian data, buat key dari akun
`developer` tim yang bersangkutan, bukan dari `admin`.

## 5. Mengenali user

Aplikasi luar bisa meminta BeeScout memeriksa token sesi user lewat
`POST /api/token/verify`. Endpoint ini hanya terbuka untuk SA Key yang
scope-nya memuat `users:verify` secara eksplisit. Key tanpa scope (akses
penuh) dan key dengan scope lain tetap ditolak `403`, begitu juga sesi user
biasa.

### Membuat key `users:verify`

Buat key dari sesi akun `developer`, `admin`, atau `root` seperti biasa.
Scope boleh digabung dengan `contracts:read`:

```bash
# hanya verifikasi user
curl -s -b sesi.txt \
  -X POST "https://admin.example.com/api/sakey/create?scope=users:verify"

# digabung dengan baca kontrak
curl -s -b sesi.txt \
  -X POST "https://admin.example.com/api/sakey/create?scope=contracts:read&scope=users:verify"
```

Tukar `client_id` dan `private_key` menjadi sesi SA lewat `/login/midware`
(lihat bagian 2). Sesi SA itulah yang dikirim sebagai cookie pada permintaan
verifikasi.

### Contoh permintaan dan jawaban

```bash
curl -s -b sesi-sa.txt \
  -X POST "https://admin.example.com/api/token/verify" \
  -H "Content-Type: application/json" \
  -d '{"token":"TOKEN_SESI_USER"}'
```

`TOKEN_SESI_USER` adalah token sesi user yang dikeluarkan BeeScout. Awalan
`Bearer ` boleh disertakan dan akan dibuang sebelum diperiksa.

Bila token sah dan akunnya aktif:

```json
{
  "active": true,
  "username": "USERNAME",
  "name": "Nama Lengkap",
  "role": "developer",
  "domain": "tim-a",
  "email": "user@example.com"
}
```

`email` hanya muncul bila alamat email tersimpan sebagai string terisi pada
akun tersebut. `role` dan `domain` selalu diambil dari data akun saat ini,
bukan dari klaim token.

Bila token tidak sah karena sebab apa pun — rusak, kedaluwarsa, tanda tangan
salah, bukan token user, atau akun nonaktif/terhapus — jawabannya selalu:

```json
{"active": false}
```

Tidak ada keterangan sebab yang disertakan. `token` kosong atau bukan string
dijawab `422`. Respons selalu membawa header `Cache-Control: no-store`.

Arti `active: false`: token tidak dapat dipakai untuk mengenali user yang
sedang aktif. Perlakukan sama seperti user yang tidak terautentikasi.

### Periksa ulang secara berkala

`POST /api/token/verify` membaca status, peran, dan domain user dari data
akun saat itu juga. Peran atau domain seorang user dapat berubah kapan saja,
jadi **jangan menyimpan hasil verifikasi untuk waktu lama**. Periksa ulang
secara berkala atau pada setiap permintaan yang bergantung pada peran, dan
jangan menganggap hasil lama tetap berlaku.

### Peran final dan usulan pemetaan HoneyGrade

BeeScout memiliki empat peran user:

| Peran BeeScout | Keterangan | Usulan pemetaan HoneyGrade |
|---|---|---|
| `root` | Pengelola penuh termasuk manajemen akun | Admin |
| `admin` | Pengelola kontrak; juga bertindak sebagai steward | Admin |
| `developer` | Anggota tim teknis | Engineer |
| `business_user` | Anggota tim bisnis | Viewer |

BeeScout tidak memiliki peran steward yang terpisah: fungsi steward melekat
pada `admin` (dan `root`). Pemetaan HoneyGrade di atas adalah usulan, belum
bagian dari kontrak API.

### Yang belum disediakan

BeeScout belum menyediakan OIDC maupun SSO. Cookie sesi bersifat `HttpOnly`
sehingga tidak dapat dibaca oleh JavaScript halaman lain. Karena itu, cara
aplikasi luar memperoleh token user yang akan diverifikasi perlu disepakati
bersama oleh kedua pihak.

## 6. Pola sinkron dengan `updatedSince`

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

## 7. Contoh alur lengkap (curl)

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

## 8. Pemberitahuan webhook saat kontrak berubah

BeeScout bisa mengirim pemberitahuan HTTP ke satu alamat milik aplikasi Anda
setiap kali kontrak **dibuat** atau **diubah**. Fitur ini mati secara bawaan.

### Menyalakan

Isi dua variabel di `.env` backend, lalu jalankan ulang backend dengan
`docker compose up -d backend` (bukan `docker compose restart`, karena
perintah itu tidak membaca ulang `.env`):

```dotenv
WEBHOOK_URL=https://aplikasi-anda.example.com/webhook/beescout
WEBHOOK_SECRET=hasil_openssl_rand_hex_32
```

Buat `WEBHOOK_SECRET` dengan `openssl rand -hex 32`. Bila `WEBHOOK_URL`
kosong, fitur webhook mati dan tidak ada yang berubah: tidak ada pesan baru
yang diantrekan. Pesan yang masih antre di database tetap tersimpan dan akan
dikirim begitu `WEBHOOK_URL` dinyalakan lagi. Bila `WEBHOOK_URL`
diisi tetapi `WEBHOOK_SECRET` kosong, atau URL bukan `http://`/`https://`,
server tetap berjalan tetapi webhook dimatikan dan pesan peringatan dicetak
sekali di log startup (`docker compose logs backend`). Pesan log tidak pernah
memuat secret maupun path/query URL.

### Isi pesan

Body adalah JSON dengan **persis lima kunci** — bukan isi kontrak:

```json
{
  "eventId": "V1StGXR8_Z5jdHi6B-myT",
  "contractId": "3oxinjpVbBefh",
  "version": "1.0.0",
  "updatedAt": "2026-01-01T08:00:00.000Z",
  "changeType": "contract.created"
}
```

| Kunci | Arti |
|---|---|
| `eventId` | Identitas unik satu peristiwa; sama di setiap percobaan ulang |
| `contractId` | Nomor kontrak — pakai untuk `GET /api/contracts/{id}` |
| `version` | `metadata.version` kontrak, atau `null` bila tidak ada |
| `updatedAt` | Nilai `updated_at` yang baru disimpan (UTC) |
| `changeType` | `contract.created` atau `contract.updated` |

Peristiwa dikirim untuk: kontrak dibuat lewat simpan biasa, impor YAML, kontrak
diubah admin, dan perubahan pengajuan yang disetujui. Pengajuan yang baru
dibuat, ditolak, atau belum mencapai konsensus tidak mengirim webhook. Contoh
kontrak bawaan yang diimpor lewat `/setup` juga **tidak** mengirim webhook
karena merupakan data contoh instalasi awal.

### Header dan pemeriksaan tanda tangan

Setiap permintaan adalah `POST` dengan header:

| Header | Nilai |
|---|---|
| `Content-Type` | `application/json` |
| `User-Agent` | `BeeScout-Webhook` |
| `X-BeeScout-Event` | `<changeType>` |
| `X-BeeScout-Delivery` | `<eventId>` |
| `X-BeeScout-Signature` | `sha256=<hex HMAC-SHA256 atas byte body>` |

Tanda tangan dihitung atas **byte body mentah** dengan kunci `WEBHOOK_SECRET`.
Periksa tanda tangan sebelum mengurai JSON — jangan mengurai lalu menyusun
ulang JSON karena urutan/spasi bisa berubah. Contoh Python:

```python
import hashlib
import hmac
import json


def verify_and_parse(raw_body: bytes, signature_header: str, secret: str) -> dict:
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature_header or ""):
        raise ValueError("Tanda tangan webhook tidak cocok")
    return json.loads(raw_body.decode("utf-8"))
```

Gunakan `raw_body` yang belum diubah dari framework Anda (mis. `await
request.body()` pada FastAPI/Starlette, atau `request.get_data()` pada Flask)
dan bandingkan dengan `hmac.compare_digest`.

### Jadwal coba ulang

- Berhasil hanya bila penerima menjawab status HTTP `2xx`.
- Jawaban `3xx` (termasuk redirect) dianggap gagal dan **tidak diikuti**.
- Timeout socket 5 detik dan batas total satu percobaan pengiriman 15 detik.
  Penerima yang menggantung diputus setelah sekitar 10 detik sehingga antrean
  tidak macet; penerima yang lambat tidak menahan penyimpanan kontrak di
  BeeScout.
- Paling banyak **6 percobaan** total. Jeda sesudah kegagalan ke-1 sampai ke-5:
  10 detik, 1 menit, 5 menit, 30 menit, lalu 2 jam. Sesudah kegagalan ke-6,
  pesan ditandai gagal dan berhenti dicoba.
- Antrean disimpan di database, jadi pesan tetap terkirim setelah backend
  restart. Pesan terkirim/gagal disimpan sekitar 30 hari lalu dihapus otomatis.

### Yang perlu diingat di sisi penerima

- **Pesan bisa datang lebih dari sekali** (mis. percobaan ulang setelah waktu
  habis tetapi penerima sebenarnya sudah memprosesnya). Saring dengan
  `eventId`, mis. simpan `eventId` yang sudah diproses.
- **Urutan tidak dijamin.** Bandingkan `updatedAt` dan hanya proses nilai yang
  lebih baru.
- **Pesan hanya pemberitahuan.** Isi kontrak tidak ikut dikirim; ambil data
  terbaru lewat `GET /api/contracts/{id}`.
- Tetap jalankan sinkron berkala dengan `updatedSince` (bagian 6) sebagai
  jaring pengaman bila ada pesan yang terlewat.
- `contract.deleted` dan `contract.published` **belum ada** — BeeScout belum
  memiliki kedua peristiwa itu. Untuk mendeteksi penghapusan, bandingkan daftar
  `id` hasil sinkron penuh secara berkala.
