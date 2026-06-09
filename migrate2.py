"""
Migration 2 — Project Type Split
=================================
Adds:
  - project.project_type   ('building' | 'product')
  - project.ref_flow_unit  (for product LCA: 'kg', 'piece', 'm2', etc.)
  - project.ref_flow_qty   (reference flow quantity, e.g. 1.0)
  - project.declared_unit  (what the product declares, e.g. '1 piece')
  - table: lifecycle_stage  (for product LCA projects)
  - table: stage_item       (processes inside a lifecycle stage)

Run: python migrate2.py
"""

import sqlite3, os

# DB is in the same folder as this script
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lca.db")

def run():
    print(f"Connecting to: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # ── 1. Add columns to project ──────────────────────────────────────────
    existing = [r[1] for r in cur.execute("PRAGMA table_info(project)").fetchall()]
    print(f"Existing project columns: {existing}")

    if "project_type" not in existing:
        cur.execute("ALTER TABLE project ADD COLUMN project_type TEXT NOT NULL DEFAULT 'building'")
        print("  + project.project_type")
    else:
        print("  . project.project_type already exists")

    if "ref_flow_unit" not in existing:
        cur.execute("ALTER TABLE project ADD COLUMN ref_flow_unit TEXT DEFAULT 'piece'")
        print("  + project.ref_flow_unit")
    else:
        print("  . project.ref_flow_unit already exists")

    if "ref_flow_qty" not in existing:
        cur.execute("ALTER TABLE project ADD COLUMN ref_flow_qty REAL DEFAULT 1.0")
        print("  + project.ref_flow_qty")
    else:
        print("  . project.ref_flow_qty already exists")

    if "declared_unit" not in existing:
        cur.execute("ALTER TABLE project ADD COLUMN declared_unit TEXT DEFAULT ''")
        print("  + project.declared_unit")
    else:
        print("  . project.declared_unit already exists")

    # ── 2. lifecycle_stage table ───────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS lifecycle_stage (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id  INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
            stage_code  TEXT NOT NULL,
            stage_name  TEXT NOT NULL,
            notes       TEXT DEFAULT '',
            created_at  TEXT NOT NULL
        )
    """)
    print("  + table: lifecycle_stage")

    # ── 3. stage_item table ────────────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS stage_item (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            stage_id        INTEGER NOT NULL REFERENCES lifecycle_stage(id) ON DELETE CASCADE,
            process_uuid    TEXT NOT NULL REFERENCES process(uuid),
            quantity        REAL NOT NULL DEFAULT 1.0,
            unit            TEXT NOT NULL DEFAULT 'kg',
            notes           TEXT DEFAULT ''
        )
    """)
    print("  + table: stage_item")

    conn.commit()

    # ── Print final state ──────────────────────────────────────────────────
    print("\nAll tables in lca.db:")
    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
        count = conn.execute(f"SELECT COUNT(*) FROM [{r[0]}]").fetchone()[0]
        print(f"  {r[0]:<35} {count:>8} rows")

    print("\nMigration 2 complete!")
    conn.close()

if __name__ == "__main__":
    run()
