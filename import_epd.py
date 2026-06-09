"""
EPD / ILCD Full Dataset Importer  v1.0
=======================================
Scans all 8 ILCD subfolders and upserts records into lca.db.
Safe to run multiple times — existing records are updated, new ones inserted.

Usage:
    # Import entire ILCD dataset folder
    python import_epd.py "C:\\path\\to\\ILCD"

    # Import a single XML file
    python import_epd.py "C:\\path\\to\\file.xml"

    # Import just one subfolder
    python import_epd.py "C:\\path\\to\\ILCD\\processes"

Folder → Table mapping:
    contacts/       → contact
    sources/        → epd_source
    flows/          → flow
    flowproperties/ → flow_property
    unitgroups/     → unit_group
    lciamethods/    → lcia_method
    processes/      → process + impact + material_content + circularity_signals
    external_docs/  → skipped (PDFs/images, not XML data)
"""

import sqlite3
import os
import sys
import glob
import json
import re
from datetime import datetime
from xml.etree import ElementTree as ET

DB_PATH = r"C:\Users\ajofy\Desktop\LCA\python_basics\lca-lab\lca.db"

# ── XML Namespaces ────────────────────────────────────────────────
NS = {
    'common':  'http://lca.jrc.it/ILCD/Common',
    'process': 'http://lca.jrc.it/ILCD/Process',
    'flow':    'http://lca.jrc.it/ILCD/Flow',
    'fp':      'http://lca.jrc.it/ILCD/FlowProperty',
    'ug':      'http://lca.jrc.it/ILCD/UnitGroup',
    'lcia':    'http://lca.jrc.it/ILCD/LCIAMethod',
    'contact': 'http://lca.jrc.it/ILCD/Contact',
    'source':  'http://lca.jrc.it/ILCD/Source',
    'epd':     'http://www.iai.kit.edu/EPD/2013',
    'epd2':    'http://www.indata.network/EPD/2019',
    'mm':      'http://www.matml.org/',
}

def tx(el, tag, ns_key=None, default=''):
    """Extract text from element, trying with and without namespace."""
    if el is None:
        return default
    if ns_key:
        found = el.find(f"{{{NS[ns_key]}}}{tag}")
        if found is not None and found.text:
            return found.text.strip()
    found = el.find(tag)
    if found is not None and found.text:
        return found.text.strip()
    return default

def tx_lang(el, tag, lang='en', ns_key=None, fallback_lang='de'):
    """Find element by tag + xml:lang attribute."""
    if el is None:
        return ''
    xml_lang = '{http://www.w3.org/XML/1998/namespace}lang'
    search_tag = f"{{{NS[ns_key]}}}{tag}" if ns_key else tag
    results = el.findall(f'.//{search_tag}')
    en_val, de_val, any_val = '', '', ''
    for r in results:
        txt = (r.text or '').strip()
        if not txt:
            continue
        l = r.get(xml_lang, '')
        if l == lang:
            en_val = txt
        elif l == fallback_lang:
            de_val = txt
        elif not any_val:
            any_val = txt
    return en_val or de_val or any_val

def attr(el, name, default=''):
    if el is None:
        return default
    return el.get(name, default)

def now():
    return datetime.now().isoformat()

def get_root_tag(path):
    """Read just the root element tag without parsing the whole file."""
    try:
        for event, elem in ET.iterparse(path, events=['start']):
            return elem.tag
    except Exception:
        return ''

def upsert(conn, table, data: dict, pk='uuid'):
    """Insert or replace record. Returns 'inserted' or 'updated'."""
    existing = conn.execute(
        f"SELECT {pk} FROM {table} WHERE {pk}=?", (data[pk],)
    ).fetchone()
    cols = list(data.keys())
    vals = list(data.values())
    if existing:
        sets = ', '.join(f"{c}=?" for c in cols if c != pk)
        upd_vals = [data[c] for c in cols if c != pk] + [data[pk]]
        conn.execute(f"UPDATE {table} SET {sets} WHERE {pk}=?", upd_vals)
        return 'updated'
    else:
        phs = ', '.join('?' for _ in cols)
        conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({phs})", vals)
        return 'inserted'

# ══════════════════════════════════════════════════════════════════
# PARSERS — one per file type
# ══════════════════════════════════════════════════════════════════

def parse_contact(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        ns   = NS['contact']
        info = root.find(f'{{{ns}}}contactInformation/{{{ns}}}dataSetInformation')
        adm  = root.find(f'{{{ns}}}administrativeInformation/{{{ns}}}publicationAndOwnership')
        if info is None:
            info = root.find('.//{http://lca.jrc.it/ILCD/Contact}dataSetInformation')
        uuid = tx(info, 'UUID', 'common') or tx(root, './/{http://lca.jrc.it/ILCD/Common}UUID')
        if not uuid:
            return None
        def tns(tag): return info.find(f'{{{NS["common"]}}}{tag}') if info is not None else None
        short = tx_lang(info, 'shortName', ns_key='common') or ''
        full  = tx_lang(info, 'name',      ns_key='common') or short
        def direct(tag):
            if info is None: return ''
            el = info.find(f'{{{ns}}}{tag}')
            if el is None: el = info.find(tag)
            return (el.text or '').strip() if el is not None else ''
        return {
            'uuid':       uuid,
            'short_name': short,
            'full_name':  full,
            'address':    direct('contactAddress'),
            'telephone':  direct('telephone'),
            'telefax':    direct('telefax'),
            'email':      direct('email'),
            'website':    direct('WWWAddress'),
            'timestamp':  '',
            'version':    tx(adm, 'dataSetVersion', 'common') if adm is not None else '',
        }
    except Exception as e:
        return None

def parse_source(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        ns   = NS['source']
        info = root.find(f'{{{ns}}}sourceInformation/{{{ns}}}dataSetInformation')
        adm  = root.find(f'{{{ns}}}administrativeInformation/{{{ns}}}publicationAndOwnership')
        if info is None:
            return None
        uuid = tx(info, 'UUID', 'common')
        if not uuid:
            return None
        short = tx_lang(info, 'shortName', ns_key='common') or ''
        # PDF URI
        pdf_el = info.find(f'{{{ns}}}referenceToDigitalFile')
        if pdf_el is None:
            pdf_el = info.find('referenceToDigitalFile')
        pdf_uri = attr(pdf_el, 'uri') if pdf_el is not None else ''
        return {
            'uuid':       uuid,
            'short_name': short,
            'pdf_uri':    pdf_uri,
            'description':'',
            'timestamp':  '',
            'version':    tx(adm, 'dataSetVersion', 'common') if adm is not None else '',
        }
    except Exception:
        return None

def parse_flow(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        ns   = NS['flow']
        info = root.find(f'{{{ns}}}flowInformation/{{{ns}}}dataSetInformation')
        if info is None:
            return None
        uuid = tx(info, 'UUID', 'common')
        if not uuid:
            return None
        name_en = tx_lang(info, 'baseName', ns_key='flow') or ''
        name_de = tx_lang(info, 'baseName', lang='de', ns_key='flow') or ''
        # Categories
        cat_l0 = cat_l1 = cat_l2 = ''
        for cls in info.findall(f'.//{{{NS["common"]}}}class'):
            lvl = cls.get('level', '')
            txt = (cls.text or '').strip()
            if lvl == '0': cat_l0 = txt
            elif lvl == '1': cat_l1 = txt
            elif lvl == '2': cat_l2 = txt
        # Mass / density from MatML
        mass = density = 0.0
        for pd in root.findall(f'.//{{{NS["mm"]}}}PropertyData'):
            prop = pd.get('property', '')
            data_el = pd.find(f'{{{NS["mm"]}}}Data')
            val = float(data_el.text or 0) if data_el is not None else 0.0
            # pr2 = mass, pr4 = density (common OEKOBAUDAT convention)
            if prop in ('pr2', 'p2') or 'mass' in prop.lower():
                mass = val
            elif prop in ('pr4', 'p4') or 'density' in prop.lower():
                density = val
        # Flow type
        flow_type_el = root.find(f'.//{{{ns}}}typeOfDataSet')
        flow_type = (flow_type_el.text or '').strip() if flow_type_el is not None else ''
        # Unit group ref
        ug_el = root.find(f'.//{{{ns}}}referenceToReferenceFlowProperty')
        ug_uuid = attr(ug_el, 'refObjectId') if ug_el is not None else ''
        return {
            'uuid':            uuid,
            'name_en':         name_en,
            'name_de':         name_de,
            'category_l0':     cat_l0,
            'category_l1':     cat_l1,
            'category_l2':     cat_l2,
            'flow_type':       flow_type,
            'cas_number':      '',
            'mass_per_unit':   mass,
            'density':         density,
            'unit':            '',
            'unit_group_uuid': ug_uuid,
            'timestamp':       '',
            'version':         '',
        }
    except Exception:
        return None

def parse_flow_property(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        ns   = NS['fp']
        info = root.find(f'{{{ns}}}flowPropertiesInformation/{{{ns}}}dataSetInformation')
        if info is None:
            return None
        uuid = tx(info, 'UUID', 'common')
        if not uuid:
            return None
        name_en = tx_lang(info, 'name', ns_key='common') or ''
        name_de = tx_lang(info, 'name', lang='de', ns_key='common') or ''
        cat = ''
        cls = info.find(f'.//{{{NS["common"]}}}class[@level="0"]')
        if cls is not None: cat = (cls.text or '').strip()
        ug_el = root.find(f'.//{{{ns}}}referenceToReferenceUnitGroup')
        ug_uuid = attr(ug_el, 'refObjectId') if ug_el is not None else ''
        return {
            'uuid':            uuid,
            'name_en':         name_en,
            'name_de':         name_de,
            'category':        cat,
            'unit_group_uuid': ug_uuid,
            'timestamp':       '',
            'version':         '',
        }
    except Exception:
        return None

def parse_unit_group(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        ns   = NS['ug']
        info = root.find(f'{{{ns}}}unitGroupInformation/{{{ns}}}dataSetInformation')
        if info is None:
            return None
        uuid = tx(info, 'UUID', 'common')
        if not uuid:
            return None
        name_en = tx_lang(info, 'name', ns_key='common') or ''
        name_de = tx_lang(info, 'name', lang='de', ns_key='common') or ''
        cat = ''
        cls = info.find(f'.//{{{NS["common"]}}}class[@level="0"]')
        if cls is not None: cat = (cls.text or '').strip()
        # Reference unit index
        ref_el = root.find(f'.//{{{ns}}}referenceToReferenceUnit')
        ref_idx = (ref_el.text or '0').strip() if ref_el is not None else '0'
        # All units
        units = []
        ref_unit_name = ''
        for u in root.findall(f'.//{{{ns}}}unit'):
            uid  = u.get('dataSetInternalID', '')
            uname_el = u.find(f'{{{ns}}}name')
            uname = (uname_el.text or '').strip() if uname_el is not None else ''
            factor_el = u.find(f'{{{ns}}}meanValue')
            factor = float(factor_el.text or 1) if factor_el is not None else 1.0
            units.append({'id': uid, 'name': uname, 'factor': factor})
            if uid == ref_idx:
                ref_unit_name = uname
        return {
            'uuid':           uuid,
            'name_en':        name_en,
            'name_de':        name_de,
            'category':       cat,
            'reference_unit': ref_unit_name,
            'units_json':     json.dumps(units),
            'timestamp':      '',
            'version':        '',
        }
    except Exception:
        return None

def parse_lcia_method(path):
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        ns   = NS['lcia']
        info = root.find(f'{{{ns}}}LCIAMethodInformation/{{{ns}}}dataSetInformation')
        if info is None:
            return None
        uuid = tx(info, 'UUID', 'common')
        if not uuid:
            return None
        name_en = tx_lang(info, 'name', ns_key='common') or ''
        name_de = tx_lang(info, 'name', lang='de', ns_key='common') or ''
        # Derive indicator code from name
        code = ''
        for known in ['GWP','ODP','AP','EP','POCP','ADPE','ADPF','PENRT','PERT','HWD','NHWD','RSWD','WDP']:
            if known.lower() in name_en.lower():
                code = known
                break
        cat = ''
        cls = info.find(f'.//{{{NS["common"]}}}class[@level="2"]')
        if cls is not None: cat = (cls.text or '').strip()
        return {
            'uuid':           uuid,
            'name_en':        name_en,
            'name_de':        name_de,
            'indicator_code': code,
            'unit':           '',
            'category':       cat,
            'methodology':    '',
            'timestamp':      '',
            'version':        '',
        }
    except Exception:
        return None

# ── Process parser (the main one — reuses existing logic) ─────────
MODULES = ['A1','A2','A3','A1-A3','A4','A5',
           'B1','B2','B3','B4','B5','B6','B7',
           'C1','C2','C3','C4','D',
           'A1-A3+C4','A4-A5','B1-B7','C1-C4']

def parse_process(path):
    """Parse a process/EPD XML. Returns dict with keys:
       process, impacts, materials, circularity"""
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        pns  = NS['process']

        # ── Basic info ────────────────────────────────────────────
        info = root.find(f'{{{pns}}}processInformation/{{{pns}}}dataSetInformation')
        if info is None:
            return None
        uuid = tx(info, 'UUID', 'common')
        if not uuid:
            return None

        name_en = tx_lang(info, 'baseName', ns_key='process') or ''
        name_de = tx_lang(info, 'baseName', lang='de', ns_key='process') or name_en
        general_comment = tx_lang(info, 'generalComment', ns_key='common') or ''

        # Categories
        cat_l0 = cat_l1 = cat_l2 = ''
        for cls in info.findall(f'.//{{{NS["common"]}}}class'):
            lvl = cls.get('level','')
            txt = (cls.text or '').strip()
            if lvl == '0': cat_l0 = txt
            elif lvl == '1': cat_l1 = txt
            elif lvl == '2': cat_l2 = txt

        # Quantitative reference (declared unit)
        qref = root.find(f'.//{{{pns}}}quantitativeReference')
        ref_flow_el = qref.find(f'{{{pns}}}referenceToReferenceFlow') if qref else None
        ref_flow_id = ref_flow_el.text.strip() if ref_flow_el is not None and ref_flow_el.text else ''

        declared_unit = ''
        ref_qty       = 1.0
        for exch in root.findall(f'.//{{{pns}}}exchange'):
            if exch.get('dataSetInternalID','') == ref_flow_id:
                amt_el = exch.find(f'{{{pns}}}meanAmount')
                if amt_el is not None and amt_el.text:
                    try: ref_qty = float(amt_el.text)
                    except: pass
                unit_el = exch.find(f'.//{{{pns}}}referenceToFlowDataSet')
                if unit_el is not None:
                    for sd in unit_el.findall(f'{{{NS["common"]}}}shortDescription'):
                        txt = (sd.text or '').strip()
                        if txt and len(txt) < 30:
                            declared_unit = txt
                            break

        # EPD reference unit from epd namespace
        for el in root.iter():
            tag = el.tag.split('}')[-1] if '}' in el.tag else el.tag
            if tag == 'referenceFlowUnit' and (not declared_unit):
                declared_unit = (el.text or '').strip()

        # Time info
        time_el    = root.find(f'.//{{{pns}}}time')
        valid_from = valid_until = ref_year = ''
        if time_el is not None:
            for el in time_el:
                tag = el.tag.split('}')[-1]
                txt = (el.text or '').strip()
                if 'StartOfValidity' in tag or 'validFrom' in tag: valid_from = txt
                elif 'EndOfValidity' in tag or 'validUntil' in tag: valid_until = txt
                elif 'referenceYear' in tag or 'ReferenceYear' in tag: ref_year = txt

        # Geography
        geo_el   = root.find(f'.//{{{pns}}}locationOfOperationSupplyOrProduction')
        location = attr(geo_el, 'location') if geo_el is not None else ''

        # Manufacturer / contact ref
        contact_uuid = ''
        for ref_el in root.findall(f'.//{{{NS["common"]}}}referenceToOwnershipOfDataSet'):
            contact_uuid = attr(ref_el, 'refObjectId')
            break
        if not contact_uuid:
            for ref_el in root.findall(f'.//{{{NS["common"]}}}referenceToCommissioner'):
                contact_uuid = attr(ref_el, 'refObjectId')
                break

        # Manufacturer name from contact shortDescription
        manufacturer = ''
        for ref_el in root.findall(f'.//{{{NS["common"]}}}referenceToOwnershipOfDataSet'):
            for sd in ref_el.findall(f'{{{NS["common"]}}}shortDescription'):
                manufacturer = (sd.text or '').strip()
                break
        if not manufacturer:
            for ref_el in root.findall(f'.//{{{NS["common"]}}}referenceToDataSetFormat'):
                pass
            for el in root.iter():
                tag = el.tag.split('}')[-1]
                if tag in ('publisher','commissioner','manufacturer'):
                    manufacturer = (el.text or '').strip()
                    if manufacturer: break

        # Source / PDF reference
        source_uuid = ''
        for ref_el in root.findall(f'.//{{{NS["common"]}}}referenceToExternalDocumentation'):
            source_uuid = attr(ref_el, 'refObjectId')
            break

        # Standard
        standard = ''
        for el in root.iter():
            tag = el.tag.split('}')[-1]
            if tag in ('nomenclature','referenceToTechnicalSpecification','complianceSystem'):
                for sd in el.findall(f'{{{NS["common"]}}}shortDescription'):
                    txt = (sd.text or '').strip()
                    if '15804' in txt or 'ISO' in txt or 'EN' in txt:
                        standard = txt; break
            if standard: break

        # EPD version
        version = ''
        for el in root.iter():
            if 'epd-version' in el.tag or 'epdVersion' in el.tag:
                version = (el.text or el.get('epd-version','') or el.get('epdVersion','')).strip()
                if version: break
        pub_el = root.find(f'.//{{{NS["common"]}}}dataSetVersion')
        if not version and pub_el is not None:
            version = (pub_el.text or '').strip()

        proc = {
            'uuid':           uuid,
            'name_en':        name_en,
            'name_de':        name_de,
            'category_l0':    cat_l0,
            'category_l1':    cat_l1,
            'category_l2':    cat_l2,
            'declared_unit':  declared_unit or '1 piece',
            'ref_flow_qty':   ref_qty,
            'location':       location,
            'manufacturer':   manufacturer,
            'standard':       standard,
            'reference_year': ref_year,
            'valid_from':     valid_from,
            'valid_until':    valid_until,
            'contact_uuid':   contact_uuid,
            'source_uuid':    source_uuid,
            'pdf_uri':        '',
            'mass_per_unit':  0.0,
            'density':        0.0,
            'version':        version,
            'description':    general_comment[:500] if general_comment else '',
        }

        # ── LCI / LCIA Results ────────────────────────────────────
        impacts = []
        for result in root.findall(f'.//{{{pns}}}LCIAResult') + \
                       root.findall(f'.//{{{pns}}}exchange'):
            is_lcia = 'LCIAResult' in result.tag
            ref_el  = result.find(f'{{{pns}}}referenceToLCIAMethodDataSet') or \
                      result.find(f'{{{pns}}}referenceToFlowDataSet')
            if ref_el is None: continue
            ind_name = ''
            for sd in ref_el.findall(f'{{{NS["common"]}}}shortDescription'):
                ind_name = (sd.text or '').strip()
                if ind_name: break
            if not ind_name: continue
            # Map name → code
            ind_code = ind_name
            for code in ['GWP-total','GWP-fossil','GWP-biogenic','GWP-luluc',
                         'ODP','AP','EP-freshwater','EP-marine','EP-terrestrial',
                         'POCP','ADPE','ADPF','WDP',
                         'PENRT','PERT','PENET','PERM','PERE','PENRE','PENRM',
                         'HWD','NHWD','RSWD','CRU','MFR','MER','EEE','EET']:
                if code.lower() in ind_name.lower():
                    ind_code = code; break
            data_type = 'LCIA' if is_lcia else 'LCI'
            # Collect per-module values from EPD extensions
            found_modules = False
            for el in result:
                tag = el.tag.split('}')[-1]
                if tag == 'amount':
                    mod = el.get(f'{{{NS["epd"]}}}module') or el.get(f'{{{NS["epd2"]}}}module') or ''
                    if not mod:
                        # try any module attribute
                        for k,v in el.attrib.items():
                            if 'module' in k.lower(): mod=v; break
                    if mod:
                        try:
                            val = float(el.text or 0)
                            impacts.append({
                                'process_uuid':   uuid,
                                'indicator_code': ind_code,
                                'indicator_name': ind_name,
                                'unit':           '',
                                'module':         mod,
                                'value':          val,
                                'data_type':      data_type,
                            })
                            found_modules = True
                        except: pass
            if not found_modules:
                val_el = result.find(f'{{{pns}}}meanAmount') or result.find(f'{{{pns}}}meanValue')
                if val_el is not None and val_el.text:
                    try:
                        impacts.append({
                            'process_uuid':   uuid,
                            'indicator_code': ind_code,
                            'indicator_name': ind_name,
                            'unit':           '',
                            'module':         'A1-A3',
                            'value':          float(val_el.text),
                            'data_type':      data_type,
                        })
                    except: pass

        # ── Material content ──────────────────────────────────────
        materials = []
        for el in root.iter():
            tag = el.tag.split('}')[-1]
            if tag in ('material', 'Material'):
                name_el   = el.find('.//{http://www.matml.org/}Name') or el.find('Name')
                mat_name  = (name_el.text or '').strip() if name_el is not None else ''
                if not mat_name: continue
                wt = 0.0
                for pd in el.findall('.//{http://www.matml.org/}PropertyData'):
                    for d in pd.findall('.//{http://www.matml.org/}Data'):
                        try: wt = float(d.text or 0); break
                        except: pass
                is_recycled = any(kw in mat_name.lower() for kw in
                                  ['recycl','rezyklat','sekundär','secondary'])
                materials.append({
                    'process_uuid':  uuid,
                    'material_name': mat_name,
                    'weight_perc':   wt,
                    'is_recycled':   1 if is_recycled else 0,
                    'cas_number':    '',
                    'notes':         '',
                })

        # ── Circularity signals ───────────────────────────────────
        circularity = []
        for el in root.iter():
            tag = el.tag.split('}')[-1]
            if tag in ('recyclableContent','recycledContent','renewableContent',
                       'wasteToEnergy','reuseContent'):
                val_el = el.find('.//{*}amount') or el
                try:
                    val = float(val_el.text or 0)
                    mod_attr = val_el.get(f'{{{NS["epd"]}}}module','A1-A3')
                    circularity.append({
                        'process_uuid': uuid,
                        'signal_type':  tag,
                        'module':       mod_attr,
                        'value':        val,
                        'unit':         '%',
                    })
                except: pass

        return {
            'process':     proc,
            'impacts':     impacts,
            'materials':   materials,
            'circularity': circularity,
        }
    except Exception as e:
        return None

# ══════════════════════════════════════════════════════════════════
# ROUTER — detect file type and dispatch to correct parser
# ══════════════════════════════════════════════════════════════════

ROOT_TAG_MAP = {
    'contactDataSet':      ('contact',       parse_contact),
    'sourceDataSet':       ('epd_source',    parse_source),
    'flowDataSet':         ('flow',          parse_flow),
    'flowPropertyDataSet': ('flow_property', parse_flow_property),
    'unitGroupDataSet':    ('unit_group',    parse_unit_group),
    'LCIAMethodDataSet':   ('lcia_method',  parse_lcia_method),
    'processDataSet':      ('process',       parse_process),
}

def route_file(path):
    """Return (table_name, parsed_data) or None."""
    root_tag = get_root_tag(path)
    if not root_tag:
        return None
    tag_local = root_tag.split('}')[-1] if '}' in root_tag else root_tag
    entry = ROOT_TAG_MAP.get(tag_local)
    if not entry:
        return None
    table, parser = entry
    data = parser(path)
    if not data:
        return None
    return table, data

def save_record(conn, table, data):
    """Save parsed record. Handles process specially (multi-table)."""
    if table != 'process':
        return upsert(conn, table, data)
    # Process: save to process + impact + material_content + circularity_signals
    proc = data['process']
    # Only save columns that exist in the process table
    cur_cols = {r[1] for r in conn.execute("PRAGMA table_info(process)").fetchall()}
    proc_filtered = {k: v for k, v in proc.items() if k in cur_cols}
    res = upsert(conn, 'process', proc_filtered)
    uuid = proc['uuid']
    # Replace impacts
    if data['impacts']:
        conn.execute("DELETE FROM impact WHERE process_uuid=?", (uuid,))
        for imp in data['impacts']:
            imp_filtered = {k: v for k, v in imp.items()
                           if k in {'process_uuid','indicator_code','indicator_name','unit','module','value','data_type'}}
            conn.execute("""
                INSERT INTO impact (process_uuid,indicator_code,indicator_name,unit,module,value,data_type)
                VALUES (:process_uuid,:indicator_code,:indicator_name,:unit,:module,:value,:data_type)
            """, imp_filtered)
    # Replace materials
    if data['materials']:
        conn.execute("DELETE FROM material_content WHERE process_uuid=?", (uuid,))
        for m in data['materials']:
            conn.execute("""
                INSERT OR IGNORE INTO material_content
                (process_uuid,material_name,weight_perc,is_recycled,cas_number,notes)
                VALUES (:process_uuid,:material_name,:weight_perc,:is_recycled,:cas_number,:notes)
            """, m)
    # Replace circularity
    if data['circularity']:
        conn.execute("DELETE FROM circularity_signals WHERE process_uuid=?", (uuid,))
        for c in data['circularity']:
            conn.execute("""
                INSERT OR IGNORE INTO circularity_signals
                (process_uuid,signal_type,module,value,unit)
                VALUES (:process_uuid,:signal_type,:module,:value,:unit)
            """, c)
    return res

# ══════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════

def collect_xml_files(input_path):
    """Collect all XML files from input path (file, folder, or ILCD root)."""
    input_path = os.path.abspath(input_path)
    if os.path.isfile(input_path):
        return [input_path]
    # Collect all XMLs recursively, skip external_docs
    xml_files = []
    for root_dir, dirs, files in os.walk(input_path):
        # Skip external_docs folder — contains PDFs/images not XML data
        dirs[:] = [d for d in dirs if d.lower() not in ('external_docs','.git')]
        for f in files:
            if f.lower().endswith('.xml'):
                xml_files.append(os.path.join(root_dir, f))
    return xml_files

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        print("Usage: python import_epd.py <path_to_ILCD_folder_or_xml_file>")
        sys.exit(1)

    input_path = sys.argv[1]
    if not os.path.exists(input_path):
        print(f"ERROR: Path not found: {input_path}")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"  EPD / ILCD Importer v1.0")
    print(f"{'='*60}")
    print(f"  Input:    {input_path}")
    print(f"  Database: {DB_PATH}")
    print(f"{'='*60}\n")

    # Connect
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    # Collect files
    xml_files = collect_xml_files(input_path)
    total = len(xml_files)
    print(f"Found {total:,} XML files to process...\n")

    if total == 0:
        print("No XML files found. Check the path.")
        sys.exit(1)

    # Track stats per table
    stats = {t: {'inserted': 0, 'updated': 0, 'skipped': 0, 'errors': 0}
             for t in ['contact','epd_source','flow','flow_property',
                        'unit_group','lcia_method','process']}
    stats['unknown'] = {'skipped': 0}

    batch_size = 200
    processed  = 0
    start_time = datetime.now()

    for i, path in enumerate(xml_files):
        try:
            result = route_file(path)
            if result is None:
                stats['unknown']['skipped'] += 1
            else:
                table, data = result
                action = save_record(conn, table, data)
                stats[table][action] += 1
        except Exception as e:
            tbl = 'unknown'
            try:
                rt = get_root_tag(path)
                tag_local = rt.split('}')[-1] if '}' in rt else rt
                entry = ROOT_TAG_MAP.get(tag_local)
                if entry: tbl = entry[0]
            except: pass
            if tbl in stats: stats[tbl]['errors'] += 1
            else: stats['unknown']['skipped'] += 1

        processed += 1

        # Batch commit
        if processed % batch_size == 0:
            conn.commit()
            elapsed = (datetime.now() - start_time).seconds
            pct = processed / total * 100
            rate = processed / max(elapsed, 1)
            remaining = int((total - processed) / max(rate, 1))
            print(f"  [{pct:5.1f}%] {processed:>6}/{total} files"
                  f"  |  {rate:.0f} files/sec"
                  f"  |  ~{remaining}s remaining")

    conn.commit()

    elapsed = (datetime.now() - start_time).total_seconds()

    # ── Summary ───────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"  Import Complete  ({elapsed:.1f}s)")
    print(f"{'='*60}")
    print(f"  {'Table':<20} {'Inserted':>10} {'Updated':>10} {'Errors':>8}")
    print(f"  {'-'*50}")
    for table, s in stats.items():
        if table == 'unknown': continue
        ins = s.get('inserted', 0)
        upd = s.get('updated', 0)
        err = s.get('errors', 0)
        if ins + upd + err > 0:
            print(f"  {table:<20} {ins:>10,} {upd:>10,} {err:>8,}")

    print(f"\n  Skipped (unknown type): {stats['unknown']['skipped']:,}")
    print(f"\n  DB table counts after import:")
    for table in ['process','contact','epd_source','flow','flow_property',
                  'unit_group','lcia_method','impact']:
        try:
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"    {table:<25} {count:>10,} rows")
        except:
            print(f"    {table:<25}  (table not found — run migrate5.py first)")

    # ── Auto-link flow mass data to processes ─────────────────────
    print("\n  Linking flow mass data to processes...")
    linked = conn.execute("""
        UPDATE process SET
            mass_per_unit = (
                SELECT f.mass_per_unit FROM flow f
                WHERE f.uuid = process.uuid AND f.mass_per_unit > 0
                LIMIT 1
            ),
            density = (
                SELECT f.density FROM flow f
                WHERE f.uuid = process.uuid AND f.density > 0
                LIMIT 1
            )
        WHERE EXISTS (
            SELECT 1 FROM flow f
            WHERE f.uuid = process.uuid AND f.mass_per_unit > 0
        )
    """).rowcount
    conn.commit()
    print(f"  Linked mass data to {linked:,} processes")

    print(f"\n{'='*60}")
    print("  Done! Restart the backend server to use new data.")
    print(f"{'='*60}\n")

    conn.close()

if __name__ == '__main__':
    main()
