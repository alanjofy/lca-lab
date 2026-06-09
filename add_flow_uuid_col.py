import sqlite3
DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"
conn = sqlite3.connect(DB_PATH)
cols = {r[1] for r in conn.execute("PRAGMA table_info(process)").fetchall()}
if 'flow_uuid' not in cols:
    conn.execute("ALTER TABLE process ADD COLUMN flow_uuid TEXT DEFAULT ''")
    conn.commit()
    print("Added flow_uuid column to process table")
else:
    print("flow_uuid column already exists")
conn.close()
