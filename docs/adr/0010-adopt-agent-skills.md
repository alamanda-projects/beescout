# ADR-0010: Aturan agent di AGENTS.md, skill upstream hanya yang terbukti membantu

**Status**: Accepted
**Tanggal**: 2027-01-01
**Decider**: @haninp
**Diskusi**: [#181](https://github.com/alamanda-projects/beescout/issues/181)

---

## Konteks

BeeScout sudah punya SDLC 7 tahap ([docs/sdlc.md](../sdlc.md)), tetapi sebagian isinya masih berupa checklist tanpa langkah kerja, terutama untuk debugging, security, dan rilis. Skill agent BeeScout juga tersimpan di folder yang di-ignore git, sehingga kontributor lain tidak mendapatkannya.

Kontributor bisa memakai agent dan model apa pun, dan proyek ini tidak bisa memeriksanya. Aturan karena itu harus terbaca oleh banyak agent, dan kualitas harus dijaga di PR, bukan lewat pilihan alat.

## Keputusan

**Aturan bersama hidup di `AGENTS.md`; hanya skill upstream yang terbukti membuat perbedaan yang dipakai. BeeScout menulis pengecualiannya di sana.**

- `AGENTS.md` menjadi sumber aturan untuk semua agent. `CLAUDE.md` hanya mengimpornya.
- Dua skill dari [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) dipertahankan di `.claude/skills/` dengan awalan `beescout-`: `beescout-planning-and-task-breakdown` dan `beescout-doubt-driven-development`. Keduanya membuat perbedaan pada uji di bagian Bukti; awalan mencegah skill bernama sama yang terpasang global di komputer kontributor mengalahkan versi repo.
- Tiap skill yang dipertahankan punya blok "Konteks BeeScout" yang mengalahkan teks aslinya. Teks asli tidak diubah, supaya mudah dibandingkan dengan upstream.
- Tujuh skill upstream lain dikeluarkan setelah hasil uji tidak menunjukkan perbedaan. Aturan BeeScout yang hanya ada di blok "Konteks BeeScout"-nya dipindahkan ke `AGENTS.md`, `docs/sdlc.md`, `docs/release.md`, atau skill BeeScout yang cocok.
- Empat skill alur kerja BeeScout tetap: `resolve-issue`, `triage-issues`, `prepare-pr`, dan `cleanup-branches`.
- `opencode.jsonc` dan agent `reviewer` disediakan untuk OpenCode.
- Yang tetap milik BeeScout: uji per persona, tata kelola, squash-merge, dan aturan teknis proyek.
- Memakai AI atau skill ini **tidak wajib**. Yang wajib adalah Definition of Done.

## Alternatif yang ditolak

| Alternatif | Alasan |
|---|---|
| Memasang seluruh plugin | Sebagian skill berlawanan dengan nama branch dan squash-merge kita, dan isinya berubah mengikuti rilis upstream |
| Mengganti SDLC sepenuhnya | Uji per persona dan tata kelola proyek tidak dibahas di skill tersebut |
| Cukup aturan tertulis di `CLAUDE.md` | Tidak mencakup langkah debugging, security, dan rilis |
| Mempertahankan semua sembilan skill | Tujuh di antaranya tidak mengubah hasil uji; daftar skill yang panjang menambah beban tanpa manfaat terbukti |

## Konsekuensi

**Positif**
- Kontributor mendapat aturan yang sama begitu clone, tanpa memasang atau membuka skill apa pun.
- Hanya dua skill upstream yang terbukti menambah hasil yang perlu dirawat; pembaruan upstream lebih sedikit.
- Aturan yang sebelumnya hanya ada di skill tetap terbaca semua agent lewat `AGENTS.md` dan panduan proyek.

**Negatif**
- `AGENTS.md` memuat lebih banyak aturan karena menampung bagian yang berguna dari skill yang dikeluarkan.
- Pembaruan upstream untuk dua skill yang dipertahankan harus diambil manual.
- Perubahan berisiko tinggi menjadi lebih lambat karena perlu review dari konteks baru.
- Skill yang dikeluarkan tidak lagi tersedia sebagai bacaan langkah demi langkah di repo.

**Batasan**
- Ini kumpulan praktik, bukan standar resmi atau sertifikasi.
- Skill hanya instruksi yang bisa dilewatkan agent — bahkan pada uji ini dua percobaan "dengan" tidak membuka skill yang diuji. Penegakannya ada di CI.

## Bukti

**Cara.** Model `opencode-go/deepseek-v4.1-flash` di salinan repo sementara. Satu tugas kecil per skill, 2 kali dengan kesembilan skill dan 2 kali tanpa (36 percobaan). `AGENTS.md` sama di kedua sisi, kecuali daftar skill. Tiap tugas punya 5 kriteria yang ditetapkan sebelum percobaan. Tugas kode dinilai dengan test tersembunyi dan seluruh test repo; tugas tulisan dinilai tanpa label.

**Kriteria terpenuhi dari 5 (dengan | tanpa):**

| Skill | Dengan | Tanpa | Catatan |
|---|---|---|---|
| `planning-and-task-breakdown` | 5, 5 | 4, 3 | tanpa skill: kriteria terima tidak ada atau hanya di satu PR; satu rencana tidak menyebut skema zod form |
| `doubt-driven-development` | 5, 5 | 4, 4 | tanpa skill: kontrak lama yang belum punya field tidak disebut sebagai masalah |
| `spec-driven-development` | 5, 5 | 5, 5 | |
| `test-driven-development` | 5, 5 | 5, 5 | |
| `debugging-and-error-recovery` | 5, 5 | 5, 5 | |
| `security-and-hardening` | 5, 5 | 5, 5 | |
| `deprecation-and-migration` | 5, 5 | 5, 5 | |
| `code-review-and-quality` | 5, 5 | 5, 5 | |
| `shipping-and-launch` | 4, 4 | 4, 4 | keempatnya tidak menyebut backup dan cara kembali ke versi lama |

**Batasan.** Dua ulangan, satu model, satu tugas per skill; cukup untuk menyaring, bukan bukti statistik. Di dua dari 18 percobaan "dengan", agent tidak membuka skill yang diuji (satu debugging, satu test-driven).

**Skill yang dikeluarkan:** `spec-driven-development`, `test-driven-development`, `debugging-and-error-recovery`, `security-and-hardening`, `deprecation-and-migration`, `code-review-and-quality`, `shipping-and-launch`.

**Aturan memasukkan kembali skill upstream:** jalankan ulang uji dengan cara yang sama — satu tugas kecil, 5 kriteria ditetapkan sebelum percobaan, 2 kali dengan dan 2 kali tanpa, `AGENTS.md` sama di kedua sisi kecuali daftar skill. Skill baru hanya dipertahankan bila hasil "dengan" lebih baik daripada "tanpa" pada kriteria yang ditetapkan; catat hasilnya di ADR ini.

## Memperbarui dari upstream

1. Bandingkan `.claude/skills/beescout-<nama>/` dengan `skills/<nama>/` di upstream. Ini berlaku untuk skill yang masih dipertahankan.
2. Ambil perubahan yang berguna di luar blok `beescout:start` sampai `beescout:end`.
3. Perbarui nomor versi dan commit di blok tersebut.
