"""
link_data.py — Fix mass_per_unit and pdf_uri linking
=====================================================
Processes reference flows via referenceToFlowDataSet (different UUID).
This script re-parses process XMLs to extract the flow_uuid reference,
then links mass data and PDF URIs correctly.

Run: python link_data.py "C:\\path\\to\\ILCD"
"""

import sqlite3
import sys
import os
from xml.etree import ElementTree as ET

DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"

NS_COMMON  = 'http://lca.jrc.it/ILCD/Common'
NS_PROCESS = 'http://lca.jrc.it/ILCD/Process'
NS_EPD     = 'http://www.iai.kit.edu/EPD/2013'
NS_EPD2    = 'http://www.indata.network/EPD/2019'

def parse_process_refs(path):
    """Extract process UUID, its reference flow UUID, source UUID, and mass from XML."""
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        pns  = NS_PROCESS

        # Process UUID
        uuid_el = root.find(f'.//{{{NS_COMMON}}}UUID')
        if uuid_el is None or not uuid_el.text:
            return None
        proc_uuid = uuid_el.text.strip()

        # Reference flow UUID — the first exchange that matches referenceToReferenceFlow
        qref = root.find(f'.//{{{pns}}}quantitativeReference')
        ref_flow_id = ''
        if qref is not None:
            rf_el = qref.find(f'{{{pns}}}referenceToReferenceFlow')
            if rf_el is not None and rf_el.text:
                ref_flow_id = rf_el.text.strip()

        flow_uuid = ''
        for exch in root.findall(f'.//{{{pns}}}exchange'):
            if exch.get('dataSetInternalID','') == ref_flow_id:
                ref_el = exch.find(f'{{{pns}}}referenceToFlowDataSet')
                if ref_el is not None:
                    flow_uuid = ref_el.get('refObjectId','').strip()
                break

        # Source UUID — referenceToOriginalEPD (the actual EPD PDF source)
        source_uuid = ''
        for el in root.iter():
            tag = el.tag.split('}')[-1]
            if tag == 'referenceToOriginalEPD':
                source_uuid = el.get('refObjectId','').strip()
                if source_uuid:
                    break
        # Fallback: referenceToExternalDocumentation
        if not source_uuid:
            for el in root.findall(f'.//{{{NS_COMMON}}}referenceToExternalDocumentation'):
                source_uuid = el.get('refObjectId','').strip()
                if source_uuid:
                    break

        return {
            'proc_uuid':   proc_uuid,
            'flow_uuid':   flow_uuid,
            'source_uuid': source_uuid,
        }
    except Exception as e:
        return None

def main():
    ilcd_path = sys.argv[1] if len(sys.argv) > 1 else None
    if not ilcd_path or not os.path.exists(ilcd_path):
        print("Usage: python link_data.py \"C:\\path\\to\\ILCD\"")
        sys.exit(1)

    processes_dir = os.path.join(ilcd_path, 'processes')
    if not os.path.exists(processes_dir):
        print(f"ERROR: processes folder not found at {processes_dir}")
        sys.exit(1)

    print(f"\nConnecting to: {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")

    # Collect process XMLs
    xml_files = []
    for f in os.listdir(processes_dir):
        if f.lower().endswith('.xml'):
            xml_files.append(os.path.join(processes_dir, f))
    print(f"Found {len(xml_files):,} process XML files\n")

    # Parse refs
    print("Step 1: Extracting flow + source references from process XMLs...")
    refs = []
    for path in xml_files:
        r = parse_process_refs(path)
        if r:
            refs.append(r)

    print(f"  Parsed {len(refs):,} process refs")

    # Build lookup: flow_uuid → mass_per_unit, density
    print("\nStep 2: Building flow mass lookup from DB...")
    flow_mass = {}
    for row in conn.execute("SELECT uuid, mass_per_unit, density FROM flow WHERE mass_per_unit > 0 OR density > 0"):
        flow_mass[row[0]] = (row[1], row[2])
    print(f"  {len(flow_mass):,} flows have mass/density data")

    # Build lookup: source_uuid → pdf_uri
    print("\nStep 3: Building PDF URI lookup from DB...")
    source_pdf = {}
    for row in conn.execute("SELECT uuid, pdf_uri FROM epd_source WHERE pdf_uri != '' AND pdf_uri IS NOT NULL"):
        source_pdf[row[0]] = row[1]
    print(f"  {len(source_pdf):,} sources have PDF URI")

    # Update processes
    print("\nStep 4: Updating process records...")
    mass_linked = 0
    pdf_linked  = 0
    source_updated = 0
    batch = []

    for r in refs:
        mass_kg = density = 0.0
        pdf_uri = ''
        source_uuid = r['source_uuid']

        # Get mass from flow
        if r['flow_uuid'] and r['flow_uuid'] in flow_mass:
            mass_kg, density = flow_mass[r['flow_uuid']]

        # Get PDF from source
        if source_uuid and source_uuid in source_pdf:
            pdf_uri = source_pdf[source_uuid]

        batch.append((
            r['flow_uuid'],
            source_uuid,
            mass_kg,
            density,
            pdf_uri,
            r['proc_uuid']
        ))

        if mass_kg > 0: mass_linked += 1
        if pdf_uri:     pdf_linked  += 1
        if source_uuid: source_updated += 1

    # Bulk update
    conn.executemany("""
        UPDATE process SET
            flow_uuid    = ?,
            source_uuid  = ?,
            mass_per_unit = ?,
            density       = ?,
            pdf_uri       = ?
        WHERE uuid = ?
    """, batch)
    conn.commit()

    print(f"  ✓ {source_updated:,} processes updated with source_uuid")
    print(f"  ✓ {mass_linked:,} processes linked with mass_per_unit from flows")
    print(f"  ✓ {pdf_linked:,} processes linked with PDF URI")

    # Sample results
    print("\nSample — processes with mass data:")
    rows = conn.execute("""
        SELECT name_en, declared_unit, mass_per_unit, pdf_uri
        FROM process WHERE mass_per_unit > 0 LIMIT 8
    """).fetchall()
    if rows:
        for r in rows:
            print(f"  {str(r[0])[:45]:<45} | {str(r[1]):<8} | {r[2]} kg | pdf={str(r[3])[:30]}")
    else:
        print("  (none found — flow UUIDs may not overlap with this dataset)")

    print("\nSample — processes with PDF URI:")
    rows2 = conn.execute("""
        SELECT name_en, pdf_uri FROM process
        WHERE pdf_uri != '' AND pdf_uri IS NOT NULL LIMIT 5
    """).fetchall()
    if rows2:
        for r in rows2:
            print(f"  {str(r[0])[:45]:<45} | {r[1]}")
    else:
        print("  (none — sources may use internal URIs only)")

    # Summary
    print(f"\n{'='*55}")
    total_mass = conn.execute("SELECT COUNT(*) FROM process WHERE mass_per_unit > 0").fetchone()[0]
    total_pdf  = conn.execute("SELECT COUNT(*) FROM process WHERE pdf_uri != '' AND pdf_uri IS NOT NULL").fetchone()[0]
    total_mfr  = conn.execute("SELECT COUNT(*) FROM process WHERE manufacturer != '' AND manufacturer IS NOT NULL").fetchone()[0]
    print(f"  Processes with mass_per_unit : {total_mass:,}")
    print(f"  Processes with PDF URI       : {total_pdf:,}")
    print(f"  Processes with manufacturer  : {total_mfr:,}")
    print(f"  Total processes              : {conn.execute('SELECT COUNT(*) FROM process').fetchone()[0]:,}")
    print(f"{'='*55}")
    print("  Done! Restart backend to use updated data.\n")

    conn.close()

if __name__ == '__main__':
    main()