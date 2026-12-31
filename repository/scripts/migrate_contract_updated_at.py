"""
Backfill `updated_at` untuk kontrak lama (#145).

Kontrak yang dibuat sebelum fitur waktu ubah belum punya `updated_at`.
Migrasi ini mengisi:
- waktu pembuatan dari `_id` (ObjectId), dan/atau
- `resolved_at` approval `contract_change` berstatus `approved` yang terbaru
  untuk kontrak tersebut (string naif dibaca sebagai UTC).

Nilai diambil yang terbaru di antara keduanya, tidak pernah melebihi waktu
sekarang, dan memakai waktu sekarang bila keduanya tidak tersedia.

Hanya kontrak yang `updated_at`-nya tidak ada, null, atau kosong yang
disentuh, dan filter update memuat syarat kosong itu juga supaya tulisan
yang datang bersamaan tidak tertimpa. Idempoten — run kedua = 0 perubahan.
Dry-run default; `--apply` untuk menulis.

Pemakaian (via container backend yang punya akses Mongo):

    make migrate-contract-updated-at           # dry-run
    make migrate-contract-updated-at APPLY=1   # eksekusi
"""

import argparse
import asyncio

from bson import ObjectId

from app.core.connection import database, col_dgr, col_apr
from app.core.timestamps import format_utc, parse_utc, utc_now_dt

dccollection = database[col_dgr]
aprcollection = database[col_apr]

# Kontrak yang updated_at-nya belum ada / null / kosong.
_EMPTY_UPDATED_AT = {
    "$or": [
        {"updated_at": {"$exists": False}},
        {"updated_at": None},
        {"updated_at": ""},
    ]
}


def _created_at_from_id(value):
    """Waktu pembuatan dari ObjectId (UTC naif), atau None."""
    try:
        if isinstance(value, ObjectId):
            oid = value
        elif isinstance(value, str) and ObjectId.is_valid(value):
            oid = ObjectId(value)
        else:
            return None
        return parse_utc(oid.generation_time)
    except Exception:
        return None


async def _approved_resolved_at() -> dict:
    """Peta contract_number → resolved_at terbaru dari approval disetujui."""
    cursor = aprcollection.find(
        {
            "status": "approved",
            "$or": [{"type": "contract_change"}, {"type": {"$exists": False}}],
        },
        {"_id": 0, "contract_number": 1, "resolved_at": 1},
    )
    approvals = await cursor.to_list(None)
    latest: dict = {}
    for approval in approvals:
        cn = approval.get("contract_number")
        resolved = parse_utc(approval.get("resolved_at"))
        if not cn or resolved is None:
            continue
        if cn not in latest or resolved > latest[cn]:
            latest[cn] = resolved
    return latest


async def main(apply: bool) -> int:
    now = utc_now_dt()
    cursor = dccollection.find(_EMPTY_UPDATED_AT, {"_id": 1, "contract_number": 1})
    contracts = await cursor.to_list(None)

    if not contracts:
        print("✓ Tidak ada kontrak tanpa updated_at — 0 kontrak diperbarui.")
        return 0

    approved_at = await _approved_resolved_at()

    print(f"Ditemukan {len(contracts)} kontrak tanpa updated_at.")
    print(f"Mode: {'EKSEKUSI' if apply else 'DRY-RUN'}\n")

    changed = 0
    for c in contracts:
        cn = c.get("contract_number", "<no-cn>")
        candidates = [
            ts for ts in (
                _created_at_from_id(c.get("_id")),
                approved_at.get(cn),
            )
            if ts is not None
        ]
        value = max(candidates) if candidates else now
        if value > now:
            value = now
        stamp = format_utc(value)

        print(f"  - {cn}: updated_at = {stamp}")
        if apply:
            await dccollection.update_one(
                {"_id": c["_id"], **_EMPTY_UPDATED_AT},
                {"$set": {"updated_at": stamp}},
            )
        changed += 1

    print()
    if apply:
        print(f"✓ {changed} kontrak diperbarui.")
    else:
        print(f"(dry-run — {changed} kontrak akan diperbarui; tambah --apply untuk eksekusi.)")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Backfill updated_at untuk kontrak lama (#145).",
    )
    parser.add_argument("--apply", action="store_true",
                        help="Eksekusi update (default: dry-run).")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(apply=args.apply)))
