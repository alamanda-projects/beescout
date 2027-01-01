# Import & Validasi YAML

BeeScout mendukung pengelolaan Data Contract secara deklaratif menggunakan file YAML yang mengikuti [**BeeScout standard**](../data-contract/docs/README.md) (lihat juga [contoh kanonik](../data-contract/examples/full.yaml)). Untuk perbandingan dengan ODCS sebagai standar industri komparasi, lihat [comparison-odcs.md](../data-contract/docs/comparison-odcs.md). Konverter dua arah ODCS↔BeeScout di-track di [#100](https://github.com/alamanda-projects/beescout/issues/100) dan [#101](https://github.com/alamanda-projects/beescout/issues/101).

## 🛡️ Lapisan Validasi

Sistem melakukan validasi berlapis saat file YAML diunggah:

1. **Layer 1: YAML Syntax**: Memastikan file adalah format YAML yang valid. Parsing dijalankan di threadpool agar event loop tidak tertahan.
2. **Layer 2: Struktur**: Bentuk dokumen diperiksa sebelum isi divalidasi — `metadata` harus mapping; `metadata.description` dan `metadata.sla` harus mapping; `metadata.stakeholders`, `metadata.quality`, `metadata.consumer`, `model`, dan `ports` harus list berisi mapping; `model[].quality` harus list berisi mapping; `model[].semantic` harus mapping. Field opsional yang bernilai `null` diperlakukan sama seperti tidak ada (`metadata` dan `model` tetap wajib berupa objek). Struktur yang salah membuat `/contracts/validate-yaml` mengembalikan `200` dengan `valid: false` (`layer: yaml_structure`), sedangkan `/contracts/import-yaml` mengembalikan `422`.
3. **Layer 3: BeeScout Schema**:
    - Memastikan adanya field wajib (`standard_version`, `metadata`, `name`, `owner`, dll).
    - Memvalidasi tipe data (misal: `retention` harus integer).
    - Memvalidasi nilai enum (misal: `role` stakeholder harus sesuai BeeScout standard).
4. **Layer 4: Model `All`**: Sebelum lolos validasi atau disimpan, dokumen dicocokkan dengan model Pydantic `All`. Tanggal YAML dinormalisasi menjadi string ISO terlebih dahulu. Saat import, field milik server (`created_by`, `managers`, `approval_status`, `pending_*`, `approval_id`) diabaikan dan diisi sistem.

**Batas ukuran file**: unggahan YAML maksimal **512 KB**. File yang lebih besar ditolak dengan HTTP `413` dan pesan yang menyebut batas ukuran. Dokumen dengan alias YAML berlebihan juga ditolak sebagai tidak valid: batasnya **50.000 simpul**, total teks **2.000.000 karakter** (termasuk pengulangan alias), dan kedalaman bersarang maksimal **50 tingkat**. Nilai yang tidak dapat disimpan MongoDB juga ditolak: kunci mapping harus string tanpa karakter NUL, bilangan bulat harus dalam rentang 64-bit bertanda, dan tipe nilai yang didukung hanya teks, angka, boolean, `null`, daftar, mapping, dan tanggal.

## 📏 Validasi Nilai Kontrak (#184 / ADR-0008)

Prinsipnya **ketat saat menulis, longgar saat membaca**. Model Pydantic tetap longgar agar kontrak lama tetap bisa dibaca (mis. `GET /datacontract/filter` tetap `200`), tetapi nilai yang ditulis diperiksa oleh `contract_value_errors()` di [`repository/app/core/contract_rules.py`](../repository/app/core/contract_rules.py). Aturan ini diterapkan di `/datacontract/add`, `/datacontract/update`, `/contracts/validate-yaml`, dan `/contracts/import-yaml` (sesudah pemeriksaan wajib yang sudah ada). Jalur persetujuan (`vote_approval`) tidak menerapkannya.

Yang diperiksa (field opsional yang kosong/`null` diterima):

- `metadata.type` ∈ `CSV | JSON | Table | BigQuery View | dataset | api | stream | report | model`; `metadata.consumption_mode` ∈ `Analytical | Operational`.
- `dimension` rule kualitas dataset & kolom ∈ `completeness | validity | accuracy | security | uniqueness | timeliness | consistency`; `severity` ∈ `low | medium | high`; `impact` ∈ `operational | financial | regulatory | reputational`.
- `sla.availability_unit` ∈ `h | d`; `sla.frequency_unit` ∈ `m | h | d`; `availability_start`, `availability_end`, `frequency` tidak negatif.
- `sla.retention_unit` ∈ `tahun | bulan | pekan | hari | jam` atau singkatan `y | m | w | d | h` (`m` = bulan). `retention` 0 sampai setara 100 tahun: `tahun`/`y` 100, `bulan`/`m` 1200, `pekan`/`w` 5218, `hari`/`d` 36525, `jam`/`h` 876600; tanpa unit maksimal 100.
- `effective_date`, `expiry_date`, `stakeholders[].date_in`, `stakeholders[].date_out` harus tanggal ISO nyata (`YYYY-MM-DD`, boleh datetime ISO). `expiry_date` tidak boleh sebelum `effective_date`; `date_out` tidak boleh sebelum `date_in`.
- `stakeholders[].role` ∈ `owner | producer | consumer | reviewer`. Empat peran lama (`engineer`, `analyst`, `architect`, `steward`) hanya ditoleransi di `/datacontract/update` bila peran yang sama sudah ada di `stakeholders` kontrak yang tersimpan (#114).
- `model[].column` tidak kosong dan unik (tanpa membedakan huruf besar/kecil dan spasi tepi).

Di `/datacontract/add`, `/datacontract/update`, dan `/contracts/import-yaml`, pelanggaran digabung dalam `detail` (422) dengan pemisah `; `; paling banyak 20 error ditampilkan, sisanya diringkas sebagai "dan N kesalahan lain". Di `/contracts/validate-yaml`, hasilnya `200` dengan `valid: false`, `layer: "contract_rules"`, dan daftar `errors` berisi semua pelanggaran. Kontrak lama yang tidak valid tetap bisa dibaca, tetapi update harus memperbaiki nilainya lebih dulu.

## 🛠️ Endpoints Terkait

| Method | Endpoint | Peran Minimal | Deskripsi |
|---|---|---|---|
| `POST` | `/contracts/validate-yaml` | `admin` | Validasi file tanpa menyimpannya. Mengembalikan error/warning detail. |
| `POST` | `/contracts/import-yaml` | `admin` | Validasi dan simpan kontrak ke database. |

## 📦 Contoh File YAML Standar

Contoh lengkap dapat dilihat di [data-contract/examples/full.yaml](../data-contract/examples/full.yaml).

Struktur minimal:
```yaml
standard_version: 0.5.0
metadata:
  version: 1.0.0
  type: CSV
  name: user_activity_logs
  owner: data_platform
  sla:
    retention: 30
    retention_unit: hari
model:
  - column: user_id
    logical_type: string
    is_primary: true
```

## 💡 Tips Import
- Gunakan endpoint `/validate-yaml` terlebih dahulu untuk mendapatkan feedback instan tanpa risiko duplikasi data.
- Jika `contract_number` tidak disertakan, sistem akan meng-generate nomor unik secara otomatis.

## 📤 Export ke ODCS (#101)

Kontrak BeeScout bisa diekspor ke format **ODCS v3** (Open Data Contract Standard) untuk dibagikan ke tim/tooling luar.

- **Endpoint**: `GET /datacontract/{contract_number}/export?format=odcs` → mengembalikan YAML (`Content-Disposition: attachment`, nama file `{cn}.odcs.yaml`). Akses sama dengan melihat kontrak.
- **UI**: tombol **Export ODCS** di tab **YAML** halaman detail kontrak (admin & user).
- **Pemetaan**: mengikuti [comparison-odcs.md](../data-contract/docs/comparison-odcs.md). Field overlap dipetakan ke padanan ODCS (`schema/properties`, `team/members`, `serviceLevelAgreements`, `quality`, `authoritativeDefinitions`).
- **Non-lossy**: field BeeScout-specific (`consumer[]`, `consumption_mode`, `frequency_cron`, `ports[]`, `is_clustered`/`is_audit`, `examples`) **tidak di-drop** — disimpan di `customProperties` ODCS, dengan catatan di header file.
- Konverter ada di [`repository/app/core/odcs_converter.py`](../repository/app/core/odcs_converter.py) (`beescout_to_odcs`).

## 📥 Import dari ODCS (#100)

Kontrak format **ODCS v3** bisa langsung diimport ke BeeScout — tidak perlu konversi manual.

- **Endpoint**: `POST /contracts/validate-yaml?format=odcs` dan `POST /contracts/import-yaml?format=odcs`. Saat `format=odcs`, YAML dikonversi ODCS→BeeScout (`odcs_to_beescout`) lalu lewat **jalur validasi & enforcement yang sama** dengan import BeeScout native (defense-in-depth tetap berlaku).
- **UI**: di modal **Import**, pilih **Format sumber: ODCS**. Validasi & warning konversi tampil sebelum konfirmasi simpan.
- **Warnings**: field ODCS-specific tanpa padanan BeeScout (`tenant`, `status`, `price`, dll) **di-drop dengan warning** (tidak menggagalkan). `standard_version` yang tidak ada diisi default `0.5.0`.
- **Field wajib**: hasil konversi tetap divalidasi schema BeeScout — ODCS yang kekurangan field wajib (mis. `description`, `stakeholders.email`) akan ditolak (422) agar integritas terjaga.
- **Round-trip**: BeeScout→ODCS→BeeScout lossless (field BeeScout-specific dipulihkan dari `customProperties`). Diuji di [`test_odcs_converter.py`](../repository/tests/test_odcs_converter.py).
- Konverter dua arah co-located di [`odcs_converter.py`](../repository/app/core/odcs_converter.py) (`beescout_to_odcs` + `odcs_to_beescout`) agar mapping tidak drift.
