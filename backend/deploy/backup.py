#!/usr/bin/env python3
"""Consistent online backup of the hub's SQLite database (safe while the hub writes), keeping the newest N copies.

usage: backup.py <sentra.db> <backup-dir> [keep=144]
The hub signing key next to the database is copied once: phones trust that key, losing it means re-provisioning them.
"""
import os, shutil, sqlite3, sys
from datetime import datetime

db, out = sys.argv[1], sys.argv[2]
keep = int(sys.argv[3]) if len(sys.argv) > 3 else 144
if not os.path.exists(db):
    sys.exit(f"no database at {db} yet")
os.makedirs(out, exist_ok=True)

target = os.path.join(out, f"sentra-{datetime.now():%Y%m%d-%H%M%S}.db")
src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
dst = sqlite3.connect(target)
with dst:
    src.backup(dst)
src.close(); dst.close()

key = os.path.join(os.path.dirname(db), "hub-signing-key.pem")
if os.path.exists(key) and not os.path.exists(os.path.join(out, "hub-signing-key.pem")):
    shutil.copy2(key, out)

copies = sorted(f for f in os.listdir(out) if f.startswith("sentra-") and f.endswith(".db"))
for old in copies[:-keep]:
    os.remove(os.path.join(out, old))
print(f"backup {target} ({os.path.getsize(target) // 1024} KiB), {min(len(copies), keep)} kept")
