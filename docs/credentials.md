# Kredensial & Keamanan Pengembangan

Halaman ini merangkum kredensial bawaan yang digunakan selama pengembangan lokal (development).

> [!CAUTION]
> **JANGAN PERNAH** menggunakan kredensial legacy ini di lingkungan produksi. Selalu buat akun root pertama melalui halaman setup web.

## 👤 Akun Bawaan Lama (Development Legacy)

Fresh install tidak lagi membuat akun bawaan otomatis. Akun Super Admin pertama dibuat melalui halaman setup web.

| Username | Password | Role | Data Domain | Keterangan |
|---|---|---|---|---|
| `root` | `@DM1Nyellow` | `root` | `root` | Hanya ada pada volume/data development lama |
| `admin` | `admiN!23` | `admin` | `admin` | Admin untuk manajemen kontrak |
| `user` | `useR!234` | `user` | `penjualan` | Pengguna biasa (read-only) |
| `da` | `useR!234` | `user` | `inventory` | Data Analyst |
| `ae` | `deveL!234` | `developer` | `penjualan` | Analytic Engineer |

## 🔑 Inisialisasi Produksi

Untuk setup awal di server baru, gunakan halaman setup web:

```text
https://admin.yourcompany.com/setup
```

Halaman ini hanya dapat dipakai saat database belum memiliki akun root aktif. Untuk instalasi produksi yang bersih, biarkan opsi import contoh Data Contract tidak dicentang. Opsi import add-on katalog aturan kualitas bawaan boleh tetap aktif jika organisasi belum memiliki add-on aturan sendiri.

## 🔐 Environment Variables (.env)

Pastikan rahasia JWT diganti dengan nilai random yang kuat:
```env
TKN_SECRET_KEY=openssl rand -hex 32
SA_SECRET_KEY=openssl rand -hex 32
MONGODB_PASS=GantiDenganPasswordKuat
```

## 🤖 SA Key (Service Account)

Identitas mesin untuk integrasi, dibuat oleh `developer`, `admin`, atau `root`.

| Aksi | Endpoint | Catatan |
|---|---|---|
| Buat | `POST /sakey/create?scope=contracts:read` | Tanpa `scope` → akses penuh sesuai role pembuat |
| Login | `POST /login/midware` (`client_id`, `private_key`) | Sesi dikirim sebagai cookie `access_token` |
| Verifikasi | `GET /sakey/verify` | Mengembalikan scope & status key |
| Cabut | `DELETE /sakey/{client_id}` | Pembuat key atau root; sesi aktif langsung ditolak |

`private_key` hanya ditampilkan sekali, dan **bukan** token sesi — tukarkan lewat `/login/midware`.

**Dari halaman Profil:** `developer`, `admin`, dan `root` bisa membuat SA Key sambil memilih aksesnya (hanya baca kontrak, hanya verifikasi user, keduanya, atau akses penuh; bawaan hanya baca kontrak), melihat kolom akses di daftar key, dan mencabut key dengan konfirmasi.

**Scope** hanya mempersempit hak pembuatnya, tidak pernah menambah. Jangkauan kontrak tetap mengikuti role & tim pembuat.

> ⚠️ **Scope membatasi endpoint, bukan data.** Key `contracts:read` buatan `admin`/`root` bisa melihat daftar (`GET /contracts`, `GET /datacontract/lists`) dan mengekspor **semua** kontrak. Untuk integrasi yang cukup dengan sebagian data, buat key dari akun `developer`: daftar dan detailnya hanya kontrak yang akun itu buat, kelola, atau kontrak timnya; export-nya hanya kontrak timnya.

| Scope | Endpoint yang diizinkan |
|---|---|
| `contracts:read` | `GET /contracts`, `GET /contracts/{contract_id:path}`, `GET /datacontract/lists`, `GET /datacontract/{contract_number}/export` |
| `users:verify` | `POST /token/verify` |

Scope `users:verify` wajib disebut eksplisit pada key; key tanpa scope
(akses penuh) tidak otomatis mendapatkannya. Bila key perlu keduanya,
cantumkan kedua scope saat membuat key, mis.
`POST /sakey/create?scope=contracts:read&scope=users:verify`.

`/sakey/verify` dan `/sakey/me` selalu boleh.

**Rotasi tanpa downtime:** buat key baru → pindahkan konsumen ke key baru → cabut key lama.

---

## 🔁 Rotasi Secret (Production)

Rotasi secret diperlukan secara berkala dan **wajib segera** bila ada dugaan
kebocoran. Semua secret hidup di `.env` server — tidak ada di source.

| Secret | Dampak rotasi |
|---|---|
| `TKN_SECRET_KEY` / `TKN_SECRET_TOKEN` | Semua sesi user ter-invalidasi — user harus login ulang |
| `SA_SECRET_KEY` / `SA_SECRET_TOKEN` | Semua service-account key lama tidak valid — perlu generate ulang |
| `MONGODB_PASS` | Harus diganti di MongoDB **dan** `.env` secara bersamaan |

### Prosedur — JWT / SA secret

```bash
# 1. Generate nilai baru (jalankan per key, nilai harus berbeda)
openssl rand -hex 32

# 2. Update .env di server dengan nilai baru
# 3. Terapkan — restart backend
docker compose up -d backend

# 4. Verifikasi: sesi lama tertolak, login baru berhasil
```

### Prosedur — MongoDB password

```bash
# 1. Ganti password user di MongoDB
docker exec beescout-db-1 mongosh \
  "mongodb://$OLD_USER:$OLD_PASS@localhost:27017/admin?authSource=admin" \
  --eval 'db.changeUserPassword("'"$MONGODB_USER"'", "PASSWORD_BARU")'

# 2. Update MONGODB_PASS di .env
# 3. Restart backend agar konek dengan kredensial baru
docker compose up -d backend
```

### Aturan

- Satu secret = satu nilai unik. **Jangan** pakai nilai yang sama untuk
  `*_KEY` dan `*_TOKEN`.
- Simpan secret di password manager / vault, bukan email/chat.
- Setelah rotasi, hapus nilai lama dari vault.
- Catat tanggal rotasi terakhir di runbook internal.

Lihat juga [deploy-production.md](deploy-production.md) untuk checklist go-live lengkap.
