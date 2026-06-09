"""
migrate.py — Add project management tables to lca.db
Run: python migrate.py
"""
import sqlite3
import os

DB = "lca.db"

if not os.path.exists(DB):
    print(f"ERROR: {DB} not found. Make sure you're in the lca-lab folder.")
    exit(1)

conn = sqlite3.connect(DB)

conn.executescript("""
CREATE TABLE IF NOT EXISTS project (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT,
    location    TEXT,
    building_type TEXT,
    floor_area  REAL,
    created_at  TEXT DEFAULT (datetime('now')),
    updated_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS project_assembly (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL,
    name        TEXT NOT NULL,
    notes       TEXT,
    created_at  TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS assembly_item (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    assembly_id  INTEGER NOT NULL,
    process_uuid TEXT NOT NULL,
    quantity     REAL DEFAULT 1,
    unit         TEXT DEFAULT 'piece',
    lifespan_yr  REAL DEFAULT 0,
    transport_km REAL DEFAULT 0,
    notes        TEXT,
    FOREIGN KEY (assembly_id) REFERENCES project_assembly(id) ON DELETE CASCADE
);
""")

conn.commit()

# Verify
tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
print("All tables in lca.db:")
for t in tables:
    count = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"  {t:<30} {count:>6} rows")

conn.close()
print("\nMigration complete!")
