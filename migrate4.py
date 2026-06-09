"""
Migration 4 — Transport Fuel Type Storage
==========================================
Adds to lifecycle_stage:
  - fuel_type    TEXT  DEFAULT 'diesel'
                       diesel / biodiesel / cng / electric / custom
  - custom_ef    REAL  DEFAULT 0
                       user-defined emission factor kg CO₂/tonne·km
                       only used when fuel_type = 'custom'

Run: python migrate4.py
"""

import sqlite3

DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"

def run():
    print(f"Connecting to: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    cur  = conn.cursor()

    existing = [r[1] for r in cur.execute("PRAGMA table_info(lifecycle_stage)").fetchall()]
    print(f"\nExisting lifecycle_stage columns: {existing}")

    additions = [
        ("fuel_type", "TEXT DEFAULT 'diesel'",
         "diesel / biodiesel / cng / electric / custom"),
        ("custom_ef",  "REAL DEFAULT 0",
         "override EF kg CO₂/tonne·km when fuel_type=custom"),
    ]

    for col, typedef, desc in additions:
        if col not in existing:
            cur.execute(f"ALTER TABLE lifecycle_stage ADD COLUMN {col} {typedef}")
            print(f"  + lifecycle_stage.{col}  ({desc})")
        else:
            print(f"  . lifecycle_stage.{col} already exists")

    conn.commit()

    print("\nFinal lifecycle_stage columns:")
    for r in cur.execute("PRAGMA table_info(lifecycle_stage)").fetchall():
        print(f"  [{r[0]}] {r[1]:<25} {r[2]}")

    print("""
Fuel Emission Factors (kg CO2 / tonne.km):
  truck_20t   diesel=0.062  biodiesel=0.021  cng=0.055  electric=0.011
  small_truck diesel=0.197  biodiesel=0.068  cng=0.175  electric=0.035
  rail        diesel=0.028  electric=0.006
  ship        diesel=0.010  biodiesel=0.004
  inland      diesel=0.033  biodiesel=0.012
  custom      -> user enters own EF
""")

    print("All tables:")
    for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall():
        count = conn.execute(f"SELECT COUNT(*) FROM [{r[0]}]").fetchone()[0]
        print(f"  {r[0]:<40} {count:>8} rows")

    print("\nMigration 4 complete!")
    conn.close()

if __name__ == "__main__":
    run()
