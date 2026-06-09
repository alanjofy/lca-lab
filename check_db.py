"""
DB Check — Energy & Transport EPDs
====================================
Run: python check_db.py
This will tell us what energy carriers and transport EPDs exist in OEKOBAUDAT.
"""
import sqlite3

DB = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row

def section(title):
    print(f"\n{'='*65}")
    print(f"  {title}")
    print('='*65)

# ── 1. All categories overview ─────────────────────────────────────
section("ALL CATEGORIES (top level)")
for r in c.execute("""
    SELECT category_l0, COUNT(*) n FROM process
    GROUP BY category_l0 ORDER BY n DESC
""").fetchall():
    print(f"  {r['category_l0']:<50} {r['n']:>5} products")

# ── 2. Energy-related categories ──────────────────────────────────
section("ENERGY-RELATED CATEGORIES")
for r in c.execute("""
    SELECT category_l0, category_l1, category_l2, COUNT(*) n
    FROM process
    WHERE lower(category_l0) LIKE '%energie%'
       OR lower(category_l0) LIKE '%energy%'
       OR lower(category_l1) LIKE '%energie%'
       OR lower(category_l1) LIKE '%energy%'
       OR lower(category_l2) LIKE '%energie%'
       OR lower(category_l2) LIKE '%energy%'
       OR lower(category_l2) LIKE '%strom%'
    GROUP BY category_l0, category_l1, category_l2
    ORDER BY n DESC
""").fetchall():
    print(f"  [{r['category_l0']}] {r['category_l1']} / {r['category_l2']}  →  {r['n']}")

# ── 3. Energy product names ────────────────────────────────────────
section("ENERGY PRODUCTS (by name)")
for r in c.execute("""
    SELECT name_en, name_de, declared_unit, category_l2, manufacturer
    FROM process
    WHERE lower(name_en) LIKE '%electr%'
       OR lower(name_en) LIKE '%strom%'
       OR lower(name_en) LIKE '%kwh%'
       OR lower(name_en) LIKE '%natural gas%'
       OR lower(name_en) LIKE '%erdgas%'
       OR lower(name_en) LIKE '%heat%'
       OR lower(name_en) LIKE '%fernwärme%'
       OR lower(name_en) LIKE '%diesel%'
       OR lower(name_en) LIKE '%fuel oil%'
    LIMIT 30
""").fetchall():
    name = r['name_en'] or r['name_de'] or '—'
    print(f"  {name[:50]:<50} | {r['declared_unit']:<10} | {r['category_l2']}")

# ── 4. Transport EPDs ──────────────────────────────────────────────
section("TRANSPORT EPDs (by name)")
for r in c.execute("""
    SELECT name_en, name_de, declared_unit, category_l2, uuid
    FROM process
    WHERE lower(name_en) LIKE '%transport%'
       OR lower(name_en) LIKE '%truck%'
       OR lower(name_en) LIKE '%lorry%'
       OR lower(name_en) LIKE '%freight%'
       OR lower(name_en) LIKE '%lkw%'
       OR lower(category_l2) LIKE '%transport%'
    LIMIT 20
""").fetchall():
    name = r['name_en'] or r['name_de'] or '—'
    print(f"  {name[:55]:<55} | {r['declared_unit']:<15} | {r['category_l2']}")

# ── 5. Check declared units for energy products ────────────────────
section("DECLARED UNITS — what units do energy EPDs use?")
for r in c.execute("""
    SELECT declared_unit, COUNT(*) n FROM process
    WHERE lower(name_en) LIKE '%electr%'
       OR lower(name_en) LIKE '%kwh%'
       OR lower(name_en) LIKE '%heat%'
       OR lower(name_en) LIKE '%gas%'
    GROUP BY declared_unit ORDER BY n DESC
""").fetchall():
    print(f"  {r['declared_unit']:<20} {r['n']} products")

# ── 6. Summary ────────────────────────────────────────────────────
section("SUMMARY")
total = c.execute("SELECT COUNT(*) FROM process").fetchone()[0]
energy = c.execute("""
    SELECT COUNT(*) FROM process
    WHERE lower(name_en) LIKE '%electr%' OR lower(name_en) LIKE '%kwh%'
       OR lower(name_en) LIKE '%heat%' OR lower(name_en) LIKE '%gas%'
       OR lower(category_l2) LIKE '%energie%'
""").fetchone()[0]
transport = c.execute("""
    SELECT COUNT(*) FROM process
    WHERE lower(name_en) LIKE '%transport%' OR lower(name_en) LIKE '%truck%'
       OR lower(category_l2) LIKE '%transport%'
""").fetchone()[0]
print(f"  Total products:     {total}")
print(f"  Energy-related:     {energy}")
print(f"  Transport-related:  {transport}")
print()
