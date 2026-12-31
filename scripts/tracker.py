#!/usr/bin/env python3
"""Perbarui docs/tracker tanpa mengedit file dengan tangan.

  python3 scripts/tracker.py mulai T07 --siapa "nama atau model" --ket "menulis test" --branch fix/7-x
  python3 scripts/tracker.py stop  T07 --ket "test lulus, menunggu tinjauan"
  python3 scripts/tracker.py set   T07 review --pr 123
  python3 scripts/tracker.py catat --siapa "nama atau model" --next "..." --log "..."

`mulai` dan `stop` juga mengisi panel "Sedang berjalan" (live.js, hanya di komputer ini, tidak di-commit).
Beberapa task sekaligus: T07,T08. Tambahkan --push untuk commit dan push data.js di branch aktif.
"""
import argparse, datetime, fcntl, json, pathlib, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA, LIVE = ROOT / "docs/tracker/data.js", ROOT / "docs/tracker/live.js"


def read(path, var, default=None):
    if not path.exists():
        return "", default
    head, body = path.read_text(encoding="utf-8").split(f"window.{var} =", 1)
    return head, json.loads(body.strip().rstrip(";"))


def write(path, var, head, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"{head}window.{var} = {json.dumps(value, indent=2, ensure_ascii=False)};\n", encoding="utf-8")
    tmp.replace(path)  # atomik: browser tidak pernah membaca file setengah jadi


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("aksi", choices=["mulai", "stop", "set", "catat"])
    p.add_argument("task", nargs="?", default="")
    p.add_argument("status", nargs="?")
    for name in ("siapa", "ket", "branch", "next", "log"):
        p.add_argument(f"--{name}")
    p.add_argument("--pr", type=int)
    p.add_argument("--push", action="store_true")
    a = p.parse_args()
    now = datetime.datetime.now()
    stamp = now.strftime("%Y-%m-%d %H:%M")
    ids = [i for i in a.task.split(",") if i]
    if a.aksi != "catat" and not ids:
        p.error("sebutkan id task")
    if a.aksi == "set" and not a.status:
        p.error("sebutkan status")

    with open(ROOT / "docs/tracker/.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        head, data = read(DATA, "TRACKER")
        tasks = {t["id"]: t for t in data["tasks"]}
        unknown = [i for i in ids if i not in tasks]
        if unknown:
            sys.exit(f"✗ task tidak dikenal: {', '.join(unknown)}")
        for i in ids:
            t = tasks[i]
            if a.aksi == "mulai" and t["status"] in ("backlog", "siap"):
                t["status"] = "dikerjakan"
            if a.aksi == "set":
                t["status"] = a.status
            if a.branch:
                t["branch"] = a.branch
            if a.pr:
                t["pr"] = a.pr
            t["updated"] = stamp
        if a.next:
            data["next"] = a.next
        if a.log:
            data["log"].append({"date": stamp, "who": a.siapa or "Tidak disebut", "text": a.log})
        data["updated"] = stamp
        write(DATA, "TRACKER", head, data)

        if a.aksi in ("mulai", "stop"):
            _, live = read(LIVE, "LIVE", {"running": [], "recent": []})
            same = [r for r in live["running"] if set(r["tasks"]) & set(ids)]
            live["running"] = [r for r in live["running"] if r not in same]
            if a.aksi == "mulai":
                live["running"].append({"tasks": ids, "who": a.siapa or "Tidak disebut", "text": a.ket or "", "since": now.isoformat(timespec="seconds")})
            else:
                live["recent"] = [{"tasks": ids, "text": a.ket or "Selesai", "at": stamp}] + live["recent"][:4]
            write(LIVE, "LIVE", "", live)

        subprocess.run(["bash", "scripts/qa-tracker.sh"], cwd=ROOT, check=True)
        if a.push:
            branch = subprocess.run(["git", "branch", "--show-current"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
            if branch == "main":
                sys.exit("✗ jangan push langsung ke main, pakai branch dan PR")
            if subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(DATA)], cwd=ROOT).returncode:
                subprocess.run(["git", "commit", "-qm", f"docs(tracker): {a.aksi} {a.task} {a.status or ''}".rstrip(), "--", str(DATA)], cwd=ROOT, check=True)
                subprocess.run(["git", "push", "-q"], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
