# ADR-0010: Skill addyosmani/agent-skills sebagai cara kerja default SDLC

**Status**: Proposed
**Tanggal**: 2026-12-19
**Decider**: @haninp
**Diskusi**: [#181](https://github.com/alamanda-projects/beescout/issues/181)

---

## Konteks

BeeScout sudah punya SDLC 7 tahap ([docs/sdlc.md](../sdlc.md)), tetapi sebagian isinya masih berupa checklist tanpa langkah kerja, terutama untuk debugging, security, dan rilis. Skill agent BeeScout juga tersimpan di folder yang di-ignore git, sehingga kontributor lain tidak mendapatkannya.

Kontributor bisa memakai agent dan model apa pun, dan proyek ini tidak bisa memeriksanya. Aturan karena itu harus terbaca oleh banyak agent, dan kualitas harus dijaga di PR, bukan lewat pilihan alat.

## Keputusan

**Skill dari [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) menjadi cara kerja default di tiap tahap. BeeScout hanya menulis pengecualiannya.**

- Sembilan skill disalin ke `.claude/skills/` dengan awalan `beescout-`. Awalan ini mencegah skill bernama sama yang terpasang global di komputer kontributor mengalahkan versi repo.
- Tiap skill punya blok "Konteks BeeScout" yang mengalahkan teks aslinya. Teks asli tidak diubah, supaya mudah dibandingkan dengan upstream.
- `AGENTS.md` menjadi sumber aturan untuk semua agent. `CLAUDE.md` hanya mengimpornya.
- `opencode.jsonc` dan agent `reviewer` disediakan untuk OpenCode.
- Yang tetap milik BeeScout: uji per persona, tata kelola, squash-merge, dan aturan teknis proyek.
- Memakai AI atau skill ini **tidak wajib**. Yang wajib adalah Definition of Done.

## Alternatif yang ditolak

| Alternatif | Alasan |
|---|---|
| Memasang seluruh plugin | Sebagian skill berlawanan dengan nama branch dan squash-merge kita, dan isinya berubah mengikuti rilis upstream |
| Mengganti SDLC sepenuhnya | Uji per persona dan tata kelola proyek tidak dibahas di skill tersebut |
| Cukup aturan tertulis di `CLAUDE.md` | Tidak mencakup langkah debugging, security, dan rilis |

## Konsekuensi

**Positif**
- Kontributor mendapat aturan dan skill yang sama begitu clone, tanpa memasang apa pun.
- Cara kerjanya mengikuti praktik yang sudah dikenal banyak developer.

**Negatif**
- Pembaruan upstream harus diambil manual.
- Perubahan berisiko tinggi menjadi lebih lambat karena perlu review dari konteks baru.

**Batasan**
- Ini kumpulan praktik, bukan standar resmi atau sertifikasi.
- Skill hanya instruksi yang bisa dilewatkan agent. Penegakannya ada di CI.

## Bukti

Uji A/B dengan dan tanpa skill **belum dijalankan**. Hasilnya dicatat di sini sebelum status menjadi Diterima. Skill yang tidak membuat perbedaan dikeluarkan dari daftar.

## Memperbarui dari upstream

1. Bandingkan `.claude/skills/beescout-<nama>/` dengan `skills/<nama>/` di upstream.
2. Ambil perubahan yang berguna di luar blok `beescout:start` sampai `beescout:end`.
3. Perbarui nomor versi dan commit di blok tersebut.
