# BeeScout

![BeeScout](./repository/app/img/logo.png)

**Lisensi:** AGPL-3.0 · **Status:** pre-1.0 · **Open source AI-Native** · **Kontribusi disambut**

> **Platform Open Source untuk pengelolaan Data Contract** — terpusat, terstandar, dan kolaboratif. Dibangun dengan filosofi AI-Native: *siapapun bisa berkontribusi, baik yang menulis kode maupun yang merumuskan masalah.*

**Lompat ke:** [Coba di laptop Anda](#coba-di-laptop-anda) · [Apa yang bisa dilakukan](#apa-yang-bisa-beescout-lakukan) · [Berkontribusi](#berkontribusi) · [Dokumentasi](#dokumentasi) · [Roadmap](ROADMAP.md)

---

## Apa itu BeeScout?

BeeScout adalah platform manajemen **Data Contract** — pencatatan terpusat untuk metadata, struktur data, SLA, dan aturan kualitas data. Memungkinkan engineer, analis, dan pemilik data berkolaborasi pada definisi data yang sama, **tanpa harus jadi unicorn enterprise tool**.

Cocok untuk:

- **Organisasi yang sedang merapikan data governance**-nya
- **Engineer yang bekerja dengan banyak data producer/consumer**
- **Analis bisnis yang butuh tahu** *"data ini bisa dipercaya tidak?"*
- **Komunitas yang mengeksplorasi pola standar Data Contract** (BeeScout punya standar internal di [`/data-contract/`](data-contract/README.md), terinspirasi oleh [ODCS](https://github.com/bitol-io/open-data-contract-standard) sebagai komparasi industri — lihat [pemetaan perbedaan](data-contract/docs/comparison-odcs.md))

> Status proyek: **pre-1.0** — sedang divalidasi via tes UX internal dan perancangan format quality rules.

---

## Lihat dulu

> 📸 *Screenshot UI sedang dipersiapkan — akan ditambahkan di PR berikutnya (tracked di [Issue #21](https://github.com/alamanda-projects/beescout/issues/21)).*
>
> Sementara ini, [docs/quick-start-non-tech.md](docs/quick-start-non-tech.md) menjelaskan tiap halaman secara visual (form multi-step, tabel kontrak, tab detail, dll).

---

## Coba di laptop Anda

### 👋 Anda bukan developer?

Tidak perlu paham terminal. Ada tiga langkah sampai Anda berhasil masuk.

**Langkah 1 — Jalankan aplikasi.** Klik dua kali file start sesuai sistem operasi Anda. BeeScout akan menyiapkan aplikasi secara otomatis (langkah ini bisa 5–15 menit saat pertama kali).

| OS | File yang diklik dua kali |
|---|---|
| **Mac** | `scripts/install/start-mac.command` |
| **Windows** | `scripts/install/start.bat` |
| **Linux** | `scripts/install/start.sh` |

**Langkah 2 — Buka halaman setup.** Setelah aplikasi siap, buka browser ke alamat berikut — ini halaman setup di panel admin:

```text
http://admin.localhost/setup
```

Anda akan melihat form pembuatan akun admin pertama.

**Langkah 3 — Buat akun pertama.** Isi form di halaman setup, lalu klik **Buat Super Admin**. Akun admin pertama Anda langsung jadi — setelah itu halaman `/setup` otomatis non-aktif. Login ke `http://admin.localhost` dengan akun tadi dan Anda siap memakai BeeScout.

Langkah install Docker, panduan rinci tiap langkah, dan troubleshooting: [**docs/quick-start-non-tech.md**](docs/quick-start-non-tech.md).

### 🛠 Anda developer?

```bash
# 1. Clone dan buat env
git clone <url-repo> beescout && cd beescout
cp .env.example .env   # edit domain, password, dan JWT secrets

# 2. Jalankan semua container
make up

# 3. Tambahkan ke /etc/hosts
echo "127.0.0.1 app.localhost admin.localhost" | sudo tee -a /etc/hosts

# 4. Buka browser
#    User app    → http://app.localhost
#    Admin panel → http://admin.localhost
```

Panduan lengkap → [getting-started.md](getting-started.md)

### 🔐 Pemulihan Akun Root (Break-Glass)

> ⚠️ **Operasi darurat — bukan reset password biasa.**
>
> Prosedur ini melewati alur otentikasi normal dan **memerlukan akses shell** ke server.
> Hanya jalankan kalau Anda kehilangan akses ke akun root dan **tidak ada cara lain**.
> Setiap eksekusi meninggalkan jejak audit (`recovered_at`, `recovery_note`) di dokumen user.

Kalau Anda lupa password root atau tidak ada root aktif di database, lihat
[**docs/recover-root.md**](docs/recover-root.md) untuk instruksi lengkap.

Untuk ganti password biasa, login → halaman **Profil** — bukan script ini.

---

## Apa yang bisa BeeScout lakukan

- **Kelola Data Contract** — multi-step form untuk metadata, schema, SLA, port koneksi, contoh data
- **Alur Persetujuan (Approval Workflow)** — perubahan kontrak masuk antrean approval lintas steward → [docs/approval_workflow.md](docs/approval_workflow.md)
- **Katalog Aturan Kualitas (Rule Catalog)** — aturan reusable lintas kontrak → [docs/rule_catalog.md](docs/rule_catalog.md)
- **Import & Validasi YAML** — bulk import format [BeeScout standard](data-contract/docs/README.md) dengan validasi skema → [docs/yaml_import.md](docs/yaml_import.md)
- **RBAC + Multi-tenancy** — 4 role, akses kontrak per tim (consumer/producer)
- **Service Account Keys** — token long-lived untuk integrasi pipeline CI/CD
- **Dua frontend terpisah** — User App (lensa bisnis) dan Admin Panel (lensa steward)

---

## Filosofi AI-Native OSS

BeeScout dikembangkan dengan pendekatan yang unik di dunia Open Source:

1. **AI-Assisted Development** — kode dibangun & dipelihara dengan asistensi AI agent (Claude Code) yang dipandu oleh [`AGENTS.md`](AGENTS.md) sebagai guardrail proyek.
2. **Product-First Contribution** — non-coder pun bisa kontribusi: ahli domain mendefinisikan masalah, AI mengeksekusi jadi kode.
3. **Persona-Driven Design** — setiap fitur dirancang untuk persona spesifik (**Pak Bambang, Bu Retno, Mas Dimas, Mbak Indah**). Lihat [docs/personas.md](docs/personas.md).

Penggunaan AI **disambut, bukan dilarang**. Kontributor cukup *disclose* level penggunaan di tiap PR (Manual / AI-assisted / AI-driven). Detail: [CONTRIBUTING.md — Cara Berkolaborasi dengan AI](CONTRIBUTING.md#cara-berkolaborasi-dengan-ai).

---

## Berkontribusi

BeeScout adalah proyek komunitas. Kontribusi diterima dari siapa saja — manusia maupun AI yang dijalankan kontributor manusia. Pilih jalur sesuai profil Anda:

| Profil Anda | Mulai dari |
|---|---|
| **Punya ide tapi bukan coder** (PM/Bisnis) | [Buka issue "Ide Bisnis"](.github/ISSUE_TEMPLATE/business-idea.yml) — bahasa natural, tidak perlu install apa-apa |
| **Developer / engineer** | [Onboarding Kontributor 30 menit](docs/contributor-onboarding.md) → fork → `make dev` |
| **Pakai AI (Claude Code dsb)** | Sama seperti developer, tapi biarkan AI menulis kode. [AI Usage Policy](CONTRIBUTING.md#cara-berkolaborasi-dengan-ai) |
| **Ketemu bug** | [Bug Report template](.github/ISSUE_TEMPLATE/bug-report.yml) |
| **Lapor kerentanan** | Jangan publik — [SECURITY.md](SECURITY.md) |

> **Baru pertama kali kontribusi OSS?** Mulai di [docs/contributor-onboarding.md](docs/contributor-onboarding.md) — disusun agar Anda bisa selesaikan kontribusi pertama dalam 30 menit.

### Referensi tata kelola

| Tujuan | Pergi ke |
|---|---|
| Alur lengkap issue → release (SDLC) | [docs/sdlc.md](docs/sdlc.md) |
| Etika & jalur kontribusi lengkap | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Tata kelola proyek (siapa decide apa) | [GOVERNANCE.md](GOVERNANCE.md) |
| Roadmap (Now / Next / Later) | [ROADMAP.md](ROADMAP.md) |
| Catatan keputusan arsitektur | [docs/adr/](docs/adr/) |
| Etika komunitas | [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) |
| Riwayat perubahan | [CHANGELOG.md](CHANGELOG.md) |

---

## Roles & Hak Akses

Empat role menentukan **apa yang bisa dilihat & dilakukan** seseorang di BeeScout. Akses kontrak ditentukan oleh **tim**: kontrak terlihat oleh user yang timnya tercantum sebagai *consumer* (atau *producer*) di kontrak tersebut.

| Role | Frontend | Cakupan akses kontrak | Kemampuan tambahan |
|---|---|---|---|
| `root` | Admin Panel | Semua kontrak | CRUD user (termasuk root), konfigurasi global |
| `admin` | Admin Panel | Semua kontrak | Steward — kelola kontrak & rule catalog lintas tim |
| `developer` | User App | Hanya kontrak yang timnya jadi consumer/producer | Generate Service Account Key untuk integrasi pipeline |
| `user` | User App | Hanya kontrak yang timnya jadi consumer/producer | Read-only dengan kacamata bisnis |

> **Penting**: `developer` dan `user` punya **cakupan akses yang sama** — keduanya hanya melihat kontrak yang timnya tercantum sebagai consumer/producer. Bedanya bukan luas akses, tapi *kacamata*: developer membaca dengan lensa teknis (schema, physical type, SA Key), user membaca dengan lensa bisnis (deskripsi, SLA, makna kolom). Visi cross-team adalah tanggung jawab `admin` (steward), bukan `developer`. Detail di [docs/personas.md](docs/personas.md).

---

## Arsitektur

```mermaid
graph TD
    subgraph Client ["Client Layer (Browser)"]
        User(["User / Developer"])
        Admin(["Admin / Root"])
    end

    subgraph Gateway ["Gateway Layer"]
        Nginx["Nginx Reverse Proxy<br/>(Rate Limit, Security, IP ACL)"]
    end

    subgraph Frontend ["Frontend Layer (Next.js 15)"]
        FEUser["frontend-user<br/>(Port 3000)"]
        FEAdmin["frontend-admin<br/>(Port 3001)"]
    end

    subgraph Backend ["Backend Layer (FastAPI)"]
        API["BeeScout Repository API<br/>(Port 8888)"]

        subgraph Logic ["Internal Services"]
            Auth["JWT Auth & RBAC"]
            ContractSvc["Contract Management"]
            ApprovalSvc["Approval Workflow"]
            CatalogSvc["Rule Catalog"]
            ImportSvc["YAML Import/Validator"]
        end
    end

    subgraph Data ["Data Layer"]
        DB[("MongoDB<br/>(Isolated Network)")]
    end

    User -->|"app.domain.com"| Nginx
    Admin -->|"admin.domain.com"| Nginx

    Nginx --> FEUser
    Nginx --> FEAdmin
    Nginx -->|"/api/*"| API

    FEUser --> API
    FEAdmin --> API

    API --> Logic
    Logic --> DB
```

[Lihat detail arsitektur (Mermaid)](docs/architecture.mmd)

### Prinsip Keamanan (Defence in Depth)

```mermaid
graph LR
    A[Browser] --> B["Layer 1
    Nginx
    Rate limit · Headers
    IP ACL · server_tokens off"]
    B --> C["Layer 2
    Backend
    JWT auth · CORS whitelist
    RBAC per endpoint"]
    C --> D["Layer 3
    Database
    MongoDB di internal-net
    tidak pernah terekspos"]
```

---

## Komponen Utama

### Backend — `repository/`

FastAPI REST API dengan MongoDB. Menangani autentikasi JWT, RBAC, dan seluruh operasi Data Contract.

- Endpoint autentikasi: `/login`, `/logout`, `/user/me`
- Endpoint data contract: `/datacontract/lists`, `/datacontract/filter`, `/datacontract/add`, `/datacontract/gencn`
- Endpoint user management: `/user/create`
- Endpoint service account: `/sakey/lists`
- Health check: `/health`
- Rate limiting pada endpoint login via `slowapi`

### Frontend User — `frontend-user/`

Aplikasi Next.js 15 untuk pengguna dengan role **`business_user`** dan **`developer`**.

```mermaid
flowchart LR
    Login["Login
    JWT via httpOnly cookie"] --> Dashboard
    Dashboard["Dashboard
    Stats + kontrak terbaru"] --> Contracts
    Contracts["Data Contract
    Daftar + pencarian real-time"] --> Detail
    Detail["Detail Kontrak
    4 tab: Info · Model · Port · Contoh"]
    Dashboard --> Profile
    Profile["Profil
    Info akun + SA Keys"]
```

| Halaman | Fitur Utama |
|---|---|
| **Login** | Form + Zod validation, toast error, auto-redirect |
| **Dashboard** | Stats cards (kontrak / pemilik / tipe) + 6 kontrak terbaru |
| **Data Contract** | Tabel + pencarian real-time nama/nomor/pemilik/tipe |
| **Detail Kontrak** | 4 tab: Informasi, Struktur Data (kolom+flag), Koneksi, Contoh Data |
| **Profil** | Info akun, badge role/status, tabel Service Account Keys |

### Frontend Admin — `frontend-admin/`

Aplikasi Next.js 15 untuk pengguna dengan role **`admin`** dan **`root`**. Memiliki role guard di layout — akses non-admin langsung ditolak tanpa menyentuh halaman.

```mermaid
flowchart LR
    Login["Login
    Dark theme
    'Akses Terbatas'"] --> Guard{"Role
    Guard"}
    Guard -->|"admin / root"| Dashboard
    Guard -->|"user / developer"| Denied["Akses Ditolak"]
    Dashboard["Dashboard
    Stats + kontrak terbaru"] --> Contracts
    Dashboard --> NewContract
    Dashboard --> Users
    Dashboard --> Profile
    Contracts["Data Contract
    Daftar + cari"] --> Detail
    Detail["Detail
    5 tab + JSON Raw"] --> NewContract
    NewContract["Tambah Kontrak
    Multi-step form (4 langkah)"]
    Users["Manajemen User
    Buat akun baru
    (root only)"]
    Profile["Profil Admin
    Info akun + SA Keys"]
```

| Halaman | Fitur Utama |
|---|---|
| **Login** | Dark theme, "Akses Terbatas", error dari server |
| **Dashboard** | Stats cards + 6 kontrak terbaru + tombol aksi cepat |
| **Data Contract** | Tabel semua kontrak, pencarian, badge tipe berwarna |
| **Detail Kontrak** | 5 tab: Informasi, Struktur Data, Koneksi, Contoh Data, **JSON Raw** |
| **Tambah Kontrak** | Multi-step form 4 langkah dengan indikator progres |
| **Manajemen User** | Form buat user baru, hanya aktif untuk role `root` |
| **Profil Admin** | Info akun, avatar, badge peran/status, SA Keys |

#### Multi-Step Form — Tambah Kontrak

```mermaid
graph LR
    S1["Step 1
    Informasi Dasar
    Nomor · Tipe · Nama Pemilik · Deskripsi"]
    S2["Step 2
    SLA & Pemangku Ketersediaan · Frekuensi Retensi · Stakeholders"]
    S3["Step 3
    Struktur & Koneksi Definisi kolom Port & properties"]
    S4["Step 4
    Tinjauan Preview JSON Submit ke backend"]

    S1 -->|"Validasi"| S2
    S2 -->|"Opsional"| S3
    S3 -->|"Opsional"| S4
    S4 -->|"Simpan"| Done["Tersimpan Redirect ke daftar"]
```

### Nginx — `nginx/`

Reverse proxy yang menangani routing domain, keamanan, dan rate limiting. Konfigurasi domain-agnostic via environment variable — tidak ada yang hardcoded.

```mermaid
graph TD
    Req[Request masuk] --> DomainCheck{Domain?}
    DomainCheck -->|"app.domain.com"| UserFE["→ frontend-user:3000"]
    DomainCheck -->|"admin.domain.com"| IPCheck{IP diizinkan?}
    IPCheck -->|"Ya"| AdminFE["→ frontend-admin:3001"]
    IPCheck -->|"Tidak"| Block["403 Forbidden"]
    DomainCheck -->|"/api/*"| RateCheck{Rate limit OK?}
    RateCheck -->|"OK"| BackendFE["→ backend:8888"]
    RateCheck -->|"Exceeded"| Throttle["429 Too Many Requests"]
```

---

## Stack Teknologi

| Komponen | Stack |
|---|---|
| Backend | Python · FastAPI · MongoDB · PyJWT · slowapi |
| Frontend | Next.js 15 · TypeScript · Tailwind CSS · shadcn/ui |
| State & Data | TanStack Query · Axios · React Hook Form · Zod |
| Gateway | Nginx (Alpine) |
| Containerisasi | Docker · Docker Compose v2 |

---

## Struktur Repo

```
beescout/
├── repository/           ← Backend (FastAPI + MongoDB)
│   ├── app/
│   │   ├── core/         ← Auth, config, rate limiter
│   │   ├── model/        ← Pydantic models
│   │   └── main.py       ← FastAPI entry point
│   └── infra/            ← Dockerfile, requirements
│
├── frontend-user/        ← Next.js 15 untuk role: user, developer
│   └── src/
│       ├── app/          ← Pages: login, dashboard, contracts, profile
│       ├── components/   ← shadcn/ui + layout
│       └── lib/api/      ← Axios client + API calls
│
├── frontend-admin/       ← Next.js 15 untuk role: admin, root
│   └── src/
│       ├── app/          ← Pages: dashboard, contracts CRUD, users, profile
│       ├── components/   ← shadcn/ui + layout (dark sidebar)
│       └── lib/api/      ← Admin-specific API calls
│
├── nginx/                ← Reverse proxy (env-variable driven)
│   └── templates/        ← nginx.conf template
│
├── scripts/install/      ← Wizard klik-untuk-jalan (Mac/Win/Linux)
├── docker-compose.yml    ← Production orchestrator
├── docker-compose.dev.yml← Development overrides
├── Makefile              ← Shortcut commands
├── .env.example          ← Template semua environment variables
├── getting-started.md    ← Panduan setup lengkap
└── README.md             ← Dokumen ini
```

---

## Dokumentasi

### Panduan setup & onboarding

| Dokumen | Untuk siapa |
|---|---|
| [Quick Start (non-tech)](docs/quick-start-non-tech.md) | Panduan klik-untuk-jalan untuk pengguna non-teknis |
| [Getting Started](getting-started.md) | Setup lokal lengkap untuk developer, troubleshooting infra |
| [Contributor Onboarding](docs/contributor-onboarding.md) | Kontribusi pertama dalam 30 menit |
| [Pemulihan Akun Root (Break-Glass)](docs/recover-root.md) | Prosedur darurat saat kredensial root hilang |

### Referensi konvensi & konsep

| Dokumen | Isi |
|---|---|
| [AGENTS.md](AGENTS.md) | Konvensi kode, guardrails AI, gotchas teknis |
| [.claude/skills/](.claude/skills/) | Skill agent bersama: alur kerja BeeScout dan dua skill upstream yang terbukti membantu ([ADR-0010](docs/adr/0010-adopt-agent-skills.md)) |
| [docs/personas.md](docs/personas.md) | 4 persona pengguna BeeScout |
| [docs/glossary.md](docs/glossary.md) | Kamus istilah teknis ↔ bisnis |
| [docs/sdlc.md](docs/sdlc.md) | Alur lengkap issue → release |
| [docs/form-buttons.md](docs/form-buttons.md) | Konvensi `type` di tombol form |
| [docs/credentials.md](docs/credentials.md) | Akun default untuk dev |
| [docs/ci_cd.md](docs/ci_cd.md) | Alur pengujian otomatis |
| [docs/release.md](docs/release.md) | Panduan rilis maintainer: gerbang sebelum tag, langkah rilis, rollback |

### Fitur

| Dokumen | Isi |
|---|---|
| [docs/approval_workflow.md](docs/approval_workflow.md) | Alur persetujuan perubahan kontrak |
| [docs/rule_catalog.md](docs/rule_catalog.md) | Katalog aturan kualitas |
| [docs/yaml_import.md](docs/yaml_import.md) | Import YAML & validasi schema |
| [docs/integration-api.md](docs/integration-api.md) | Integrasi aplikasi luar: SA Key ber-scope, `GET /contracts` dan detail ODCS, sinkron `updatedSince` |

### API Reference

Dokumentasi API interaktif tersedia saat aplikasi berjalan:

- **Swagger UI**: [http://app.localhost/api/docs](http://app.localhost/api/docs)
- **ReDoc**: [http://app.localhost/api/redoc](http://app.localhost/api/redoc)
- **Postman Collection**: [docs/api/](docs/api/) — koleksi auto-generated dari OpenAPI, siap di-import ke Postman. Regenerate dengan `make regen-postman` setelah ada perubahan endpoint.

### Referensi eksternal

- [Open Data Contract Standard (ODCS)](https://github.com/bitol-io/open-data-contract-standard)
- [datacontract.com](https://datacontract.com)
- [Data Mesh Architecture](https://www.datamesh-architecture.com/)

---

## Lisensi

BeeScout dirilis di bawah **GNU Affero General Public License v3.0 (AGPL-3.0)** — lihat [LICENSE](LICENSE).

**Singkatnya**:

- **✅ Boleh**: pakai bebas (self-host, modifikasi, komersial)
- **⚠️ Wajib bagi**: yang mendeploy versi modifikasi sebagai layanan ke pengguna lain (web/API) — source code modifikasi wajib disediakan kepada komunitas.
- **Tidak ada kewajiban tambahan** untuk modifikasi internal yang tidak dideploy ke pengguna lain.

Alasan memilih AGPL ada di [docs/adr/0002-agpl-3-license.md](docs/adr/0002-agpl-3-license.md).

---

## Bergabung di Komunitas

> *"Data governance terbaik bukan yang paling mahal tools-nya, tapi yang paling banyak orang mau ikut menjaga."*

Apapun peran Anda di organisasi — engineer, analis, PM, manajer data — ada cara untuk berkontribusi di BeeScout. Kalau Anda merasa proyek ini bisa lebih baik, **andalah yang proyek ini butuhkan**.

Mulai dari [docs/contributor-onboarding.md](docs/contributor-onboarding.md). Kami tunggu di [Issues](https://github.com/alamanda-projects/beescout/issues) atau [Discussions](https://github.com/alamanda-projects/beescout/discussions).
