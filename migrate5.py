"""
Migration 5 — Full ILCD Dataset Schema
=======================================
Adds 6 new tables to support all 8 ILCD folders:
  - contact        (contacts folder)
  - epd_source     (sources folder)
  - flow           (flows folder)
  - flow_property  (flowproperties folder)
  - unit_group     (unitgroups folder)
  - lcia_method    (lciamethods folder)

Also adds to existing `process` table:
  - contact_uuid   TEXT  → links to contact table
  - source_uuid    TEXT  → links to epd_source table (PDF)
  - pdf_uri        TEXT  → local PDF filename from sources
  - mass_per_unit  REAL  → auto-filled from flows table
  - density        REAL  → auto-filled from flows table
  - valid_from     TEXT
  - valid_until    TEXT
  - version        TEXT

Run: python migrate5.py
"""

import sqlite3

DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"

TABLES = {
    "contact": """
        CREATE TABLE IF NOT EXISTS contact (
            uuid         TEXT PRIMARY KEY,
            short_name   TEXT,
            full_name    TEXT,
            address      TEXT,
            telephone    TEXT,
            telefax      TEXT,
            email        TEXT,
            website      TEXT,
            timestamp    TEXT,
            version      TEXT,
            created_at   TEXT DEFAULT (datetime('now'))
        )
    """,
    "epd_source": """
        CREATE TABLE IF NOT EXISTS epd_source (
            uuid         TEXT PRIMARY KEY,
            short_name   TEXT,
            pdf_uri      TEXT,
            description  TEXT,
            timestamp    TEXT,
            version      TEXT,
            created_at   TEXT DEFAULT (datetime('now'))
        )
    """,
    "flow": """
        CREATE TABLE IF NOT EXISTS flow (
            uuid             TEXT PRIMARY KEY,
            name_en          TEXT,
            name_de          TEXT,
            category_l0      TEXT,
            category_l1      TEXT,
            category_l2      TEXT,
            flow_type        TEXT,
            cas_number       TEXT,
            mass_per_unit    REAL,
            density          REAL,
            unit             TEXT,
            unit_group_uuid  TEXT,
            timestamp        TEXT,
            version          TEXT,
            created_at       TEXT DEFAULT (datetime('now'))
        )
    """,
    "flow_property": """
        CREATE TABLE IF NOT EXISTS flow_property (
            uuid            TEXT PRIMARY KEY,
            name_en         TEXT,
            name_de         TEXT,
            category        TEXT,
            unit_group_uuid TEXT,
            timestamp       TEXT,
            version         TEXT,
            created_at      TEXT DEFAULT (datetime('now'))
        )
    """,
    "unit_group": """
        CREATE TABLE IF NOT EXISTS unit_group (
            uuid            TEXT PRIMARY KEY,
            name_en         TEXT,
            name_de         TEXT,
            category        TEXT,
            reference_unit  TEXT,
            units_json      TEXT,
            timestamp       TEXT,
            version         TEXT,
            created_at      TEXT DEFAULT (datetime('now'))
        )
    """,
    "lcia_method": """
        CREATE TABLE IF NOT EXISTS lcia_method (
            uuid            TEXT PRIMARY KEY,
            name_en         TEXT,
            name_de         TEXT,
            indicator_code  TEXT,
            unit            TEXT,
            category        TEXT,
            methodology     TEXT,
            timestamp       TEXT,
            version         TEXT,
            created_at      TEXT DEFAULT (datetime('now'))
        )
    """,
}

PROCESS_COLUMNS = [
    ("contact_uuid",  "TEXT DEFAULT ''"),
    ("source_uuid",   "TEXT DEFAULT ''"),
    ("pdf_uri",       "TEXT DEFAULT ''"),
    ("mass_per_unit", "REAL DEFAULT 0"),
    ("density",       "REAL DEFAULT 0"),
    ("valid_from",    "TEXT DEFAULT ''"),
    ("valid_until",   "TEXT DEFAULT ''"),
    ("version",       "TEXT DEFAULT ''"),
]

def run():
    print(f"Connecting to: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    cur  = conn.cursor()

    # ── Create new tables ─────────────────────────────────────────
    print("\nCreating new tables:")
    for name, sql in TABLES.items():
        cur.execute(sql)
        count = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"  ✓ {name:<20} ({count} rows)")

    # ── Add columns to process ────────────────────────────────────
    print("\nAdding columns to process table:")
    existing = [r[1] for r in cur.execute("PRAGMA table_info(process)").fetchall()]
    for col, typedef in PROCESS_COLUMNS:
        if col not in existing:
            cur.execute(f"ALTER TABLE process ADD COLUMN {col} {typedef}")
            print(f"  + process.{col}")
        else:
            print(f"  . process.{col} already exists")

    conn.commit()

    # ── Summary ───────────────────────────────────────────────────
    print("\nAll tables:")
    for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall():
        count = conn.execute(f"SELECT COUNT(*) FROM [{r[0]}]").fetchone()[0]
        print(f"  {r[0]:<40} {count:>8} rows")

    print("""
Migration 5 complete!
Next step: run import_epd.py to populate the new tables.

  python import_epd.py "C:\\path\\to\\ILCD"
""")
    conn.close()

if __name__ == "__main__":
    run()
