"""
normalize.py  —  Fix normalization_profile for OEKOBAUDAT lca.db
================================================================
Run AFTER ingest.py:
    python normalize.py
    python normalize.py --db path/to/lca.db

Strategy (in order of priority):
  1. Use mass from material_content (Total Weight, non-packaging)
  2. Estimate mass from declared_unit string  e.g. "1 kg" → 1.0
  3. Parse declared_unit for common patterns  e.g. "1 piece / 0.35 kg"
  4. Skip if no mass can be determined
"""

import sqlite3
import re
import os
import argparse

# ── Unit patterns to extract kg from declared_unit string ────────────────────
KG_PATTERNS = [
    r"(\d+[\.,]?\d*)\s*kg",           # "1 kg", "0.35 kg", "1,5 kg"
    r"(\d+[\.,]?\d*)\s*g\b",          # "350 g"  → divide by 1000
    r"(\d+[\.,]?\d*)\s*t\b",          # "1 t"    → multiply by 1000
]

def extract_mass_from_unit(declared_unit: str) -> float | None:
    if not declared_unit:
        return None
    text = declared_unit.lower()

    # Direct kg
    m = re.search(r"(\d+[\.,]?\d*)\s*kg", text)
    if m:
        return float(m.group(1).replace(",", "."))

    # Grams
    m = re.search(r"(\d+[\.,]?\d*)\s*g\b", text)
    if m:
        return float(m.group(1).replace(",", ".")) / 1000.0

    # Tonnes
    m = re.search(r"(\d+[\.,]?\d*)\s*t\b", text)
    if m:
        return float(m.group(1).replace(",", ".")) * 1000.0

    return None


def build_normalization(db_path: str):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    # Clear existing
    conn.execute("DELETE FROM normalization_profile")
    conn.commit()

    products = conn.execute("SELECT uuid, declared_unit FROM process").fetchall()
    total = len(products)
    normed = 0
    skipped = 0

    for prod in products:
        uuid = prod["uuid"]
        declared_unit = prod["declared_unit"] or ""

        # Strategy 1: material_content total weight (non-packaging)
        mass_kg = None
        mat_row = conn.execute("""
            SELECT mass_kg FROM material_content
            WHERE process_uuid = ?
              AND is_packaging = 0
              AND LOWER(material_name) LIKE '%total%'
              AND mass_kg > 0
            ORDER BY mass_kg DESC
            LIMIT 1
        """, (uuid,)).fetchone()
        if mat_row:
            mass_kg = mat_row["mass_kg"]

        # Strategy 2: parse declared_unit string
        if not mass_kg:
            mass_kg = extract_mass_from_unit(declared_unit)

        # Strategy 3: if declared unit IS "1 kg" → mass = 1.0
        if not mass_kg:
            if re.fullmatch(r"\s*1\s*kg\s*", declared_unit, re.IGNORECASE):
                mass_kg = 1.0

        if not mass_kg or mass_kg <= 0:
            skipped += 1
            continue

        # Fetch all LCIA impacts for this product
        impacts = conn.execute("""
            SELECT indicator_code, module, value
            FROM impact
            WHERE process_uuid = ? AND data_type = 'LCIA'
        """, (uuid,)).fetchall()

        rows = []
        for imp in impacts:
            if imp["value"] is not None:
                rows.append((
                    uuid,
                    imp["indicator_code"],
                    imp["module"],
                    imp["value"],
                    imp["value"] / mass_kg,
                    mass_kg,
                ))

        if rows:
            conn.executemany("""
                INSERT INTO normalization_profile
                    (process_uuid, indicator_code, module, value_raw, value_per_kg, declared_mass_kg)
                VALUES (?,?,?,?,?,?)
            """, rows)
            normed += 1

    conn.commit()

    # Summary
    total_norm_rows = conn.execute("SELECT COUNT(*) FROM normalization_profile").fetchone()[0]
    print(f"\nNormalization complete:")
    print(f"  Products normalized : {normed}/{total}")
    print(f"  Products skipped    : {skipped} (no mass data)")
    print(f"  Total rows created  : {total_norm_rows:,}")
    pct = round(normed / total * 100) if total else 0
    print(f"  Coverage            : {pct}%")
    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="lca.db")
    args = parser.parse_args()
    if not os.path.exists(args.db):
        print(f"ERROR: Database not found: {args.db}")
    else:
        build_normalization(args.db)
