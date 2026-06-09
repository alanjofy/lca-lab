"""
Migrate lca.db → Supabase
==========================
Reads all data from local SQLite and pushes to Supabase PostgreSQL.

Install deps first:
    pip install supabase

Run:
    python migrate_to_supabase.py
"""

import sqlite3
import json
from datetime import datetime

# pip install supabase
from supabase import create_client

# ── Config ────────────────────────────────────────────────────────
SQLITE_PATH  = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"
SUPABASE_URL = "https://asyksyuayiybxjqdplpo.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFzeWtzeXVheWl5YnhqcWRwbHBvIiwicm9sZSI6ImFub24iLCJpYXQiOjE3ODEwMDg0MTMsImV4cCI6MjA5NjU4NDQxM30.IX-4SK_Ez4sx7DuIpz230aPFoJYahybGuhtOf_xR0dI"

BATCH = 500  # rows per insert

def now(): return datetime.now().strftime("%H:%M:%S")

def chunks(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i:i+n]

def migrate():
    print(f"\n{'='*60}")
    print(f"  LCA Lab — SQLite → Supabase Migration")
    print(f"{'='*60}\n")

    # Connect
    sqlite = sqlite3.connect(SQLITE_PATH)
    sqlite.row_factory = sqlite3.Row
    sb = create_client(SUPABASE_URL, SUPABASE_KEY)
    print(f"[{now()}] Connected to both databases\n")

    # ── Helper ────────────────────────────────────────────────────
    def push(table, rows, pk='uuid'):
        if not rows: return 0
        total = 0
        for batch in chunks(rows, BATCH):
            sb.table(table).upsert(batch, on_conflict=pk).execute()
            total += len(batch)
        return total

    def push_serial(table, rows):
        """For tables with BIGSERIAL pk — use insert, not upsert by uuid"""
        if not rows: return 0
        total = 0
        # Clear existing first
        sb.table(table).delete().neq('id', 0).execute()
        for batch in chunks(rows, BATCH):
            sb.table(table).insert(batch).execute()
            total += len(batch)
        return total

    # ── 1. contacts ───────────────────────────────────────────────
    print(f"[{now()}] Migrating contacts...")
    data = [dict(r) for r in sqlite.execute("SELECT uuid,short_name,full_name,address,telephone,telefax,email,website,version FROM contact").fetchall()]
    n = push('contact', data)
    print(f"  ✓ {n:,} contacts")

    # ── 2. epd_source ─────────────────────────────────────────────
    print(f"[{now()}] Migrating EPD sources...")
    data = [dict(r) for r in sqlite.execute("SELECT uuid,short_name,pdf_uri,description,version FROM epd_source").fetchall()]
    n = push('epd_source', data)
    print(f"  ✓ {n:,} EPD sources")

    # ── 3. flow ───────────────────────────────────────────────────
    print(f"[{now()}] Migrating flows...")
    data = [dict(r) for r in sqlite.execute("""
        SELECT uuid,name_en,name_de,category_l0,category_l1,category_l2,
               flow_type,cas_number,mass_per_unit,density,unit,unit_group_uuid,version
        FROM flow
    """).fetchall()]
    n = push('flow', data)
    print(f"  ✓ {n:,} flows")

    # ── 4. flow_property ──────────────────────────────────────────
    print(f"[{now()}] Migrating flow properties...")
    data = [dict(r) for r in sqlite.execute("SELECT uuid,name_en,name_de,category,unit_group_uuid,version FROM flow_property").fetchall()]
    n = push('flow_property', data)
    print(f"  ✓ {n:,} flow properties")

    # ── 5. unit_group ─────────────────────────────────────────────
    print(f"[{now()}] Migrating unit groups...")
    rows = sqlite.execute("SELECT uuid,name_en,name_de,category,reference_unit,units_json,version FROM unit_group").fetchall()
    data = []
    for r in rows:
        d = dict(r)
        # Parse units_json string → actual JSON for Supabase JSONB
        try:
            d['units_json'] = json.loads(d['units_json']) if d['units_json'] else []
        except:
            d['units_json'] = []
        data.append(d)
    n = push('unit_group', data)
    print(f"  ✓ {n:,} unit groups")

    # ── 6. lcia_method ────────────────────────────────────────────
    print(f"[{now()}] Migrating LCIA methods...")
    data = [dict(r) for r in sqlite.execute("SELECT uuid,name_en,name_de,indicator_code,unit,category,methodology,version FROM lcia_method").fetchall()]
    n = push('lcia_method', data)
    print(f"  ✓ {n:,} LCIA methods")

    # ── 7. process (core EPD table) ───────────────────────────────
    print(f"[{now()}] Migrating processes (EPD products)...")
    print(f"  This is the largest table — may take a few minutes...")
    data = [dict(r) for r in sqlite.execute("""
        SELECT uuid,name_en,name_de,category_l0,category_l1,category_l2,
               declared_unit,ref_flow_qty,location,manufacturer,standard,
               reference_year,valid_from,valid_until,
               contact_uuid,source_uuid,flow_uuid,pdf_uri,
               mass_per_unit,density,version,description
        FROM process
    """).fetchall()]
    # Clean nulls for FK columns
    for d in data:
        if not d.get('contact_uuid'): d['contact_uuid'] = None
        if not d.get('source_uuid'):  d['source_uuid']  = None
        if not d.get('flow_uuid'):    d['flow_uuid']    = None
        if not d.get('description'):  d['description']  = ''
        if not d.get('pdf_uri'):      d['pdf_uri']      = ''
    n = push('process', data)
    print(f"  ✓ {n:,} processes")

    # ── 8. impact ─────────────────────────────────────────────────
    print(f"[{now()}] Migrating impacts (largest table ~257k rows)...")
    print(f"  Fetching from SQLite...")
    data = [dict(r) for r in sqlite.execute("""
        SELECT process_uuid,indicator_code,indicator_name,unit,module,value,data_type
        FROM impact
    """).fetchall()]
    print(f"  Pushing {len(data):,} rows to Supabase in batches of {BATCH}...")
    # Delete existing first
    sb.table('impact').delete().neq('id', 0).execute()
    total = 0
    for i, batch in enumerate(chunks(data, BATCH)):
        sb.table('impact').insert(batch).execute()
        total += len(batch)
        if (i+1) % 10 == 0:
            pct = total/len(data)*100
            print(f"  [{pct:5.1f}%] {total:,}/{len(data):,} rows")
    print(f"  ✓ {total:,} impact rows")

    # ── 9. material_content ───────────────────────────────────────
    print(f"[{now()}] Migrating material content...")
    data = [dict(r) for r in sqlite.execute("""
        SELECT process_uuid,material_name,weight_perc,is_recycled,cas_number,notes
        FROM material_content
    """).fetchall()]
    sb.table('material_content').delete().neq('id', 0).execute()
    total = 0
    for batch in chunks(data, BATCH):
        sb.table('material_content').insert(batch).execute()
        total += len(batch)
    print(f"  ✓ {total:,} material rows")

    # ── 10. circularity_signals ───────────────────────────────────
    print(f"[{now()}] Migrating circularity signals...")
    data = [dict(r) for r in sqlite.execute("""
        SELECT process_uuid,signal_type,module,value,unit
        FROM circularity_signals
    """).fetchall()]
    sb.table('circularity_signals').delete().neq('id', 0).execute()
    total = 0
    for batch in chunks(data, BATCH):
        sb.table('circularity_signals').insert(batch).execute()
        total += len(batch)
    print(f"  ✓ {total:,} circularity rows")

    # ── 11. custom_product ────────────────────────────────────────
    print(f"[{now()}] Migrating custom products...")
    data = [dict(r) for r in sqlite.execute("SELECT * FROM custom_product").fetchall()]
    if data:
        # Remove SQLite id — Supabase uses BIGSERIAL
        for d in data: d.pop('id', None)
        sb.table('custom_product').delete().neq('id', 0).execute()
        sb.table('custom_product').insert(data).execute()
    print(f"  ✓ {len(data)} custom products")

    # ── 12. projects ──────────────────────────────────────────────
    print(f"[{now()}] Migrating projects...")
    projects = [dict(r) for r in sqlite.execute("SELECT * FROM project").fetchall()]
    assemblies = [dict(r) for r in sqlite.execute("SELECT * FROM project_assembly").fetchall()]
    asm_items  = [dict(r) for r in sqlite.execute("SELECT * FROM assembly_item").fetchall()]
    stages     = [dict(r) for r in sqlite.execute("SELECT * FROM lifecycle_stage").fetchall()]
    stage_items= [dict(r) for r in sqlite.execute("SELECT * FROM stage_item").fetchall()]
    a3_wastes  = [dict(r) for r in sqlite.execute("SELECT * FROM a3_waste").fetchall()]

    if projects:
        # Remove ids — Supabase auto-generates
        for d in projects:    d.pop('id', None)
        for d in assemblies:  d.pop('id', None)
        for d in asm_items:   d.pop('id', None)
        for d in stages:      d.pop('id', None)
        for d in stage_items: d.pop('id', None)
        for d in a3_wastes:   d.pop('id', None)

        # Note: project foreign keys (project_id etc) won't match after
        # re-insertion — only migrate if you have projects worth keeping
        print(f"  Note: {len(projects)} projects found.")
        print(f"  Skipping project migration to avoid FK mismatch.")
        print(f"  You can recreate projects fresh in the new app.")

    # ── Final summary ─────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"  Migration Complete!")
    print(f"{'='*60}")

    # Verify counts in Supabase
    tables = ['contact','epd_source','flow','flow_property',
              'unit_group','lcia_method','process','impact',
              'material_content','circularity_signals']
    print(f"\n  Supabase table counts:")
    for t in tables:
        try:
            res = sb.table(t).select('*', count='exact').limit(1).execute()
            print(f"    {t:<30} {res.count:>10,} rows")
        except Exception as e:
            print(f"    {t:<30} error: {e}")

    print(f"\n  Done! Your data is now in Supabase.")
    print(f"  Next step: build the new frontend.\n")

    sqlite.close()

if __name__ == '__main__':
    migrate()
