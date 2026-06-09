"""
Fix Flow Table + Re-link Mass Data
====================================
The existing `flow` table was created by the original ingestor
with a different schema (missing mass_per_unit, density etc).

This script:
1. Drops and recreates the flow table with the correct schema
2. Re-imports all flow XMLs from your ILCD folder
3. Links mass_per_unit + density to the process table

Run: python fix_flow_table.py "C:/Users/ajofy/Desktop/LCA/python_basics/new dbbbbb/ILCD"
"""

import sqlite3
import sys
import os
from datetime import datetime

DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"

# ── Import the parsers from import_epd ───────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_epd import parse_flow, collect_xml_files, get_root_tag, NS

def main():
    ilcd_path = sys.argv[1] if len(sys.argv) > 1 else None
    if not ilcd_path or not os.path.exists(ilcd_path):
        print("Usage: python fix_flow_table.py \"C:\\path\\to\\ILCD\"")
        sys.exit(1)

    print(f"\nConnecting to: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")

    # ── Step 1: Rebuild flow table ────────────────────────────────
    print("\nStep 1: Rebuilding flow table with correct schema...")
    conn.execute("DROP TABLE IF EXISTS flow")
    conn.execute("""
        CREATE TABLE flow (
            uuid             TEXT PRIMARY KEY,
            name_en          TEXT,
            name_de          TEXT,
            category_l0      TEXT,
            category_l1      TEXT,
            category_l2      TEXT,
            flow_type        TEXT,
            cas_number       TEXT,
            mass_per_unit    REAL DEFAULT 0,
            density          REAL DEFAULT 0,
            unit             TEXT,
            unit_group_uuid  TEXT,
            timestamp        TEXT,
            version          TEXT,
            created_at       TEXT DEFAULT (datetime('now'))
        )
    """)
    conn.commit()
    print("  ✓ flow table recreated")

    # ── Step 2: Find and import all flow XMLs ─────────────────────
    flows_dir = os.path.join(ilcd_path, 'flows')
    if not os.path.exists(flows_dir):
        # Try scanning whole ILCD folder
        flows_dir = ilcd_path

    print(f"\nStep 2: Importing flows from: {flows_dir}")
    xml_files = collect_xml_files(flows_dir)

    inserted = updated = errors = 0
    for path in xml_files:
        try:
            root_tag = get_root_tag(path)
            tag_local = root_tag.split('}')[-1] if root_tag and '}' in root_tag else root_tag
            if tag_local != 'flowDataSet':
                continue
            data = parse_flow(path)
            if not data or not data.get('uuid'):
                continue
            existing = conn.execute(
                "SELECT uuid FROM flow WHERE uuid=?", (data['uuid'],)
            ).fetchone()
            cols = list(data.keys())
            vals = list(data.values())
            if existing:
                sets = ', '.join(f"{c}=?" for c in cols if c != 'uuid')
                upd_vals = [data[c] for c in cols if c != 'uuid'] + [data['uuid']]
                conn.execute(f"UPDATE flow SET {sets} WHERE uuid=?", upd_vals)
                updated += 1
            else:
                phs = ', '.join('?' for _ in cols)
                conn.execute(
                    f"INSERT INTO flow ({', '.join(cols)}) VALUES ({phs})", vals
                )
                inserted += 1
        except Exception as e:
            errors += 1

    conn.commit()
    total_flows = conn.execute("SELECT COUNT(*) FROM flow").fetchone()[0]
    print(f"  ✓ Flows: {inserted:,} inserted, {updated:,} updated, {errors} errors")
    print(f"  ✓ Total flows in DB: {total_flows:,}")

    # ── Step 3: Link mass_per_unit to processes ───────────────────
    print("\nStep 3: Linking flow mass data to processes...")

    # Check columns exist on process
    proc_cols = {r[1] for r in conn.execute("PRAGMA table_info(process)").fetchall()}
    if 'mass_per_unit' not in proc_cols:
        conn.execute("ALTER TABLE process ADD COLUMN mass_per_unit REAL DEFAULT 0")
    if 'density' not in proc_cols:
        conn.execute("ALTER TABLE process ADD COLUMN density REAL DEFAULT 0")

    # Link by UUID match
    conn.execute("""
        UPDATE process
        SET mass_per_unit = (
            SELECT f.mass_per_unit FROM flow f
            WHERE f.uuid = process.uuid AND f.mass_per_unit > 0
            LIMIT 1
        )
        WHERE EXISTS (
            SELECT 1 FROM flow f
            WHERE f.uuid = process.uuid AND f.mass_per_unit > 0
        )
    """)
    conn.execute("""
        UPDATE process
        SET density = (
            SELECT f.density FROM flow f
            WHERE f.uuid = process.uuid AND f.density > 0
            LIMIT 1
        )
        WHERE EXISTS (
            SELECT 1 FROM flow f
            WHERE f.uuid = process.uuid AND f.density > 0
        )
    """)
    conn.commit()

    linked_mass = conn.execute(
        "SELECT COUNT(*) FROM process WHERE mass_per_unit > 0"
    ).fetchone()[0]
    print(f"  ✓ {linked_mass:,} processes now have mass_per_unit auto-filled")

    # ── Step 4: Link PDF uri from epd_source to process ──────────
    print("\nStep 4: Linking PDF URIs from sources to processes...")
    conn.execute("""
        UPDATE process
        SET pdf_uri = (
            SELECT s.pdf_uri FROM epd_source s
            WHERE s.uuid = process.source_uuid AND s.pdf_uri != ''
            LIMIT 1
        )
        WHERE source_uuid != '' AND EXISTS (
            SELECT 1 FROM epd_source s
            WHERE s.uuid = process.source_uuid AND s.pdf_uri != ''
        )
    """)
    conn.commit()
    linked_pdf = conn.execute(
        "SELECT COUNT(*) FROM process WHERE pdf_uri != '' AND pdf_uri IS NOT NULL"
    ).fetchone()[0]
    print(f"  ✓ {linked_pdf:,} processes now have PDF URI linked")

    # ── Step 5: Link manufacturer name from contact ───────────────
    print("\nStep 5: Linking manufacturer names from contacts...")
    conn.execute("""
        UPDATE process
        SET manufacturer = (
            SELECT COALESCE(c.short_name, c.full_name) FROM contact c
            WHERE c.uuid = process.contact_uuid AND c.short_name != ''
            LIMIT 1
        )
        WHERE contact_uuid != '' AND (manufacturer IS NULL OR manufacturer = '')
        AND EXISTS (
            SELECT 1 FROM contact c WHERE c.uuid = process.contact_uuid
        )
    """)
    conn.commit()
    linked_mfr = conn.execute(
        "SELECT COUNT(*) FROM process WHERE manufacturer != '' AND manufacturer IS NOT NULL"
    ).fetchone()[0]
    print(f"  ✓ {linked_mfr:,} processes now have manufacturer name")

    # ── Final summary ─────────────────────────────────────────────
    print(f"\n{'='*50}")
    print("  Final DB counts:")
    for table in ['process','flow','contact','epd_source',
                  'flow_property','unit_group','lcia_method','impact']:
        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"    {table:<25} {count:>10,} rows")

    # Sample: processes with mass data
    sample = conn.execute("""
        SELECT name_en, declared_unit, mass_per_unit, manufacturer
        FROM process WHERE mass_per_unit > 0 LIMIT 5
    """).fetchall()
    if sample:
        print(f"\n  Sample processes with auto-filled mass:")
        for r in sample:
            print(f"    {r[0][:40]:<40} | {r[1]:<8} | {r[2]} kg | {r[3] or ''}")

    print(f"\n  Done! Restart backend to use updated data.")
    print(f"{'='*50}\n")
    conn.close()

if __name__ == '__main__':
    main()
