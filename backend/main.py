"""
LCA Tool - FastAPI Backend v3.4
================================
Run: python -m uvicorn main:app --reload --port 5501

New in v3.4:
  - /api/products returns mass_per_unit, pdf_uri, contact info
  - /api/products/{uuid} returns full contact card + PDF link
  - /api/contacts and /api/contacts/{uuid} endpoints
  - /api/sources/{uuid} endpoint
  - /api/stats updated with new table counts
  - Stage items auto-populate mass_kg from flow data when added
"""

from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
import sqlite3
from datetime import datetime

DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"

app = FastAPI(title="LCA Tool API", version="3.4.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def rows(rs): return [dict(r) for r in rs]
def now():    return datetime.now().isoformat()

FUEL_EF = {
    "truck_20t":   {"diesel":0.062,"biodiesel":0.021,"cng":0.055,"electric":0.011},
    "small_truck": {"diesel":0.197,"biodiesel":0.068,"cng":0.175,"electric":0.035},
    "rail":        {"diesel":0.028,"biodiesel":0.028,"cng":0.028,"electric":0.006},
    "ship":        {"diesel":0.010,"biodiesel":0.004,"cng":0.010,"electric":0.010},
    "inland_water":{"diesel":0.033,"biodiesel":0.012,"cng":0.033,"electric":0.033},
}

def _get_ef(mode, fuel, custom_ef=0.0):
    if fuel == "custom": return float(custom_ef or 0)
    return FUEL_EF.get(mode, FUEL_EF["truck_20t"]).get(fuel, 0.062)

WASTE_EF = {"landfill":0.021,"incineration":0.085,"hazardous":0.143,"recycling":0.0}

STAGE_DEFINITIONS = [
    ("A1","Raw Material Extraction"),("A2","Transport to Manufacturer"),
    ("A3","Manufacturing"),("A4","Transport to Site"),("A5","Installation"),
    ("B1","Use"),("B2","Maintenance"),("B3","Repair"),("B4","Replacement"),
    ("B5","Refurbishment"),("B6","Operational Energy Use"),("B7","Operational Water Use"),
    ("C1","Deconstruction"),("C2","Transport to Waste Processing"),
    ("C3","Waste Processing"),("C4","Disposal"),
    ("D","Reuse / Recovery / Recycling Potential"),
]

def _add_to(totals, ind, mod, val):
    totals.setdefault(ind, {}).setdefault(mod, 0)
    totals[ind][mod] += val

# ── STATS ─────────────────────────────────────────────────────────
@app.get("/api/stats")
def stats():
    c = get_db()
    return {
        "products":          c.execute("SELECT COUNT(*) FROM process").fetchone()[0],
        "custom_products":   c.execute("SELECT COUNT(*) FROM custom_product").fetchone()[0],
        "impacts":           c.execute("SELECT COUNT(*) FROM impact").fetchone()[0],
        "contacts":          c.execute("SELECT COUNT(*) FROM contact").fetchone()[0],
        "sources":           c.execute("SELECT COUNT(*) FROM epd_source").fetchone()[0],
        "flows":             c.execute("SELECT COUNT(*) FROM flow").fetchone()[0],
        "projects":          c.execute("SELECT COUNT(*) FROM project").fetchone()[0],
        "building_projects": c.execute("SELECT COUNT(*) FROM project WHERE project_type='building'").fetchone()[0],
        "product_projects":  c.execute("SELECT COUNT(*) FROM project WHERE project_type='product'").fetchone()[0],
    }

@app.get("/api/categories")
def categories():
    c = get_db()
    rs = c.execute("""
        SELECT category_l0,category_l1,category_l2,COUNT(*) as count
        FROM process WHERE category_l2!=''
        GROUP BY category_l0,category_l1,category_l2
        ORDER BY category_l0,category_l1,category_l2
    """).fetchall()
    tree = {}
    for r in rs:
        tree.setdefault(r["category_l0"],{}).setdefault(r["category_l1"],{})[r["category_l2"]] = r["count"]
    return tree

@app.get("/api/indicators")
def indicators():
    return rows(get_db().execute("""
        SELECT DISTINCT indicator_code,indicator_name,unit,data_type
        FROM impact ORDER BY data_type,indicator_code
    """).fetchall())

# ── PRODUCTS ──────────────────────────────────────────────────────
@app.get("/api/products")
def search_products(
    q: Optional[str]=None, category: Optional[str]=None,
    standard: Optional[str]=None, energy_only: bool=False,
    include_custom: bool=True,
    limit: int=Query(50,le=200), offset: int=0,
):
    c = get_db()
    where, params = ["1=1"], []
    if q:
        where.append("(p.name_en LIKE ? OR p.name_de LIKE ? OR p.manufacturer LIKE ?)")
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if category: where.append("p.category_l2=?"); params.append(category)
    if standard: where.append("p.standard LIKE ?"); params.append(f"%{standard}%")
    if energy_only:
        where.append("""(lower(p.category_l0) LIKE '%energie%'
            OR lower(p.category_l2) LIKE '%strom%' OR lower(p.category_l2) LIKE '%fernwärme%'
            OR lower(p.category_l2) LIKE '%heizöl%' OR lower(p.category_l2) LIKE '%erdgas%')""")
    w = " AND ".join(where)
    epd_items = rows(c.execute(f"""
        SELECT p.uuid, p.name_en, p.name_de, p.category_l0, p.category_l1, p.category_l2,
               p.location, p.reference_year, p.declared_unit, p.manufacturer, p.standard,
               p.mass_per_unit, p.pdf_uri, p.valid_from, p.valid_until,
               'epd' as source_type,
               COALESCE(ct.short_name, ct.full_name, '') as contact_name,
               COALESCE(ct.email,'') as contact_email,
               COALESCE(ct.website,'') as contact_website
        FROM process p
        LEFT JOIN contact ct ON ct.uuid = p.contact_uuid
        WHERE {w} ORDER BY p.name_en LIMIT ? OFFSET ?
    """, params+[limit,offset]).fetchall())
    total = c.execute(f"SELECT COUNT(*) FROM process p WHERE {w}", params).fetchone()[0]
    custom_items = []
    if include_custom and q and not energy_only:
        custom_items = rows(c.execute("""
            SELECT 'custom_'||id as uuid, name as name_en, name as name_de,
                   'Custom' as category_l0,'' as category_l1, category_l2,
                   '' as location,'' as reference_year, declared_unit,
                   manufacturer,'' as standard, 'custom' as source_type,
                   0 as mass_per_unit,'' as pdf_uri,'' as valid_from,'' as valid_until,
                   '' as contact_name,'' as contact_email,'' as contact_website
            FROM custom_product WHERE name LIKE ? OR manufacturer LIKE ? ORDER BY name LIMIT 10
        """, [f"%{q}%", f"%{q}%"]).fetchall())
    return {"total": total+len(custom_items), "items": custom_items+epd_items}

@app.get("/api/products/{uuid}")
def product_detail(uuid: str):
    c = get_db()
    proc = c.execute("""
        SELECT p.*,
               COALESCE(ct.short_name, ct.full_name,'') as contact_name,
               COALESCE(ct.full_name,'') as contact_full_name,
               COALESCE(ct.address,'') as contact_address,
               COALESCE(ct.telephone,'') as contact_telephone,
               COALESCE(ct.email,'') as contact_email,
               COALESCE(ct.website,'') as contact_website,
               COALESCE(s.short_name,'') as source_name,
               COALESCE(s.pdf_uri, p.pdf_uri,'') as source_pdf_uri
        FROM process p
        LEFT JOIN contact    ct ON ct.uuid = p.contact_uuid
        LEFT JOIN epd_source s  ON s.uuid  = p.source_uuid
        WHERE p.uuid=?
    """, (uuid,)).fetchone()
    if not proc: raise HTTPException(404)
    impacts   = c.execute("""
        SELECT indicator_code,indicator_name,unit,module,value,data_type
        FROM impact WHERE process_uuid=? ORDER BY data_type,indicator_code,module
    """, (uuid,)).fetchall()
    materials = c.execute("SELECT * FROM material_content WHERE process_uuid=? ORDER BY weight_perc DESC", (uuid,)).fetchall()
    circ      = c.execute("SELECT * FROM circularity_signals WHERE process_uuid=?", (uuid,)).fetchall()
    pivot, units = {}, {}
    for imp in impacts:
        pivot.setdefault(imp["indicator_code"],{})[imp["module"]] = imp["value"]
        units[imp["indicator_code"]] = {"unit":imp["unit"],"name":imp["indicator_name"],"data_type":imp["data_type"]}
    return {
        "process": dict(proc), "impact_pivot": pivot, "impact_units": units,
        "materials": rows(materials), "circularity": rows(circ),
        "total_recycled_pct": sum(m["weight_perc"] or 0 for m in materials if m["is_recycled"]),
    }

# ── CONTACTS ──────────────────────────────────────────────────────
@app.get("/api/contacts")
def list_contacts(q: Optional[str]=None, limit: int=50):
    c = get_db()
    if q:
        rs = c.execute("""
            SELECT ct.*, COUNT(p.uuid) as product_count
            FROM contact ct LEFT JOIN process p ON p.contact_uuid=ct.uuid
            WHERE ct.short_name LIKE ? OR ct.full_name LIKE ? OR ct.email LIKE ?
            GROUP BY ct.uuid ORDER BY ct.short_name LIMIT ?
        """, [f"%{q}%",f"%{q}%",f"%{q}%",limit]).fetchall()
    else:
        rs = c.execute("""
            SELECT ct.*, COUNT(p.uuid) as product_count
            FROM contact ct LEFT JOIN process p ON p.contact_uuid=ct.uuid
            GROUP BY ct.uuid ORDER BY product_count DESC LIMIT ?
        """, [limit]).fetchall()
    return rows(rs)

@app.get("/api/contacts/{uuid}")
def get_contact(uuid: str):
    c = get_db()
    row = c.execute("SELECT * FROM contact WHERE uuid=?", (uuid,)).fetchone()
    if not row: raise HTTPException(404)
    products = rows(c.execute("""
        SELECT uuid, name_en, declared_unit, category_l2
        FROM process WHERE contact_uuid=? ORDER BY name_en LIMIT 50
    """, (uuid,)).fetchall())
    return {"contact": dict(row), "products": products}

# ── SOURCES ───────────────────────────────────────────────────────
@app.get("/api/sources/{uuid}")
def get_source(uuid: str):
    c = get_db()
    row = c.execute("SELECT * FROM epd_source WHERE uuid=?", (uuid,)).fetchone()
    if not row: raise HTTPException(404)
    return dict(row)

# ── COMPARE ───────────────────────────────────────────────────────
@app.get("/api/compare")
def compare(uuids: str=Query(...)):
    uuid_list = [u.strip() for u in uuids.split(",") if u.strip()]
    if len(uuid_list) < 2: raise HTTPException(400, "Need at least 2")
    c = get_db(); result = []
    for uuid in uuid_list:
        row = c.execute("""
            SELECT p.uuid, p.name_en, p.declared_unit, p.manufacturer,
                   p.mass_per_unit, p.pdf_uri,
                   COALESCE(ct.short_name,'') as contact_name,
                   COALESCE(ct.website,'') as contact_website
            FROM process p LEFT JOIN contact ct ON ct.uuid=p.contact_uuid
            WHERE p.uuid=?
        """, (uuid,)).fetchone()
        if not row: continue
        gwp   = c.execute("SELECT module,value FROM impact WHERE process_uuid=? AND indicator_code='GWP-total'", (uuid,)).fetchall()
        all_i = c.execute("SELECT indicator_code,module,value FROM impact WHERE process_uuid=? AND data_type='LCIA'", (uuid,)).fetchall()
        pivot = {}
        for imp in all_i: pivot.setdefault(imp["indicator_code"],{})[imp["module"]] = imp["value"]
        result.append({"product":dict(row),"gwp":{r["module"]:r["value"] for r in gwp},"impacts":pivot})
    return result

# ── CUSTOM PRODUCTS ───────────────────────────────────────────────
class CustomProductCreate(BaseModel):
    name:str; description:Optional[str]=""; manufacturer:Optional[str]=""
    category_l2:Optional[str]=""; declared_unit:str="kg"; mass_per_unit:float=1.0
    gwp_total:float=0; gwp_fossil:float=0; gwp_biogenic:float=0
    odp:float=0; ap:float=0; ep_freshwater:float=0; ep_marine:float=0
    ep_terrestrial:float=0; pocp:float=0; adpe:float=0; adpf:float=0
    penrt:float=0; pert:float=0; hwnd:float=0; nhwd:float=0
    recycled_pct:float=0; source:Optional[str]=""; notes:Optional[str]=""

@app.get("/api/custom-products")
def list_custom_products():
    return rows(get_db().execute("SELECT * FROM custom_product ORDER BY name").fetchall())

@app.post("/api/custom-products", status_code=201)
def create_custom_product(data: CustomProductCreate):
    c = get_db(); f = data.model_dump(); f["created_at"] = now()
    cur = c.execute(f"INSERT INTO custom_product ({','.join(f)}) VALUES ({','.join('?'*len(f))})", list(f.values()))
    c.commit()
    return dict(c.execute("SELECT * FROM custom_product WHERE id=?", (cur.lastrowid,)).fetchone())

@app.put("/api/custom-products/{cid}")
def update_custom_product(cid:int, data:CustomProductCreate):
    c = get_db(); f = data.model_dump()
    c.execute(f"UPDATE custom_product SET {','.join(f'{k}=?' for k in f)} WHERE id=?", list(f.values())+[cid])
    c.commit()
    return dict(c.execute("SELECT * FROM custom_product WHERE id=?", (cid,)).fetchone())

@app.delete("/api/custom-products/{cid}")
def delete_custom_product(cid:int):
    c = get_db(); c.execute("DELETE FROM custom_product WHERE id=?", (cid,)); c.commit(); return {"deleted":cid}

# ── PROJECTS ──────────────────────────────────────────────────────
class ProjectCreate(BaseModel):
    name:str; project_type:str="building"; description:Optional[str]=""
    location:Optional[str]=""; building_type:Optional[str]=""
    floor_area:Optional[float]=None; ref_flow_unit:Optional[str]="piece"
    ref_flow_qty:Optional[float]=1.0; declared_unit:Optional[str]=""

class ProjectUpdate(BaseModel):
    name:Optional[str]=None; description:Optional[str]=None; location:Optional[str]=None
    building_type:Optional[str]=None; floor_area:Optional[float]=None
    ref_flow_unit:Optional[str]=None; ref_flow_qty:Optional[float]=None
    declared_unit:Optional[str]=None

@app.get("/api/projects")
def list_projects(project_type:Optional[str]=None):
    c = get_db()
    where  = "WHERE p.project_type=?" if project_type else ""
    params = [project_type] if project_type else []
    return rows(c.execute(f"""
        SELECT p.*,
            COUNT(DISTINCT pa.id) as assembly_count, COUNT(DISTINCT ai.id) as item_count,
            COUNT(DISTINCT ls.id) as stage_count,    COUNT(DISTINCT si.id) as stage_item_count
        FROM project p
        LEFT JOIN project_assembly pa ON pa.project_id=p.id
        LEFT JOIN assembly_item    ai ON ai.assembly_id=pa.id
        LEFT JOIN lifecycle_stage  ls ON ls.project_id=p.id
        LEFT JOIN stage_item       si ON si.stage_id=ls.id
        {where} GROUP BY p.id ORDER BY p.updated_at DESC
    """, params).fetchall())

@app.post("/api/projects", status_code=201)
def create_project(data:ProjectCreate):
    if data.project_type not in ("building","product"): raise HTTPException(400)
    c = get_db()
    cur = c.execute("""
        INSERT INTO project
            (name,project_type,description,location,building_type,
             floor_area,ref_flow_unit,ref_flow_qty,declared_unit,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (data.name,data.project_type,data.description,data.location,data.building_type,
          data.floor_area,data.ref_flow_unit,data.ref_flow_qty,data.declared_unit,now(),now()))
    c.commit()
    return dict(c.execute("SELECT * FROM project WHERE id=?", (cur.lastrowid,)).fetchone())

@app.get("/api/projects/{pid}")
def get_project(pid:int):
    c = get_db()
    proj = c.execute("SELECT * FROM project WHERE id=?", (pid,)).fetchone()
    if not proj: raise HTTPException(404)
    result = dict(proj)
    if proj["project_type"] == "building":
        assemblies = c.execute("SELECT * FROM project_assembly WHERE project_id=? ORDER BY created_at", (pid,)).fetchall()
        result["assemblies"] = []
        for asm in assemblies:
            items = c.execute("""
                SELECT ai.*, p.name_en, p.declared_unit as epd_declared_unit,
                       p.manufacturer, p.category_l2, p.mass_per_unit,
                       COALESCE((SELECT SUM(weight_perc) FROM material_content
                                 WHERE process_uuid=p.uuid AND is_recycled=1),0) as recycled_pct
                FROM assembly_item ai JOIN process p ON p.uuid=ai.process_uuid
                WHERE ai.assembly_id=?
            """, (asm["id"],)).fetchall()
            d = dict(asm); d["items"] = rows(items); result["assemblies"].append(d)
    else:
        stages = c.execute("""
            SELECT * FROM lifecycle_stage WHERE project_id=?
            ORDER BY CASE stage_code
                WHEN 'A1' THEN 1 WHEN 'A2' THEN 2 WHEN 'A3' THEN 3 WHEN 'A4' THEN 4 WHEN 'A5' THEN 5
                WHEN 'B1' THEN 6 WHEN 'B2' THEN 7 WHEN 'B3' THEN 8 WHEN 'B4' THEN 9
                WHEN 'B5' THEN 10 WHEN 'B6' THEN 11 WHEN 'B7' THEN 12
                WHEN 'C1' THEN 13 WHEN 'C2' THEN 14 WHEN 'C3' THEN 15 WHEN 'C4' THEN 16
                WHEN 'D' THEN 17 ELSE 18 END
        """, (pid,)).fetchall()
        result["has_a2"] = any(s["stage_code"]=="A2" for s in stages)
        result["stages"] = []
        for stage in stages:
            d = dict(stage)
            d["items"] = rows(c.execute("""
                SELECT si.*,
                    COALESCE(p.name_en, cp.name) as name_en,
                    COALESCE(p.declared_unit, cp.declared_unit) as epd_declared_unit,
                    COALESCE(p.manufacturer, cp.manufacturer) as manufacturer,
                    COALESCE(p.category_l2, cp.category_l2) as category_l2,
                    COALESCE(p.mass_per_unit, cp.mass_per_unit, 0) as auto_mass_per_unit,
                    CASE WHEN si.process_uuid LIKE 'custom_%' THEN 1 ELSE 0 END as is_custom,
                    COALESCE((SELECT SUM(weight_perc) FROM material_content
                              WHERE process_uuid=p.uuid AND is_recycled=1), cp.recycled_pct, 0) as recycled_pct
                FROM stage_item si
                LEFT JOIN process        p  ON p.uuid=si.process_uuid AND si.process_uuid NOT LIKE 'custom_%'
                LEFT JOIN custom_product cp ON ('custom_'||cp.id)=si.process_uuid
                WHERE si.stage_id=?
            """, (stage["id"],)).fetchall())
            if stage["stage_code"]=="A3":
                d["waste_streams"] = rows(c.execute(
                    "SELECT * FROM a3_waste WHERE stage_id=? ORDER BY created_at", (stage["id"],)).fetchall())
            result["stages"].append(d)
    return result

@app.put("/api/projects/{pid}")
def update_project(pid:int, data:ProjectUpdate):
    c = get_db()
    updates = {k:v for k,v in data.model_dump().items() if v is not None}
    updates["updated_at"] = now()
    c.execute(f"UPDATE project SET {','.join(f'{k}=?' for k in updates)} WHERE id=?", list(updates.values())+[pid])
    c.commit()
    return dict(c.execute("SELECT * FROM project WHERE id=?", (pid,)).fetchone())

@app.delete("/api/projects/{pid}")
def delete_project(pid:int):
    c = get_db(); c.execute("DELETE FROM project WHERE id=?", (pid,)); c.commit(); return {"deleted":pid}

# ── ASSEMBLIES ────────────────────────────────────────────────────
class AssemblyCreate(BaseModel):
    name:str; notes:Optional[str]=""

@app.post("/api/projects/{pid}/assemblies", status_code=201)
def create_assembly(pid:int, data:AssemblyCreate):
    c = get_db()
    cur = c.execute("INSERT INTO project_assembly (project_id,name,notes,created_at) VALUES (?,?,?,?)",
                    (pid,data.name,data.notes,now()))
    c.commit()
    return dict(c.execute("SELECT * FROM project_assembly WHERE id=?", (cur.lastrowid,)).fetchone())

@app.delete("/api/assemblies/{aid}")
def delete_assembly(aid:int):
    c = get_db()
    c.execute("DELETE FROM assembly_item WHERE assembly_id=?", (aid,))
    c.execute("DELETE FROM project_assembly WHERE id=?", (aid,))
    c.commit(); return {"deleted":aid}

class AssemblyItemCreate(BaseModel):
    process_uuid:str; quantity:float=1; unit:str="piece"
    lifespan_yr:float=0; transport_km:float=0; notes:Optional[str]=""

class AssemblyItemUpdate(BaseModel):
    quantity:Optional[float]=None; lifespan_yr:Optional[float]=None; transport_km:Optional[float]=None

@app.post("/api/assemblies/{aid}/items", status_code=201)
def add_assembly_item(aid:int, data:AssemblyItemCreate):
    c = get_db()
    proc = c.execute("SELECT declared_unit FROM process WHERE uuid=?", (data.process_uuid,)).fetchone()
    if not proc: raise HTTPException(404)
    cur = c.execute("""
        INSERT INTO assembly_item (assembly_id,process_uuid,quantity,unit,lifespan_yr,transport_km,notes)
        VALUES (?,?,?,?,?,?,?)
    """, (aid,data.process_uuid,data.quantity,proc["declared_unit"] or data.unit,
          data.lifespan_yr,data.transport_km,data.notes))
    c.commit()
    c.execute("UPDATE project SET updated_at=? WHERE id=(SELECT project_id FROM project_assembly WHERE id=?)",(now(),aid))
    c.commit()
    return dict(c.execute("SELECT * FROM assembly_item WHERE id=?", (cur.lastrowid,)).fetchone())

@app.put("/api/items/{iid}")
def update_assembly_item(iid:int, data:AssemblyItemUpdate):
    c = get_db()
    updates = {k:v for k,v in data.model_dump().items() if v is not None}
    if updates:
        c.execute(f"UPDATE assembly_item SET {','.join(f'{k}=?' for k in updates)} WHERE id=?", list(updates.values())+[iid])
        c.commit()
    return dict(c.execute("SELECT * FROM assembly_item WHERE id=?", (iid,)).fetchone())

@app.delete("/api/items/{iid}")
def delete_assembly_item(iid:int):
    c = get_db(); c.execute("DELETE FROM assembly_item WHERE id=?", (iid,)); c.commit(); return {"deleted":iid}

# ── STAGES ────────────────────────────────────────────────────────
@app.get("/api/stage-definitions")
def stage_definitions():
    return [{"code":c,"name":n} for c,n in STAGE_DEFINITIONS]

class StageCreate(BaseModel):
    stage_code:str; stage_name:Optional[str]=""; notes:Optional[str]=""

class StageUpdate(BaseModel):
    stage_name:Optional[str]=None; notes:Optional[str]=None
    product_mass_kg:Optional[float]=None; packaging_mass_kg:Optional[float]=None
    transport_mode:Optional[str]=None; transport_km:Optional[float]=None
    fuel_type:Optional[str]=None; custom_ef:Optional[float]=None

@app.post("/api/projects/{pid}/stages", status_code=201)
def create_stage(pid:int, data:StageCreate):
    c = get_db()
    name = data.stage_name or dict(STAGE_DEFINITIONS).get(data.stage_code, data.stage_code)
    cur  = c.execute("INSERT INTO lifecycle_stage (project_id,stage_code,stage_name,notes,created_at) VALUES (?,?,?,?,?)",
                     (pid,data.stage_code,name,data.notes,now()))
    c.commit()
    c.execute("UPDATE project SET updated_at=? WHERE id=?", (now(),pid)); c.commit()
    return dict(c.execute("SELECT * FROM lifecycle_stage WHERE id=?", (cur.lastrowid,)).fetchone())

@app.put("/api/stages/{sid}")
def update_stage(sid:int, data:StageUpdate):
    c = get_db()
    updates = {k:v for k,v in data.model_dump().items() if v is not None}
    if updates:
        c.execute(f"UPDATE lifecycle_stage SET {','.join(f'{k}=?' for k in updates)} WHERE id=?", list(updates.values())+[sid])
        c.commit()
    return dict(c.execute("SELECT * FROM lifecycle_stage WHERE id=?", (sid,)).fetchone())

@app.delete("/api/stages/{sid}")
def delete_stage(sid:int):
    c = get_db()
    c.execute("DELETE FROM stage_item WHERE stage_id=?", (sid,))
    c.execute("DELETE FROM a3_waste WHERE stage_id=?", (sid,))
    c.execute("DELETE FROM lifecycle_stage WHERE id=?", (sid,))
    c.commit(); return {"deleted":sid}

# ── STAGE ITEMS ───────────────────────────────────────────────────
class StageItemCreate(BaseModel):
    process_uuid:str; quantity:float=1.0; unit:str="kg"; mass_kg:float=0.0
    transport_mode:str="truck_20t"; transport_km:float=0.0
    waste_pct:float=0.0; waste_destination:str="landfill"; is_energy:int=0; notes:Optional[str]=""

class StageItemUpdate(BaseModel):
    quantity:Optional[float]=None; mass_kg:Optional[float]=None
    transport_mode:Optional[str]=None; transport_km:Optional[float]=None
    waste_pct:Optional[float]=None; waste_destination:Optional[str]=None
    is_energy:Optional[int]=None; notes:Optional[str]=None

@app.post("/api/stages/{sid}/items", status_code=201)
def add_stage_item(sid:int, data:StageItemCreate):
    c = get_db()
    stage = c.execute("SELECT * FROM lifecycle_stage WHERE id=?", (sid,)).fetchone()
    if not stage: raise HTTPException(404)
    if data.process_uuid.startswith("custom_"):
        cid  = int(data.process_uuid.replace("custom_",""))
        prod = c.execute("SELECT declared_unit, mass_per_unit FROM custom_product WHERE id=?", (cid,)).fetchone()
    else:
        prod = c.execute("SELECT declared_unit, mass_per_unit FROM process WHERE uuid=?", (data.process_uuid,)).fetchone()
    if not prod: raise HTTPException(404, "Product not found")
    # Auto-fill mass_kg from flow data if user didn't provide it
    mass_kg = data.mass_kg
    if mass_kg == 0 and prod["mass_per_unit"] and prod["mass_per_unit"] > 0:
        mass_kg = prod["mass_per_unit"] * data.quantity
    is_energy = 1 if (stage["stage_code"]=="A3" and data.is_energy) else data.is_energy
    cur = c.execute("""
        INSERT INTO stage_item
            (stage_id,process_uuid,quantity,unit,mass_kg,transport_mode,
             transport_km,waste_pct,waste_destination,is_energy,notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (sid,data.process_uuid,data.quantity,prod["declared_unit"] or data.unit,
          mass_kg,data.transport_mode,data.transport_km,
          data.waste_pct,data.waste_destination,is_energy,data.notes))
    c.commit()
    c.execute("UPDATE project SET updated_at=? WHERE id=(SELECT project_id FROM lifecycle_stage WHERE id=?)",(now(),sid))
    c.commit()
    return dict(c.execute("SELECT * FROM stage_item WHERE id=?", (cur.lastrowid,)).fetchone())

@app.put("/api/stage-items/{iid}")
def update_stage_item(iid:int, data:StageItemUpdate):
    c = get_db()
    updates = {k:v for k,v in data.model_dump().items() if v is not None}
    if updates:
        c.execute(f"UPDATE stage_item SET {','.join(f'{k}=?' for k in updates)} WHERE id=?", list(updates.values())+[iid])
        c.commit()
    return dict(c.execute("SELECT * FROM stage_item WHERE id=?", (iid,)).fetchone())

@app.delete("/api/stage-items/{iid}")
def delete_stage_item(iid:int):
    c = get_db(); c.execute("DELETE FROM stage_item WHERE id=?", (iid,)); c.commit(); return {"deleted":iid}

# ── A3 WASTE ──────────────────────────────────────────────────────
class WasteCreate(BaseModel):
    waste_name:str; waste_type:str="non_hazardous"; mass_kg:float=0
    destination:str="landfill"; recycling_pct:float=0; notes:Optional[str]=""

class WasteUpdate(BaseModel):
    waste_name:Optional[str]=None; waste_type:Optional[str]=None; mass_kg:Optional[float]=None
    destination:Optional[str]=None; recycling_pct:Optional[float]=None; notes:Optional[str]=None

@app.post("/api/stages/{sid}/waste", status_code=201)
def add_waste_stream(sid:int, data:WasteCreate):
    c = get_db()
    cur = c.execute("""
        INSERT INTO a3_waste (stage_id,waste_name,waste_type,mass_kg,destination,recycling_pct,notes,created_at)
        VALUES (?,?,?,?,?,?,?,?)
    """, (sid,data.waste_name,data.waste_type,data.mass_kg,data.destination,data.recycling_pct,data.notes,now()))
    c.commit()
    return dict(c.execute("SELECT * FROM a3_waste WHERE id=?", (cur.lastrowid,)).fetchone())

@app.put("/api/waste/{wid}")
def update_waste(wid:int, data:WasteUpdate):
    c = get_db()
    updates = {k:v for k,v in data.model_dump().items() if v is not None}
    if updates:
        c.execute(f"UPDATE a3_waste SET {','.join(f'{k}=?' for k in updates)} WHERE id=?", list(updates.values())+[wid])
        c.commit()
    return dict(c.execute("SELECT * FROM a3_waste WHERE id=?", (wid,)).fetchone())

@app.delete("/api/waste/{wid}")
def delete_waste(wid:int):
    c = get_db(); c.execute("DELETE FROM a3_waste WHERE id=?", (wid,)); c.commit(); return {"deleted":wid}

# ── IMPACT HELPERS ────────────────────────────────────────────────
def _get_epd_impacts(conn, uuid:str) -> dict:
    if uuid.startswith("custom_"):
        cid  = int(uuid.replace("custom_",""))
        prod = conn.execute("SELECT * FROM custom_product WHERE id=?", (cid,)).fetchone()
        if not prod: return {}
        p = dict(prod)
        return {
            "GWP-total":     {"A1-A3": p.get("gwp_total",0)},
            "GWP-fossil":    {"A1-A3": p.get("gwp_fossil",0)},
            "ODP":           {"A1-A3": p.get("odp",0)},
            "AP":            {"A1-A3": p.get("ap",0)},
            "EP-freshwater": {"A1-A3": p.get("ep_freshwater",0)},
            "EP-marine":     {"A1-A3": p.get("ep_marine",0)},
            "POCP":          {"A1-A3": p.get("pocp",0)},
            "ADPE":          {"A1-A3": p.get("adpe",0)},
            "ADPF":          {"A1-A3": p.get("adpf",0)},
            "PENRT":         {"A1-A3": p.get("penrt",0)},
        }
    pivot = {}
    for i in conn.execute("SELECT indicator_code,module,value FROM impact WHERE process_uuid=? AND data_type='LCIA'", (uuid,)).fetchall():
        pivot.setdefault(i["indicator_code"],{})[i["module"]] = i["value"]
    return pivot

def _resolve_name(conn, uuid:str) -> str:
    if uuid.startswith("custom_"):
        cid  = int(uuid.replace("custom_",""))
        prod = conn.execute("SELECT name FROM custom_product WHERE id=?", (cid,)).fetchone()
        return prod["name"] if prod else "Custom"
    proc = conn.execute("SELECT name_en,name_de FROM process WHERE uuid=?", (uuid,)).fetchone()
    return (proc["name_en"] or proc["name_de"]) if proc else uuid

# ── CALCULATION ───────────────────────────────────────────────────
@app.get("/api/projects/{pid}/calculate")
def calculate_project(pid:int):
    c = get_db()
    proj = c.execute("SELECT * FROM project WHERE id=?", (pid,)).fetchone()
    if not proj: raise HTTPException(404)
    return _calc_building(c,dict(proj)) if proj["project_type"]=="building" else _calc_product(c,dict(proj))

def _calc_building(c, proj):
    MODS = ["A1-A3","A4","A5","C1","C2","C3","C4","D"]
    assemblies  = c.execute("SELECT * FROM project_assembly WHERE project_id=?", (proj["id"],)).fetchall()
    proj_totals, asm_results = {}, []
    for asm in assemblies:
        raw = c.execute("SELECT * FROM assembly_item WHERE assembly_id=?", (asm["id"],)).fetchall()
        asm_totals, lines = {}, []
        for it in raw:
            proc = c.execute("SELECT name_en,declared_unit FROM process WHERE uuid=?", (it["process_uuid"],)).fetchone()
            if not proc: continue
            impacts = _get_epd_impacts(c, it["process_uuid"])
            reps    = max(1,round(50/it["lifespan_yr"])) if it["lifespan_yr"] and it["lifespan_yr"]>0 else 1
            item_t  = {}
            for code,mods in impacts.items():
                for mod,val in mods.items():
                    if mod not in MODS: continue
                    v = (val or 0)*it["quantity"]*reps
                    _add_to(asm_totals,code,mod,v); item_t.setdefault(code,{})[mod]=v
            for code,mods in asm_totals.items():
                for mod,val in mods.items(): _add_to(proj_totals,code,mod,val)
            lines.append({"name":proc["name_en"],"quantity":it["quantity"],"replacements":reps,"totals":item_t})
        gwp = sum((asm_totals.get("GWP-total") or {}).values())
        asm_results.append({"assembly_id":asm["id"],"assembly_name":asm["name"],
                            "totals":asm_totals,"line_items":lines,"gwp":gwp})
    gwp_total = sum((proj_totals.get("GWP-total") or {}).values())
    fa = proj.get("floor_area") or 0
    return {"project":proj,"type":"building","assemblies":asm_results,"totals":proj_totals,
            "gwp_total":gwp_total,"gwp_per_m2":round(gwp_total/fa,3) if fa>0 else None,"floor_area":fa}

def _calc_product(c, proj):
    stages = c.execute("""
        SELECT * FROM lifecycle_stage WHERE project_id=?
        ORDER BY CASE stage_code
            WHEN 'A1' THEN 1 WHEN 'A2' THEN 2 WHEN 'A3' THEN 3 WHEN 'A4' THEN 4 WHEN 'A5' THEN 5
            WHEN 'B1' THEN 6 WHEN 'B2' THEN 7 WHEN 'B3' THEN 8 WHEN 'B4' THEN 9
            WHEN 'B5' THEN 10 WHEN 'B6' THEN 11 WHEN 'B7' THEN 12
            WHEN 'C1' THEN 13 WHEN 'C2' THEN 14 WHEN 'C3' THEN 15 WHEN 'C4' THEN 16
            WHEN 'D' THEN 17 ELSE 18 END
    """, (proj["id"],)).fetchall()
    proj_totals, stage_results = {}, []
    a1_data = []
    for stage in stages:
        code      = stage["stage_code"]
        stage_tot = {}; lines = []; detail = {}
        if code == "A1":
            for it in c.execute("SELECT * FROM stage_item WHERE stage_id=?", (stage["id"],)).fetchall():
                impacts = _get_epd_impacts(c, it["process_uuid"])
                name    = _resolve_name(c, it["process_uuid"])
                qty     = it["quantity"] or 1
                item_t  = {}
                for ind,mods in impacts.items():
                    v = sum((x or 0) for x in mods.values()) * qty
                    _add_to(stage_tot,ind,"A1",v); item_t[ind]={"A1":v}
                a1_data.append({
                    "name":       name,
                    "mass_kg":    (it["mass_kg"] or 0)*qty,
                    "mode":       it["transport_mode"] or "truck_20t",
                    "km":         it["transport_km"]   or 0,
                    "waste_pct":  it["waste_pct"]      or 0,
                    "waste_dest": it["waste_destination"] or "landfill",
                })
                lines.append({"name":name,"quantity":qty,"unit":it["unit"],
                               "mass_kg":it["mass_kg"] or 0,"km":it["transport_km"] or 0,
                               "mode":it["transport_mode"] or "truck_20t",
                               "waste_pct":it["waste_pct"] or 0,"totals":item_t})
        elif code == "A2":
            fuel = stage["fuel_type"] or "diesel"; cef = stage["custom_ef"] or 0
            total_gwp = 0
            for a1 in a1_data:
                if a1["mass_kg"]>0 and a1["km"]>0:
                    ef  = _get_ef(a1["mode"], fuel, cef)
                    gwp = (a1["mass_kg"]/1000)*a1["km"]*ef
                    total_gwp += gwp
                    lines.append({"name":f"Transport: {a1['name']}","mass_kg":a1["mass_kg"],
                                  "km":a1["km"],"mode":a1["mode"],"fuel":fuel,"ef":ef,"gwp":gwp})
            if total_gwp>0: _add_to(stage_tot,"GWP-total","A2",total_gwp)
            detail.update({"auto_calculated":True,"total_gwp":total_gwp,"fuel_type":fuel})
        elif code == "A3":
            for it in c.execute("SELECT * FROM stage_item WHERE stage_id=?", (stage["id"],)).fetchall():
                impacts = _get_epd_impacts(c, it["process_uuid"])
                name    = _resolve_name(c, it["process_uuid"])
                qty     = it["quantity"] or 1; item_t = {}
                for ind,mods in impacts.items():
                    v = sum((x or 0) for x in mods.values())*qty
                    _add_to(stage_tot,ind,"A3",v); item_t[ind]={"A3":v}
                lines.append({"name":name,"quantity":qty,"unit":it["unit"],
                               "is_energy":it["is_energy"] or 0,"totals":item_t})
            waste_gwp, waste_items = 0, []
            for a1 in a1_data:
                if a1["waste_pct"]>0 and a1["mass_kg"]>0:
                    wm  = a1["mass_kg"]*a1["waste_pct"]/100
                    gwp = wm*WASTE_EF.get(a1["waste_dest"],0.021)
                    waste_gwp += gwp
                    waste_items.append({"source":a1["name"],"waste_kg":wm,"destination":a1["waste_dest"],"gwp":gwp})
            for ws in c.execute("SELECT * FROM a3_waste WHERE stage_id=?", (stage["id"],)).fetchall():
                gwp = ws["mass_kg"]*WASTE_EF.get(ws["destination"],0.021)
                waste_gwp += gwp
                waste_items.append({"source":ws["waste_name"],"waste_kg":ws["mass_kg"],
                                    "destination":ws["destination"],"waste_type":ws["waste_type"],"gwp":gwp})
            if waste_gwp>0: _add_to(stage_tot,"GWP-total","A3",waste_gwp)
            detail.update({"waste_items":waste_items,"waste_gwp":waste_gwp})
        elif code == "A4":
            mass=(stage["product_mass_kg"] or 0)+(stage["packaging_mass_kg"] or 0)
            km=stage["transport_km"] or 0; mode=stage["transport_mode"] or "truck_20t"
            fuel=stage["fuel_type"] or "diesel"; cef=stage["custom_ef"] or 0
            if mass>0 and km>0:
                ef=_get_ef(mode,fuel,cef); gwp=(mass/1000)*km*ef
                _add_to(stage_tot,"GWP-total","A4",gwp)
                lines.append({"name":"A4 Transport to site","product_kg":stage["product_mass_kg"] or 0,
                              "packaging_kg":stage["packaging_mass_kg"] or 0,
                              "total_kg":mass,"km":km,"mode":mode,"fuel":fuel,"ef":ef,"gwp":gwp})
            detail.update({"auto_calculated":True,"fuel_type":fuel,"transport_mode":mode,
                           "transport_km":km,"product_mass_kg":stage["product_mass_kg"] or 0,
                           "packaging_mass_kg":stage["packaging_mass_kg"] or 0,"custom_ef":cef})
        elif code == "C2":
            mass=stage["product_mass_kg"] or 0; km=stage["transport_km"] or 0
            mode=stage["transport_mode"] or "truck_20t"; fuel=stage["fuel_type"] or "diesel"
            cef=stage["custom_ef"] or 0
            if mass>0 and km>0:
                ef=_get_ef(mode,fuel,cef); gwp=(mass/1000)*km*ef
                _add_to(stage_tot,"GWP-total","C2",gwp)
                lines.append({"name":"C2 Transport to waste","product_kg":mass,
                              "km":km,"mode":mode,"fuel":fuel,"ef":ef,"gwp":gwp})
            detail.update({"auto_calculated":True,"fuel_type":fuel,"transport_mode":mode,
                           "transport_km":km,"product_mass_kg":mass,"custom_ef":cef})
        else:
            for it in c.execute("SELECT * FROM stage_item WHERE stage_id=?", (stage["id"],)).fetchall():
                impacts = _get_epd_impacts(c, it["process_uuid"])
                name    = _resolve_name(c, it["process_uuid"])
                qty     = it["quantity"] or 1; item_t = {}
                for ind,mods in impacts.items():
                    v = sum((x or 0) for x in mods.values())*qty
                    _add_to(stage_tot,ind,code,v); item_t[ind]={code:v}
                lines.append({"name":name,"quantity":qty,"unit":it["unit"],"totals":item_t})
        for ind,mods in stage_tot.items():
            for mod,val in mods.items(): _add_to(proj_totals,ind,mod,val)
        gwp_stage = sum((stage_tot.get("GWP-total") or {}).values())
        stage_results.append({"stage_id":stage["id"],"stage_code":code,"stage_name":stage["stage_name"],
                               "totals":stage_tot,"line_items":lines,"gwp":gwp_stage,**detail})
    gwp_total = sum((proj_totals.get("GWP-total") or {}).values())
    ref_qty   = proj.get("ref_flow_qty") or 1
    ref_unit  = proj.get("ref_flow_unit") or "piece"
    return {"project":proj,"type":"product","stages":stage_results,"totals":proj_totals,
            "gwp_total":gwp_total,"gwp_per_unit":round(gwp_total/ref_qty,4),
            "ref_flow":f"{ref_qty} {ref_unit}"}

# ── QUICK CALCULATOR ──────────────────────────────────────────────
class BOMItem(BaseModel):
    uuid:str; quantity:float; unit:str="piece"; lifespan_yr:float=0; transport_km:float=0

class CalculateRequest(BaseModel):
    name:str="Calculation"; items:List[BOMItem]
    modules:List[str]=["A1-A3","A4","A5","C1","C2","C3","C4","D"]

@app.post("/api/calculate")
def calculate(req:CalculateRequest):
    c = get_db(); totals, lines = {}, []
    for item in req.items:
        proc = c.execute("SELECT name_en,declared_unit FROM process WHERE uuid=?", (item.uuid,)).fetchone()
        if not proc: continue
        impacts = _get_epd_impacts(c, item.uuid)
        rc_pct  = c.execute("SELECT COALESCE(SUM(weight_perc),0) FROM material_content WHERE process_uuid=? AND is_recycled=1", (item.uuid,)).fetchone()[0]
        reps    = max(1,round(50/item.lifespan_yr)) if item.lifespan_yr and item.lifespan_yr>0 else 1
        item_impacts, item_totals = {}, {}
        for code,mods in impacts.items():
            for mod,val in mods.items():
                v = (val or 0)*item.quantity*reps
                item_impacts.setdefault(code,{})[mod]=v
                if mod in req.modules:
                    _add_to(totals,code,mod,v); item_totals.setdefault(code,{})[mod]=v
        if item.transport_km>0: _add_to(totals,"GWP-total","A4",item.transport_km*item.quantity*0.0001)
        lines.append({"uuid":item.uuid,"name":proc["name_en"],"declared_unit":proc["declared_unit"],
                       "quantity":item.quantity,"unit":item.unit,"replacements":reps,
                       "recycled_pct":rc_pct,"impacts":item_impacts,"totals":item_totals})
    return {"name":req.name,"line_items":lines,"totals":totals,"modules":req.modules}
