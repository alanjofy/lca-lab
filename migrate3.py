"""
Migration 3 — Product LCA v3.2
================================
Adds:
  - stage_item.mass_kg           (mass in kg per declared unit, for A2 transport calc)
  - stage_item.transport_mode    (truck_20t / small_truck / rail / ship)
  - stage_item.transport_km      (distance in km from supplier to factory)
  - stage_item.waste_pct         (% of input material lost as waste in production)
  - stage_item.waste_destination (landfill / incineration / recycling / hazardous)
  - stage_item.is_energy         (1 = energy carrier item in A3)
  - lifecycle_stage.product_mass_kg    (finished product mass per declared unit, for A4/C2)
  - lifecycle_stage.packaging_mass_kg  (packaging mass per declared unit)
  - lifecycle_stage.transport_mode     (for A4/C2 stages)
  - lifecycle_stage.transport_km       (for A4/C2 stages)
  - lifecycle_stage.is_transport       (1 = A2/A4/C2 auto-calculated transport stage)
  - lifecycle_stage.is_waste_stage     (1 = C3/C4 waste treatment stage)
  - table: custom_product         (user-defined EPDs with manual impact values)
  - table: a3_waste               (waste streams generated in A3)

Run: python migrate3.py
"""

import sqlite3, os
from datetime import datetime

DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"

def run():
    print(f"Connecting to: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # ── 1. stage_item new columns ──────────────────────────────────
    si_cols = [r[1] for r in cur.execute("PRAGMA table_info(stage_item)").fetchall()]
    print(f"\nExisting stage_item columns: {si_cols}")

    additions = [
        ("mass_kg",           "REAL    DEFAULT 0",        "mass in kg per declared unit (for transport calc)"),
        ("transport_mode",    "TEXT    DEFAULT 'truck_20t'", "truck_20t / small_truck / rail / ship"),
        ("transport_km",      "REAL    DEFAULT 0",        "distance km from supplier to factory (A2)"),
        ("waste_pct",         "REAL    DEFAULT 0",        "% input lost as process waste (0-100)"),
        ("waste_destination", "TEXT    DEFAULT 'landfill'","landfill / incineration / recycling / hazardous"),
        ("is_energy",         "INTEGER DEFAULT 0",        "1 = energy carrier (electricity, gas, heat)"),
    ]
    for col, typedef, desc in additions:
        if col not in si_cols:
            cur.execute(f"ALTER TABLE stage_item ADD COLUMN {col} {typedef}")
            print(f"  + stage_item.{col}  ({desc})")
        else:
            print(f"  . stage_item.{col} already exists")

    # ── 2. lifecycle_stage new columns ────────────────────────────
    ls_cols = [r[1] for r in cur.execute("PRAGMA table_info(lifecycle_stage)").fetchall()]
    print(f"\nExisting lifecycle_stage columns: {ls_cols}")

    ls_additions = [
        ("product_mass_kg",   "REAL    DEFAULT 0",         "finished product mass kg per declared unit"),
        ("packaging_mass_kg", "REAL    DEFAULT 0",         "packaging mass kg per declared unit"),
        ("transport_mode",    "TEXT    DEFAULT 'truck_20t'","transport mode for A4/C2"),
        ("transport_km",      "REAL    DEFAULT 0",         "distance km for A4/C2"),
        ("is_transport",      "INTEGER DEFAULT 0",         "1 = auto-calculated transport stage (A2/A4/C2)"),
        ("is_waste_stage",    "INTEGER DEFAULT 0",         "1 = waste treatment stage (C3/C4)"),
    ]
    for col, typedef, desc in ls_additions:
        if col not in ls_cols:
            cur.execute(f"ALTER TABLE lifecycle_stage ADD COLUMN {col} {typedef}")
            print(f"  + lifecycle_stage.{col}  ({desc})")
        else:
            print(f"  . lifecycle_stage.{col} already exists")

    # ── 3. custom_product table ────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS custom_product (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            name           TEXT    NOT NULL,
            description    TEXT    DEFAULT '',
            manufacturer   TEXT    DEFAULT '',
            category_l0    TEXT    DEFAULT 'Custom',
            category_l2    TEXT    DEFAULT '',
            declared_unit  TEXT    DEFAULT 'kg',
            mass_per_unit  REAL    DEFAULT 1.0,
            -- Core LCIA values per declared unit
            gwp_total      REAL    DEFAULT 0,
            gwp_fossil     REAL    DEFAULT 0,
            gwp_biogenic   REAL    DEFAULT 0,
            odp            REAL    DEFAULT 0,
            ap             REAL    DEFAULT 0,
            ep_freshwater  REAL    DEFAULT 0,
            ep_marine      REAL    DEFAULT 0,
            ep_terrestrial REAL    DEFAULT 0,
            pocp           REAL    DEFAULT 0,
            adpe           REAL    DEFAULT 0,
            adpf           REAL    DEFAULT 0,
            penrt          REAL    DEFAULT 0,
            pert           REAL    DEFAULT 0,
            -- Waste indicators
            hwnd           REAL    DEFAULT 0,
            nhwd           REAL    DEFAULT 0,
            -- Recycled content
            recycled_pct   REAL    DEFAULT 0,
            -- Meta
            source         TEXT    DEFAULT '',
            valid_until    TEXT    DEFAULT '',
            notes          TEXT    DEFAULT '',
            created_at     TEXT    NOT NULL
        )
    """)
    print("\n  + table: custom_product")

    # ── 4. a3_waste table ──────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS a3_waste (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            stage_id      INTEGER NOT NULL REFERENCES lifecycle_stage(id) ON DELETE CASCADE,
            waste_name    TEXT    NOT NULL,
            waste_type    TEXT    DEFAULT 'non_hazardous',
            mass_kg       REAL    DEFAULT 0,
            destination   TEXT    DEFAULT 'landfill',
            -- destination: landfill / incineration / recycling / hazardous_disposal
            -- For recycling: credit goes to module D
            recycling_pct REAL    DEFAULT 0,
            notes         TEXT    DEFAULT '',
            created_at    TEXT    NOT NULL
        )
    """)
    print("  + table: a3_waste")

    conn.commit()

    # ── Print final state ──────────────────────────────────────────
    print("\nAll tables in lca.db:")
    for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall():
        count = conn.execute(f"SELECT COUNT(*) FROM [{r[0]}]").fetchone()[0]
        print(f"  {r[0]:<40} {count:>8} rows")

    # ── Print transport emission factors for reference ─────────────
    print("""
Transport Emission Factors (built-in, EN 15804 defaults):
  truck_20t    →  0.062  kg CO₂/tonne·km   (20t truck, European avg)
  small_truck  →  0.197  kg CO₂/tonne·km   (<3.5t van)
  rail         →  0.028  kg CO₂/tonne·km   (European rail mix)
  ship         →  0.010  kg CO₂/tonne·km   (ocean freight)
  inland_water →  0.033  kg CO₂/tonne·km   (inland waterway)

Waste Destination Factors (built-in):
  landfill     →  0.021  kg CO₂/kg waste
  incineration →  0.085  kg CO₂/kg waste   (non-hazardous)
  hazardous    →  0.143  kg CO₂/kg waste   (hazardous disposal)
  recycling    →   0.0   kg CO₂/kg waste   (credit in module D)
""")

    print("Migration 3 complete!")
    conn.close()

if __name__ == "__main__":
    run()
