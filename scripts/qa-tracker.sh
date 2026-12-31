#!/usr/bin/env bash
# QA — validasi docs/tracker/data.js (JSON valid, status dikenal, rujukan ada).
# Jalankan dari root repo:
#   bash scripts/qa-tracker.sh
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - <<'PY'
import json, sys

raw = open("docs/tracker/data.js", encoding="utf-8").read()
try:
    data = json.loads(raw.split("window.TRACKER =", 1)[1].strip().rstrip(";"))
except (IndexError, ValueError) as e:
    sys.exit(f"✗ data.js bukan JSON valid: {e}")

STATUS = {"backlog", "siap", "dikerjakan", "review", "terblokir", "selesai"}
errors = []
tasks = {t["id"]: t for t in data["tasks"]}
milestones = {m["id"] for m in data["milestones"]}
if len(tasks) != len(data["tasks"]):
    errors.append("id task ganda")
for t in data["tasks"]:
    i = t["id"]
    if t["status"] not in STATUS:
        errors.append(f"{i}: status '{t['status']}' tidak dikenal")
    if t["milestone"] not in milestones:
        errors.append(f"{i}: milestone '{t['milestone']}' tidak ada")
    errors += [f"{i}: depends '{d}' tidak ada" for d in t["depends"] if d not in tasks]
    if t["status"] == "review" and not t["pr"]:
        errors.append(f"{i}: status review wajib punya nomor pr")
    if t["status"] == "dikerjakan" and not t["branch"]:
        errors.append(f"{i}: status dikerjakan wajib punya branch")
    if t["private"] and any(isinstance(r, int) for r in t["refs"]):
        errors.append(f"{i}: task private tidak boleh merujuk issue publik")
if errors:
    sys.exit("\n".join(f"✗ {e}" for e in errors))
print(f"OK — {len(tasks)} task, {len(milestones)} milestone.")
PY
