"""
OEKOBAUDAT ILCD Ingestion Script
=================================
Reads all XML files from /processes, /flows, /flowproperties folders
and populates lca.db with structured, normalized data.

Usage:
    python ingest.py --data-dir ./your_data_folder
    python ingest.py --data-dir ./your_data_folder --reset   # wipe and rebuild DB

Folder structure expected:
    your_data_folder/
    ├── processes/       ← main EPD process files
    ├── flows/           ← flow definition files
    └── flowproperties/  ← unit/flow property files (optional)
"""

import sqlite3
import os
import sys
import argparse
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime

# ── Namespace map (covers all namespaces found in OEKOBAUDAT ILCD files) ──────
NS = {
    "p":       "http://lca.jrc.it/ILCD/Process",
    "common":  "http://lca.jrc.it/ILCD/Common",
    "epd":     "http://www.iai.kit.edu/EPD/2013",
    "epd2":    "http://www.indata.network/EPD/2019",
    "flow":    "http://lca.jrc.it/ILCD/Flow",
    "fp":      "http://lca.jrc.it/ILCD/FlowProperty",
}

# ── All LCA lifecycle modules we will store ───────────────────────────────────
MODULES = ["A1", "A2", "A3", "A1-A3", "A4", "A5",
           "B1", "B2", "B3", "B4", "B5", "B6", "B7",
           "C1", "C2", "C3", "C4", "D"]

# ── Impact indicator short codes → readable names ────────────────────────────
IMPACT_LABELS = {
    "GWP-total":      "Global Warming Potential - total",
    "GWP-fossil":     "Global Warming Potential - fossil",
    "GWP-biogenic":   "Global Warming Potential - biogenic",
    "GWP-luluc":      "Global Warming Potential - land use",
    "ODP":            "Ozone Depletion Potential",
    "AP":             "Acidification Potential",
    "EP-freshwater":  "Eutrophication - freshwater",
    "EP-marine":      "Eutrophication - marine",
    "EP-terrestrial": "Eutrophication - terrestrial",
    "POCP":           "Photochemical Ozone Creation Potential",
    "ADPE":           "Abiotic Depletion - non-fossil",
    "ADPF":           "Abiotic Depletion - fossil",
    "WDP":            "Water Deprivation Potential",
    # Resource use indicators
    "PERE":   "Renewable primary energy as energy carrier",
    "PERM":   "Renewable primary energy as raw material",
    "PERT":   "Total renewable primary energy",
    "PENRE":  "Non-renewable primary energy as energy carrier",
    "PENRM":  "Non-renewable primary energy as raw material",
    "PENRT":  "Total non-renewable primary energy",
    "SM":     "Use of secondary material",
    "RSF":    "Renewable secondary fuels",
    "NRSF":   "Non-renewable secondary fuels",
    "FW":     "Net use of fresh water",
    # Waste indicators
    "HWD":    "Hazardous waste disposed",
    "NHWD":   "Non-hazardous waste disposed",
    "RWD":    "Radioactive waste disposed",
    "CRU":    "Components for re-use",
    "MFR":    "Materials for recycling",
    "MER":    "Materials for energy recovery",
    "EEE":    "Exported electrical energy",
    "EET":    "Exported thermal energy",
}

def get_text(el, xpath, ns=NS, default=""):
    """Safe XPath text extraction."""
    found = el.find(xpath, ns)
    return (found.text or "").strip() if found is not None else default

def get_attr(el, attr, default=""):
    return el.get(attr, default)

def detect_indicator_code(description_en: str, description_de: str) -> str:
    """
    Extract short indicator code (e.g. 'GWP-total') from the
    English or German short description found in the XML.
    Looks for text inside parentheses like '(GWP-total)'.
    """
    import re
    for text in [description_en, description_de]:
        match = re.search(r'\(([^)]+)\)', text)
        if match:
            code = match.group(1).strip()
            # Normalise known variants
            code = code.replace("GWP total", "GWP-total")
            return code
    return description_en  # fallback: use full description

# ─────────────────────────────────────────────────────────────────────────────
# DATABASE SETUP
# ─────────────────────────────────────────────────────────────────────────────

SCHEMA = """
-- Core process/EPD table
CREATE TABLE IF NOT EXISTS process (
    uuid            TEXT PRIMARY KEY,
    name_en         TEXT,
    name_de         TEXT,
    category_l0     TEXT,
    category_l1     TEXT,
    category_l2     TEXT,
    location        TEXT,
    reference_year  INTEGER,
    valid_until     INTEGER,
    declared_unit   TEXT,
    epd_type        TEXT,          -- e.g. 'average dataset'
    standard        TEXT,          -- e.g. 'EN 15804+A2'
    manufacturer    TEXT,
    registration_no TEXT,
    publisher       TEXT,
    reviewer        TEXT,
    comment_en      TEXT,
    xml_file        TEXT,
    ingested_at     TEXT
);

-- Environmental impact results (LCIA)
CREATE TABLE IF NOT EXISTS impact (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    process_uuid    TEXT NOT NULL,
    indicator_code  TEXT NOT NULL,   -- e.g. 'GWP-total'
    indicator_name  TEXT,
    unit            TEXT,
    module          TEXT NOT NULL,   -- e.g. 'A1-A3', 'C3', 'D'
    value           REAL,
    data_type       TEXT DEFAULT 'LCIA',   -- 'LCIA' or 'LCI'
    FOREIGN KEY (process_uuid) REFERENCES process(uuid)
);

-- Normalization profiles (per-kg basis for comparison)
CREATE TABLE IF NOT EXISTS normalization_profile (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    process_uuid    TEXT NOT NULL,
    indicator_code  TEXT NOT NULL,
    module          TEXT NOT NULL,
    value_raw       REAL,      -- original declared unit value
    value_per_kg    REAL,      -- normalized to 1 kg
    declared_mass_kg REAL,     -- mass extracted from XML
    FOREIGN KEY (process_uuid) REFERENCES process(uuid)
);

-- Circularity signals (secondary material, recycling, energy recovery)
CREATE TABLE IF NOT EXISTS circularity_signals (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    process_uuid    TEXT NOT NULL,
    signal_type     TEXT NOT NULL,   -- 'SM', 'MFR', 'MER', 'CRU'
    module          TEXT NOT NULL,
    value           REAL,
    unit            TEXT,
    FOREIGN KEY (process_uuid) REFERENCES process(uuid)
);

-- Material content declaration (from epd2:contentDeclaration)
CREATE TABLE IF NOT EXISTS material_content (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    process_uuid    TEXT NOT NULL,
    material_name   TEXT,
    weight_perc     REAL,
    mass_kg         REAL,
    is_recycled     INTEGER DEFAULT 0,
    is_packaging    INTEGER DEFAULT 0,
    FOREIGN KEY (process_uuid) REFERENCES process(uuid)
);

-- Flow reference table (from flows/ folder)
CREATE TABLE IF NOT EXISTS flow (
    uuid            TEXT PRIMARY KEY,
    name_en         TEXT,
    name_de         TEXT,
    category        TEXT,
    flow_type       TEXT,
    cas_number      TEXT,
    xml_file        TEXT
);

-- Ingestion log
CREATE TABLE IF NOT EXISTS ingest_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path   TEXT,
    status      TEXT,    -- 'ok', 'error', 'skipped'
    message     TEXT,
    ts          TEXT
);

-- Indexes for fast search
CREATE INDEX IF NOT EXISTS idx_impact_uuid     ON impact(process_uuid);
CREATE INDEX IF NOT EXISTS idx_impact_code     ON impact(indicator_code);
CREATE INDEX IF NOT EXISTS idx_process_name    ON process(name_en);
CREATE INDEX IF NOT EXISTS idx_process_cat     ON process(category_l2);
"""

def init_db(db_path: str, reset: bool = False) -> sqlite3.Connection:
    if reset and os.path.exists(db_path):
        os.remove(db_path)
        print(f"  [reset] Deleted existing {db_path}")
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    conn.commit()
    print(f"  [db] Database ready: {db_path}")
    return conn

# ─────────────────────────────────────────────────────────────────────────────
# PROCESS XML PARSER
# ─────────────────────────────────────────────────────────────────────────────

def parse_process(xml_path: str) -> dict | None:
    """
    Parse one ILCD process/EPD XML file.
    Returns a dict with all extracted data, or None on failure.
    """
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except ET.ParseError as e:
        return {"error": f"XML parse error: {e}"}

    result = {
        "xml_file": os.path.basename(xml_path),
        "impacts": [],          # list of impact dicts
        "materials": [],        # list of material content dicts
        "circularity": [],      # list of circularity signal dicts
    }

    # ── Metadata ─────────────────────────────────────────────────────────────
    dsi = root.find(".//p:dataSetInformation", NS)
    if dsi is None:
        return {"error": "No dataSetInformation found"}

    result["uuid"] = get_text(dsi, "common:UUID")
    if not result["uuid"]:
        return {"error": "No UUID found"}

    # Product name (English preferred)
    result["name_en"] = get_text(dsi, ".//p:baseName[@{http://www.w3.org/XML/1998/namespace}lang='en']")
    result["name_de"] = get_text(dsi, ".//p:baseName[@{http://www.w3.org/XML/1998/namespace}lang='de']")
    if not result["name_en"]:
        result["name_en"] = result["name_de"]

    # Classification
    classes = dsi.findall(".//common:class", NS)
    levels = {get_attr(c, "level"): c.text or "" for c in classes}
    result["category_l0"] = levels.get("0", "")
    result["category_l1"] = levels.get("1", "")
    result["category_l2"] = levels.get("2", "")

    # Comments
    result["comment_en"] = get_text(dsi, "common:generalComment[@{http://www.w3.org/XML/1998/namespace}lang='en']")

    # ── Material content declaration ──────────────────────────────────────────
    for mat in dsi.findall(".//epd2:material", NS):
        name_el = mat.find("epd2:name[@{http://www.w3.org/XML/1998/namespace}lang='en']", NS)
        if name_el is None:
            name_el = mat.find("epd2:name", NS)
        wp_el  = mat.find("epd2:weightPerc", NS)
        mass_el = mat.find("epd2:mass", NS)
        result["materials"].append({
            "material_name": (name_el.text or "").strip() if name_el is not None else "",
            "weight_perc":   float(wp_el.get("epd2:value", 0)) if wp_el is not None else 0.0,
            "mass_kg":       float(mass_el.get("epd2:value", 0)) if mass_el is not None else 0.0,
            "is_recycled":   1 if mat.get("{http://www.indata.network/EPD/2019}recycled", "0") != "0" else 0,
            "is_packaging":  1 if mat.get("{http://www.indata.network/EPD/2019}packaging", "false").lower() == "true" else 0,
        })

    # ── Time ─────────────────────────────────────────────────────────────────
    time_el = root.find(".//p:time", NS)
    result["reference_year"] = int(get_text(time_el, "common:referenceYear") or 0) if time_el is not None else 0
    result["valid_until"]    = int(get_text(time_el, "common:dataSetValidUntil") or 0) if time_el is not None else 0

    # ── Geography ────────────────────────────────────────────────────────────
    geo = root.find(".//p:locationOfOperationSupplyOrProduction", NS)
    result["location"] = get_attr(geo, "location") if geo is not None else ""

    # ── Modelling ─────────────────────────────────────────────────────────────
    lci = root.find(".//p:LCIMethodAndAllocation", NS)
    result["epd_type"] = get_text(lci, "epd:subType") if lci is not None else ""

    # ── Compliance (standard) ─────────────────────────────────────────────────
    comp = root.find(".//p:complianceDeclarations//common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='en']", NS)
    result["standard"] = (comp.text or "").strip() if comp is not None else ""

    # ── Administrative ────────────────────────────────────────────────────────
    admin = root.find(".//p:administrativeInformation", NS)
    if admin is not None:
        mfr = admin.find(".//p:dataGenerator//common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='en']", NS)
        result["manufacturer"] = (mfr.text or "").strip() if mfr is not None else ""

        pub = admin.find(".//p:publicationAndOwnership", NS)
        if pub is not None:
            result["registration_no"] = get_text(pub, "common:registrationNumber")
            pub_name = pub.find(".//common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='en']", NS)
            result["publisher"] = (pub_name.text or "").strip() if pub_name is not None else ""

    # ── Reviewer ─────────────────────────────────────────────────────────────
    rev = root.find(".//p:validation//common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='en']", NS)
    result["reviewer"] = (rev.text or "").strip() if rev is not None else ""

    # ── Declared unit (from reference exchange) ───────────────────────────────
    ref_flow_id = get_text(root, ".//p:quantitativeReference/p:referenceToReferenceFlow")
    for exch in root.findall(".//p:exchanges/p:exchange", NS):
        if get_attr(exch, "dataSetInternalID") == ref_flow_id:
            desc = exch.find(".//common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='en']", NS)
            result["declared_unit"] = (desc.text or "").strip() if desc is not None else "1 piece"
            break
    if "declared_unit" not in result:
        result["declared_unit"] = ""

    # ── LCIA Results ──────────────────────────────────────────────────────────
    for lcia_result in root.findall(".//p:LCIAResults/p:LCIAResult", NS):
        ref = lcia_result.find("p:referenceToLCIAMethodDataSet", NS)
        desc_en = get_text(ref, "common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='en']") if ref is not None else ""
        desc_de = get_text(ref, "common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='de']") if ref is not None else ""
        indicator_code = detect_indicator_code(desc_en, desc_de)
        indicator_name = IMPACT_LABELS.get(indicator_code, desc_en)

        # Unit
        unit_el = lcia_result.find(".//epd:referenceToUnitGroupDataSet/common:shortDescription", NS)
        unit = (unit_el.text or "").strip() if unit_el is not None else ""

        # Values per module
        for amt in lcia_result.findall(".//epd:amount", NS):
            module = amt.get("{http://www.iai.kit.edu/EPD/2013}module", "")
            try:
                value = float(amt.text or 0)
            except (ValueError, TypeError):
                value = None

            result["impacts"].append({
                "indicator_code": indicator_code,
                "indicator_name": indicator_name,
                "unit": unit,
                "module": module,
                "value": value,
                "data_type": "LCIA",
            })

    # ── LCI Exchange Results (resource use + waste) ───────────────────────────
    CIRCULARITY_CODES = {"SM", "MFR", "MER", "CRU"}

    for exch in root.findall(".//p:exchanges/p:exchange", NS):
        internal_id = get_attr(exch, "dataSetInternalID")
        if internal_id == ref_flow_id:
            continue  # skip reference flow

        desc_en = get_text(exch, ".//common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='en']")
        desc_de = get_text(exch, ".//common:shortDescription[@{http://www.w3.org/XML/1998/namespace}lang='de']")
        indicator_code = detect_indicator_code(desc_en, desc_de)
        indicator_name = IMPACT_LABELS.get(indicator_code, desc_en)

        unit_el = exch.find(".//epd:referenceToUnitGroupDataSet/common:shortDescription", NS)
        unit = (unit_el.text or "").strip() if unit_el is not None else ""

        for amt in exch.findall(".//epd:amount", NS):
            module = amt.get("{http://www.iai.kit.edu/EPD/2013}module", "")
            try:
                value = float(amt.text or 0)
            except (ValueError, TypeError):
                value = None

            impact_entry = {
                "indicator_code": indicator_code,
                "indicator_name": indicator_name,
                "unit": unit,
                "module": module,
                "value": value,
                "data_type": "LCI",
            }
            result["impacts"].append(impact_entry)

            # Also capture circularity signals separately
            if indicator_code in CIRCULARITY_CODES and value:
                result["circularity"].append({
                    "signal_type": indicator_code,
                    "module": module,
                    "value": value,
                    "unit": unit,
                })

    return result


# ─────────────────────────────────────────────────────────────────────────────
# FLOW XML PARSER
# ─────────────────────────────────────────────────────────────────────────────

def parse_flow(xml_path: str) -> dict | None:
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except ET.ParseError as e:
        return {"error": str(e)}

    uuid_el = root.find(".//common:UUID", NS)
    if uuid_el is None:
        return None

    name_en = ""
    name_de = ""
    for el in root.findall(".//{http://lca.jrc.it/ILCD/Flow}baseName"):
        lang = el.get("{http://www.w3.org/XML/1998/namespace}lang", "")
        if lang == "en":
            name_en = (el.text or "").strip()
        elif lang == "de":
            name_de = (el.text or "").strip()

    cat_el = root.find(".//{http://lca.jrc.it/ILCD/Flow}typeOfDataSet")
    cas_el = root.find(".//{http://lca.jrc.it/ILCD/Flow}CASNumber")

    return {
        "uuid":      (uuid_el.text or "").strip(),
        "name_en":   name_en or name_de,
        "name_de":   name_de,
        "flow_type": (cat_el.text or "").strip() if cat_el is not None else "",
        "cas_number": (cas_el.text or "").strip() if cas_el is not None else "",
        "xml_file":  os.path.basename(xml_path),
    }


# ─────────────────────────────────────────────────────────────────────────────
# DATABASE WRITERS
# ─────────────────────────────────────────────────────────────────────────────

def write_process(conn: sqlite3.Connection, data: dict):
    now = datetime.utcnow().isoformat()

    # Upsert process row
    conn.execute("""
        INSERT OR REPLACE INTO process
            (uuid, name_en, name_de, category_l0, category_l1, category_l2,
             location, reference_year, valid_until, declared_unit,
             epd_type, standard, manufacturer, registration_no,
             publisher, reviewer, comment_en, xml_file, ingested_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        data.get("uuid"), data.get("name_en"), data.get("name_de"),
        data.get("category_l0"), data.get("category_l1"), data.get("category_l2"),
        data.get("location"), data.get("reference_year"), data.get("valid_until"),
        data.get("declared_unit"), data.get("epd_type"), data.get("standard"),
        data.get("manufacturer"), data.get("registration_no"),
        data.get("publisher"), data.get("reviewer"),
        data.get("comment_en"), data.get("xml_file"), now,
    ))

    uuid = data["uuid"]

    # Delete old impact/material/circularity rows for this UUID (clean re-ingest)
    conn.execute("DELETE FROM impact WHERE process_uuid = ?", (uuid,))
    conn.execute("DELETE FROM material_content WHERE process_uuid = ?", (uuid,))
    conn.execute("DELETE FROM circularity_signals WHERE process_uuid = ?", (uuid,))
    conn.execute("DELETE FROM normalization_profile WHERE process_uuid = ?", (uuid,))

    # Insert impact rows
    for imp in data.get("impacts", []):
        conn.execute("""
            INSERT INTO impact
                (process_uuid, indicator_code, indicator_name, unit, module, value, data_type)
            VALUES (?,?,?,?,?,?,?)
        """, (uuid, imp["indicator_code"], imp["indicator_name"],
              imp["unit"], imp["module"], imp["value"], imp["data_type"]))

    # Insert material content
    for mat in data.get("materials", []):
        conn.execute("""
            INSERT INTO material_content
                (process_uuid, material_name, weight_perc, mass_kg, is_recycled, is_packaging)
            VALUES (?,?,?,?,?,?)
        """, (uuid, mat["material_name"], mat["weight_perc"],
              mat["mass_kg"], mat["is_recycled"], mat["is_packaging"]))

    # Insert circularity signals
    for sig in data.get("circularity", []):
        conn.execute("""
            INSERT INTO circularity_signals
                (process_uuid, signal_type, module, value, unit)
            VALUES (?,?,?,?,?)
        """, (uuid, sig["signal_type"], sig["module"], sig["value"], sig["unit"]))

    # ── Build normalization_profile ───────────────────────────────────────────
    # Find declared product mass from material content (Total Weight, not packaging)
    declared_mass = None
    for mat in data.get("materials", []):
        if "total weight" in mat["material_name"].lower() and not mat["is_packaging"]:
            declared_mass = mat["mass_kg"]
            break

    if declared_mass and declared_mass > 0:
        for imp in data.get("impacts", []):
            if imp["value"] is not None:
                conn.execute("""
                    INSERT INTO normalization_profile
                        (process_uuid, indicator_code, module, value_raw, value_per_kg, declared_mass_kg)
                    VALUES (?,?,?,?,?,?)
                """, (uuid, imp["indicator_code"], imp["module"],
                      imp["value"],
                      imp["value"] / declared_mass,
                      declared_mass))


def write_flow(conn: sqlite3.Connection, data: dict):
    conn.execute("""
        INSERT OR REPLACE INTO flow (uuid, name_en, name_de, flow_type, cas_number, xml_file)
        VALUES (?,?,?,?,?,?)
    """, (data["uuid"], data["name_en"], data["name_de"],
          data["flow_type"], data["cas_number"], data["xml_file"]))


def log_entry(conn: sqlite3.Connection, file_path: str, status: str, message: str = ""):
    conn.execute("""
        INSERT INTO ingest_log (file_path, status, message, ts)
        VALUES (?,?,?,?)
    """, (file_path, status, message, datetime.utcnow().isoformat()))


# ─────────────────────────────────────────────────────────────────────────────
# MAIN INGESTION LOOP
# ─────────────────────────────────────────────────────────────────────────────

def ingest_folder(conn: sqlite3.Connection, folder: Path, folder_type: str,
                  batch_size: int = 200):
    """
    Walk a folder, parse every .xml file, and write to DB in batches.
    folder_type: 'process' | 'flow'
    """
    xml_files = sorted(folder.glob("**/*.xml"))
    total = len(xml_files)
    if total == 0:
        print(f"  [warn] No XML files found in {folder}")
        return

    print(f"\n  Processing {total} files in '{folder.name}' ...")
    ok = err = skip = 0

    for i, xml_path in enumerate(xml_files, 1):
        try:
            if folder_type == "process":
                data = parse_process(str(xml_path))
            else:
                data = parse_flow(str(xml_path))

            if data is None:
                skip += 1
                log_entry(conn, str(xml_path), "skipped", "parse returned None")
            elif "error" in data:
                err += 1
                log_entry(conn, str(xml_path), "error", data["error"])
                print(f"  [!] {xml_path.name}: {data['error']}")
            else:
                if folder_type == "process":
                    write_process(conn, data)
                else:
                    write_flow(conn, data)
                ok += 1
                log_entry(conn, str(xml_path), "ok")

        except Exception as e:
            err += 1
            log_entry(conn, str(xml_path), "error", str(e))
            print(f"  [!] Unexpected error on {xml_path.name}: {e}")

        # Commit in batches & print progress
        if i % batch_size == 0:
            conn.commit()
            pct = round(i / total * 100)
            print(f"      {i}/{total} ({pct}%)  ok={ok}  err={err}  skip={skip}")

    conn.commit()
    print(f"  Done: ok={ok}  err={err}  skip={skip}")


def print_summary(conn: sqlite3.Connection):
    print("\n" + "="*55)
    print("  DATABASE SUMMARY")
    print("="*55)
    tables = ["process", "impact", "normalization_profile",
              "circularity_signals", "material_content", "flow", "ingest_log"]
    for t in tables:
        try:
            count = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            print(f"  {t:<30} {count:>8,} rows")
        except Exception:
            pass

    # Sample: top categories
    print("\n  Top categories (by process count):")
    rows = conn.execute("""
        SELECT category_l2, COUNT(*) as cnt
        FROM process
        WHERE category_l2 != ''
        GROUP BY category_l2
        ORDER BY cnt DESC
        LIMIT 10
    """).fetchall()
    for cat, cnt in rows:
        print(f"    {cat:<40} {cnt:>5}")

    # Normalization coverage
    norm = conn.execute("SELECT COUNT(DISTINCT process_uuid) FROM normalization_profile").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM process").fetchone()[0]
    if total:
        print(f"\n  Normalization coverage: {norm}/{total} products ({round(norm/total*100)}%)")
    print("="*55)


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Ingest OEKOBAUDAT ILCD XML data into lca.db")
    parser.add_argument("--data-dir",   default=".",       help="Root folder containing processes/, flows/, flowproperties/")
    parser.add_argument("--db",         default="lca.db",  help="Path to SQLite database (default: lca.db)")
    parser.add_argument("--reset",      action="store_true", help="Drop and recreate the database before ingesting")
    parser.add_argument("--only",       choices=["processes", "flows"], help="Only ingest one folder type")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    if not data_dir.exists():
        print(f"ERROR: Data directory not found: {data_dir}")
        sys.exit(1)

    print(f"\nOEKOBAUDAT ILCD Ingestion")
    print(f"  Data dir : {data_dir.resolve()}")
    print(f"  Database : {args.db}")
    print(f"  Reset    : {args.reset}")

    conn = init_db(args.db, reset=args.reset)

    # Ingest flows first (processes reference them)
    if args.only != "processes":
        for folder_name in ["flows", "flowproperties"]:
            folder = data_dir / folder_name
            if folder.exists():
                ingest_folder(conn, folder, "flow")
            else:
                print(f"  [skip] Folder not found: {folder}")

    # Ingest processes
    if args.only != "flows":
        for folder_name in ["processes", "process"]:
            folder = data_dir / folder_name
            if folder.exists():
                ingest_folder(conn, folder, "process")
                break
        else:
            # If no processes/ subfolder, try the data_dir itself
            xml_count = len(list(data_dir.glob("*.xml")))
            if xml_count > 0:
                print(f"  No processes/ subfolder found, scanning root dir ({xml_count} xml files)")
                ingest_folder(conn, data_dir, "process")
            else:
                print(f"  [warn] No processes/ folder found in {data_dir}")

    print_summary(conn)
    conn.close()
    print(f"\n  Ingestion complete. Database saved to: {args.db}\n")


if __name__ == "__main__":
    main()