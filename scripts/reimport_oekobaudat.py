#!/usr/bin/env python3
"""
reimport_oekobaudat.py - refill process metadata from the public OEKOBAUDAT API
================================================================================

What it does
------------
Reads every row of the Supabase ``process`` table (uuid = OEKOBAUDAT process
UUID), downloads the matching ILCD+EPD process dataset from the public
soda4LCA REST API of OEKOBAUDAT, follows the reference flow to its flow
dataset (and the flow's flow properties / unit groups), and fills these
columns on the EXISTING rows:

    declared_unit    text     "1 m2", "1 kg", "1 m3", "1000 kg", "1 piece" ...
    mass_per_unit    numeric  kg per declared unit
    valid_until      text     "2027"
    en15804_version  text     'A1' | 'A2'
    epd_type         text     "specific dataset", "average dataset", ...
    publisher        text     EPD programme operator / publisher
    registration_no  text     EPD registration number

It never inserts process rows, never touches the ``impact`` table, and never
writes an empty value: a column is only sent when a non-empty value was found
AND it differs from what is stored. Re-running is therefore idempotent
(a second --apply run sends nothing).

At the end it reports how many Supabase rows could not be found in OEKOBAUDAT,
and how many OEKOBAUDAT processes (from the public listing) are not in
Supabase.

!! Run the SQL migration that adds en15804_version, epd_type, publisher and
!! registration_no to public.process BEFORE using --apply. A dry run works
!! without them (the script falls back to reading the old columns only).

Setup
-----
    pip install requests

    # PowerShell
    $env:SUPABASE_URL = "https://asyksyuayiybxjqdplpo.supabase.co"   # optional, this is the default
    $env:SUPABASE_SERVICE_ROLE_KEY = "<service role key>"            # required for --apply
    # bash
    export SUPABASE_SERVICE_ROLE_KEY="<service role key>"

For a dry run, a read-only key in SUPABASE_ANON_KEY is enough (used only when
SUPABASE_SERVICE_ROLE_KEY is not set). Keys are never hard-coded here.

Usage
-----
    python scripts/reimport_oekobaudat.py                       # dry run, all rows
    python scripts/reimport_oekobaudat.py --limit 20            # dry run, first 20 rows
    python scripts/reimport_oekobaudat.py --uuid 004f3f4e-5bb8-4d9e-a104-6999a9e8ad5b
    python scripts/reimport_oekobaudat.py --only-missing        # skip rows already complete
    python scripts/reimport_oekobaudat.py --apply               # really write to Supabase
    python scripts/reimport_oekobaudat.py --apply --use-latest  # use newest dataset versions

Downloaded XML is cached in <temp>/oekobaudat_cache (change with --cache-dir),
so an interrupted run can simply be restarted; with --apply, updates are
flushed to Supabase every --batch-size rows, so finished work is kept.

OEKOBAUDAT API endpoints used (base https://oekobaudat.de/OEKOBAU.DAT/resource/)
----------------------------------------------------------------------------
    processes?format=json&pageSize=500&startIndex=N   listing (for the "not in Supabase" count)
    processes/{uuid}?format=xml&version={v}           process dataset (version stored in Supabase)
    processes/{uuid}?format=xml                       ... fallback / --use-latest: newest version
    flows/{uuid}?format=xml[&version={v}]             reference flow (version as referenced, else newest)
    flowproperties/{uuid}?format=xml                  flow property -> its unit group (cached)
    unitgroups/{uuid}?format=xml                      unit group -> reference unit name (cached)
No data stock is needed: the node-level /resource/processes/{uuid} endpoint
serves every public process, including some that are not in the listing.

Extraction rules
----------------
declared_unit   Reference exchange (quantitativeReference/referenceToReferenceFlow
                -> exchange with that dataSetInternalID): meanAmount (fallback
                resultingAmount) + reference unit of the flow's reference flow
                property (flow property -> unit group -> referenceToReferenceUnit).
                Unit names normalised: m^2/m²/qm -> m2, m^3/m³ -> m3,
                Item(s)/pcs/Stück -> piece.
mass_per_unit   In this order, first hit wins (all in kg per declared unit):
                1. reference flow property is a mass (unit group ref unit kg/t/g):
                   amount * unit factor.
                2. the flow has another flow property that is the product mass
                   (unit group in kg AND ILCD Mass property or named
                   Mass/Masse/Weight/Gewicht; "biogenic carbon content"
                   properties are also in kg and are ignored):
                   amount * mass.meanValue / reference.meanValue.
                3. MatML material properties of the flow (EPD format extension),
                   chosen by the declared unit:
                     m3    -> gross density | bulk density           (kg/m3)
                     m2    -> grammage, else gross density * layer thickness
                     m     -> linear density                         (kg/m)
                     piece -> weight per piece                       (kg)
                   multiplied by the amount.
                "conversion factor to 1 kg" is NOT used: in OEKOBAUDAT it is
                filled inconsistently (sometimes kg/unit, sometimes unit/kg).
                If nothing applies (e.g. energy, kWh), the column is left alone.
valid_until     processInformation/time/common:dataSetValidUntil (4-digit year).
en15804_version 1. complianceDeclarations/referenceToComplianceSystem:
                   source c0016b33-8cf7-415c-ac6e-deba0d21440d ("EN 15804+A2",
                   "EN 15804+A2 (EF 3.0)") or d4aa3ec7-b1d7-4a4a-a6cb-37af88dcc902
                   ("EN 15804+A2 (EF 3.1)") -> A2;
                   source b00f9ec0-7874-11e3-981f-0800200c9a66 ("DIN EN 15804",
                   "EN 15804", "EN 15804+A1" = EN 15804:2012+A1:2013) -> A1.
                   Unknown sources: name contains "+A2"/"A2" -> A2, otherwise a
                   name containing "15804" -> A1.
                2. If no (or contradicting) compliance declarations: the LCIA
                   indicator set. EF 3.x / A2 indicators (GWP-total, GWP-fossil,
                   EP-freshwater/marine/terrestrial, AP accumulated exceedance,
                   WDP, "Climate change", ...) -> A2; the A1 CML set (GWP, EP,
                   AP, ADPE, ADPF method UUIDs / names without the A2 splits) -> A1.
                3. Otherwise null (not written).
                Disagreement between 1. and 2. is counted and printed.
epd_type        modellingAndValidation/LCIMethodAndAllocation/common:other/epd:subType.
publisher       administrativeInformation/publicationAndOwnership/common:other/
                epd2:referenceToPublisher shortDescription (en, else de, else any);
                fallback: common:referenceToRegistrationAuthority shortDescription.
                (For generic datasets the publisher is BBSR, for EPDs it is the
                programme operator such as IBU.)
registration_no publicationAndOwnership/common:registrationNumber.

Writes
------
PATCH /rest/v1/process?uuid=in.(...) with only the changed columns. Rows with an
identical payload are grouped into one request (up to 100 uuids). A PATCH can
only update rows that exist and only the columns in the body, so it can neither
insert rows nor wipe other columns (an upsert could hit NOT NULL constraints
on the insert path, or set missing columns to defaults).
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter

try:
    import requests
except ImportError:  # pragma: no cover
    sys.exit("This script needs the 'requests' package:  pip install requests")

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
OBD_BASE = "https://oekobaudat.de/OEKOBAU.DAT/resource/"
DEFAULT_SUPABASE_URL = "https://asyksyuayiybxjqdplpo.supabase.co"

NS = {
    "common": "http://lca.jrc.it/ILCD/Common",
    "process": "http://lca.jrc.it/ILCD/Process",
    "flow": "http://lca.jrc.it/ILCD/Flow",
    "fp": "http://lca.jrc.it/ILCD/FlowProperty",
    "ug": "http://lca.jrc.it/ILCD/UnitGroup",
    "epd": "http://www.iai.kit.edu/EPD/2013",
    "epd2": "http://www.indata.network/EPD/2019",
    "mm": "http://www.matml.org/",
}
C = "{%s}" % NS["common"]
P = "{%s}" % NS["process"]
F = "{%s}" % NS["flow"]
FP = "{%s}" % NS["fp"]
UG = "{%s}" % NS["ug"]
MM = "{%s}" % NS["mm"]
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

FIELDS = ["declared_unit", "mass_per_unit", "valid_until", "en15804_version",
          "epd_type", "publisher", "registration_no"]
NEW_COLUMNS = ["en15804_version", "epd_type", "publisher", "registration_no"]

# Compliance system source datasets in OEKOBAUDAT
COMPLIANCE_A2 = {"c0016b33-8cf7-415c-ac6e-deba0d21440d",   # EN 15804+A2 (EF 3.0)
                 "d4aa3ec7-b1d7-4a4a-a6cb-37af88dcc902"}   # EN 15804+A2 (EF 3.1)
COMPLIANCE_A1 = {"b00f9ec0-7874-11e3-981f-0800200c9a66"}   # (DIN) EN 15804(+A1)

# LCIA method datasets that only occur in one of the two indicator sets
LCIA_A2_UUIDS = {
    "6a37f984-a4b3-458a-a20a-64418c145fa2",  # GWP-total (EF 3.0)
    "5f635281-343e-44fb-83df-1971b155e6b6",  # GWP-fossil
    "2356e1ab-0185-4db5-86e5-16de51c7485c",  # GWP-biogenic
    "4331bbdb-978a-490d-8707-eeb047f01a55",  # GWP-luluc
    "a7ea142a-9749-11ed-a8fc-0242ac120002",  # Climate change (EF 3.1)
    "b5c611c6-def3-11e6-bf01-fe55135034f3",  # AP, accumulated exceedance
    "b53ec18f-7377-4ad3-86eb-cc3f4f276b2b",  # EP-freshwater
    "b5c619fa-def3-11e6-bf01-fe55135034f3",  # EP-marine
    "b5c614d2-def3-11e6-bf01-fe55135034f3",  # EP-terrestrial
    "b2ad66ce-c78d-11e6-9d9d-cec0c932ce01",  # WDP
}
LCIA_A1_UUIDS = {
    "77e416eb-a363-4258-a04e-171d843a6460",  # GWP
    "b4274add-93b7-4905-a5e4-2e878c4e4216",  # AP
    "f58827d0-b407-4ec6-be75-8b69efb98a0f",  # EP
    "f7c73bb9-ab1a-4249-9c6d-379a0de6f67e",  # ADPE
    "804ebcdf-309d-4098-8ed8-fdaf2f389981",  # ADPF
}
LCIA_A2_NAME_RE = re.compile(
    r"GWP-(total|fossil|biogenic|luluc)|climate change|EP-(freshwater|marine|terrestrial)"
    r"|eutrophication,? (freshwater|marine|terrestrial)|accumulated exceedance|\(WDP\)|EF 3\.",
    re.I)
LCIA_A1_NAME_RE = re.compile(
    r"^global warming potential \(GWP\)$|^eutrophication potential \(EP\)$"
    r"|^acidification potential of land and water \(AP\)$", re.I)

MASS_UNITS = {"kg": 1.0, "t": 1000.0, "g": 0.001}
MASS_FP_UUID = "93a60a56-a3c8-11da-a746-0800200b9a66"   # ILCD "Mass" flow property
MASS_NAME_RE = re.compile(r"^\s*(mass|masse|weight|gewicht)\b", re.I)
NOT_MASS_RE = re.compile(r"carbon|kohlenstoff|\bC\b", re.I)   # biogenic carbon is also in kg


def is_mass_property(prop, unit):
    """A flow property counts as product mass only if its unit is a mass AND it is
    the ILCD Mass property or named Mass/Masse/Weight/Gewicht (biogenic carbon
    content properties are also in kg and must be excluded)."""
    if unit not in MASS_UNITS:
        return False
    if (prop.get("uuid") or "").lower() == MASS_FP_UUID:
        return True
    name = prop.get("name") or ""
    return bool(MASS_NAME_RE.search(name)) and not NOT_MASS_RE.search(name)


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def log(*a):
    print(*a, flush=True)


def text(el):
    return (el.text or "").strip() if el is not None and el.text else ""


def short_desc(el, prefer=("en", "de")):
    """shortDescription of a reference element, preferring en, then de."""
    if el is None:
        return ""
    vals = {}
    for sd in el.findall(C + "shortDescription"):
        t = text(sd)
        if t:
            vals.setdefault(sd.get(XML_LANG, ""), t)
    for lang in prefer:
        if lang in vals:
            return vals[lang]
    return next(iter(vals.values()), "")


def to_float(s):
    try:
        return float(str(s).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def fmt_num(x):
    """1.0 -> '1', 0.25 -> '0.25', 1000.0 -> '1000'."""
    if x is None:
        return ""
    s = ("%.6f" % x).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def round_sig(x, sig=6):
    if not x:
        return x
    return float("%.*g" % (sig, x))


def norm_unit(u):
    raw = (u or "").strip()
    low = raw.lower().replace(" ", "")
    if low in ("m2", "m^2", "m²", "qm", "sqm"):
        return "m2"
    if low in ("m3", "m^3", "m³", "cbm"):
        return "m3"
    if low in ("item(s)", "item", "items", "pcs", "pcs.", "pc", "piece", "pieces",
               "stk", "stk.", "stück", "stueck", "unit", "units", "p"):
        return "piece"
    if low in ("kg", "t", "g", "m", "mj", "kwh"):
        return {"mj": "MJ", "kwh": "kWh"}.get(low, low)
    return raw


def local(tag):
    return tag.rsplit("}", 1)[-1]


# --------------------------------------------------------------------------
# OEKOBAUDAT client (rate limited, retrying, disk-cached)
# --------------------------------------------------------------------------
class OBDClient:
    def __init__(self, delay, retries, cache_dir, timeout=60):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "lca-lab-reimport/1.0 (metadata refresh)"
        self.delay = delay
        self.retries = retries
        self.timeout = timeout
        self.cache_dir = cache_dir
        self._last = 0.0
        self.requests_made = 0
        self.forbidden = set()   # paths answered with 401/403 (restricted data stocks)
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)

    def _cache_path(self, path, params):
        key = path + "?" + "&".join("%s=%s" % kv for kv in sorted(params.items()))
        return os.path.join(self.cache_dir, hashlib.sha1(key.encode()).hexdigest() + ".bin")

    def get(self, path, params=None, use_cache=True):
        """Return response bytes, or None on 404/410 and on 401/403 (dataset in a
        non-public data stock; the path is remembered in self.forbidden).
        Retries 429/5xx/network errors with exponential backoff."""
        params = dict(params or {})
        cp = self._cache_path(path, params) if (self.cache_dir and use_cache) else None
        if cp and os.path.exists(cp):
            with open(cp, "rb") as fh:
                data = fh.read()
            if data == b"__403__":
                self.forbidden.add(path)
            return None if data in (b"__404__", b"__403__") else data
        url = OBD_BASE + path
        for attempt in range(self.retries + 1):
            wait = self.delay - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.requests_made += 1
            try:
                r = self.s.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as e:
                err = str(e)
            else:
                if r.status_code == 200:
                    if cp:
                        with open(cp, "wb") as fh:
                            fh.write(r.content)
                    return r.content
                if r.status_code in (404, 410, 401, 403):
                    marker = b"__404__" if r.status_code in (404, 410) else b"__403__"
                    if marker == b"__403__":
                        self.forbidden.add(path)
                    if cp:
                        with open(cp, "wb") as fh:
                            fh.write(marker)
                    return None
                err = "HTTP %s" % r.status_code
                if r.status_code not in (429, 500, 502, 503, 504):
                    raise RuntimeError("GET %s %s -> %s" % (url, params, err))
                ra = to_float(r.headers.get("Retry-After"))
                if ra:
                    time.sleep(min(ra, 120))
            if attempt < self.retries:
                backoff = min(2 ** attempt * 2, 60)
                log("    retry %d/%d in %ds (%s)" % (attempt + 1, self.retries, backoff, err))
                time.sleep(backoff)
        raise RuntimeError("GET %s %s failed: %s" % (url, params, err))

    def get_xml(self, path, params=None):
        data = self.get(path, params)
        if data is None:
            return None
        try:
            return ET.fromstring(data)
        except ET.ParseError:
            return None

    def list_process_uuids(self, page_size=500):
        uuids, start, total = set(), 0, None
        while total is None or start < total:
            data = self.get("processes", {"format": "json", "pageSize": page_size,
                                          "startIndex": start}, use_cache=False)
            js = json.loads(data.decode("utf-8"))
            total = js.get("totalCount", 0)
            rows = js.get("data", [])
            if not rows:
                break
            uuids.update(r["uuid"] for r in rows if r.get("uuid"))
            start += len(rows)
        return uuids


# --------------------------------------------------------------------------
# Flow property -> unit resolution (cached per run)
# --------------------------------------------------------------------------
class UnitResolver:
    def __init__(self, client):
        self.c = client
        self.fp_cache = {}

    def unit_of_flow_property(self, fp_uuid, fp_version=None):
        """Return the reference unit name (raw) of a flow property, or ''."""
        if fp_uuid in self.fp_cache:
            return self.fp_cache[fp_uuid]
        unit = ""
        root = self.c.get_xml("flowproperties/" + fp_uuid, {"format": "xml"})
        if root is not None:
            ref = None
            for el in root.iter():
                if local(el.tag) == "referenceToReferenceUnitGroup":
                    ref = el
                    break
            if ref is not None and ref.get("refObjectId"):
                ug = self.c.get_xml("unitgroups/" + ref.get("refObjectId"), {"format": "xml"})
                if ug is not None:
                    ref_id = ""
                    for el in ug.iter():
                        if local(el.tag) == "referenceToReferenceUnit":
                            ref_id = text(el)
                            break
                    for el in ug.iter():
                        if local(el.tag) == "unit" and el.get("dataSetInternalID") == ref_id:
                            for ch in el:
                                if local(ch.tag) == "name":
                                    unit = text(ch)
                                    break
                            break
        self.fp_cache[fp_uuid] = unit
        return unit


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------
def classify_en15804(proc):
    """Return (version or None, source, conflict_note)."""
    by_compliance = set()
    for ref in proc.iter(C + "referenceToComplianceSystem"):
        uid = (ref.get("refObjectId") or "").lower()
        names = " ".join(text(sd) for sd in ref.findall(C + "shortDescription"))
        if uid in COMPLIANCE_A2:
            by_compliance.add("A2")
        elif uid in COMPLIANCE_A1:
            by_compliance.add("A1")
        elif "15804" in names:
            by_compliance.add("A2" if re.search(r"\+\s*A2|\bA2\b", names) else "A1")

    a1 = a2 = 0
    for ref in proc.iter(P + "referenceToLCIAMethodDataSet"):
        uid = (ref.get("refObjectId") or "").lower()
        name = short_desc(ref)
        if uid in LCIA_A2_UUIDS or LCIA_A2_NAME_RE.search(name):
            a2 += 1
        elif uid in LCIA_A1_UUIDS or LCIA_A1_NAME_RE.search(name):
            a1 += 1
    by_lcia = "A2" if a2 > a1 else ("A1" if a1 > a2 else None)

    if len(by_compliance) == 1:
        v = by_compliance.pop()
        note = "" if (by_lcia in (None, v)) else "compliance=%s but indicators=%s" % (v, by_lcia)
        return v, "compliance", note
    if by_lcia:
        note = "conflicting compliance %s" % sorted(by_compliance) if by_compliance else ""
        return by_lcia, "indicators", note
    return None, "", ""


def parse_process(proc):
    """Fields that come from the process dataset itself + reference exchange info."""
    out = {}
    # valid_until
    vu = text(proc.find(".//%stime/%sdataSetValidUntil" % (P, C)))
    m = re.search(r"\d{4}", vu)
    if m:
        out["valid_until"] = m.group(0)
    # epd_type
    for tag in ("{%s}subType" % NS["epd"], "{%s}subType" % NS["epd2"]):
        el = proc.find(".//" + tag)
        if el is not None:
            st = " ".join(text(el).split()).lower()
            if st:
                out["epd_type"] = st
                break
    # registration_no
    rn = text(proc.find(".//%spublicationAndOwnership/%sregistrationNumber" % (P, C)))
    if rn:
        out["registration_no"] = rn
    # publisher
    pub = ""
    for el in proc.iter("{%s}referenceToPublisher" % NS["epd2"]):
        pub = short_desc(el)
        if pub:
            break
    if not pub:
        pub = short_desc(proc.find(".//%sreferenceToRegistrationAuthority" % C))
    if pub:
        out["publisher"] = " ".join(pub.split())
    # en15804
    v, src, note = classify_en15804(proc)
    if v:
        out["en15804_version"] = v
    meta = {"en_src": src, "en_note": note}

    # reference exchange
    ref_id = text(proc.find(".//%squantitativeReference/%sreferenceToReferenceFlow" % (P, P)))
    for ex in proc.iter(P + "exchange"):
        if ex.get("dataSetInternalID") == ref_id:
            rf = ex.find(P + "referenceToFlowDataSet")
            amount = to_float(text(ex.find(P + "meanAmount")))
            if amount is None:
                amount = to_float(text(ex.find(P + "resultingAmount")))
            meta["flow_uuid"] = rf.get("refObjectId") if rf is not None else None
            meta["flow_version"] = rf.get("version") if rf is not None else None
            meta["amount"] = amount if amount is not None else 1.0
            break
    meta["dataset_version"] = text(proc.find(".//%sdataSetVersion" % C))
    return out, meta


def matml_props(flow):
    """{lower-case property name: (value, units-name)} from the MatML block."""
    details = {}
    for d in flow.iter(MM + "PropertyDetails"):
        units = d.find(MM + "Units")
        details[d.get("id")] = ((text(d.find(MM + "Name")) or "").lower(),
                                (units.get("name") if units is not None else "") or "")
    out = {}
    for pd in flow.iter(MM + "PropertyData"):
        name, units = details.get(pd.get("property"), ("", ""))
        val = to_float(text(pd.find(MM + "Data")))
        if name and val is not None:
            out[name] = (val, units)
    return out


def matml_kg(val, units):
    """Scale a MatML value to kg-based units if its unit is given in g or t."""
    u = (units or "").strip().lower()
    if u.startswith("g/") or u == "g":
        return val / 1000.0
    if u.startswith("t/") or u == "t":
        return val * 1000.0
    return val


def parse_flow(flow, amount, units):
    """Return (declared_unit, mass_per_unit, mass_source, notes)."""
    ref_id = text(flow.find(".//%sreferenceToReferenceFlowProperty" % F))
    props = []
    for fp in flow.iter(F + "flowProperty"):
        ref = fp.find(F + "referenceToFlowPropertyDataSet")
        if ref is None:
            continue
        props.append({
            "id": fp.get("dataSetInternalID"),
            "uuid": ref.get("refObjectId"),
            "name": short_desc(ref),
            "mean": to_float(text(fp.find(F + "meanValue"))),
        })
    ref_prop = next((p for p in props if p["id"] == ref_id), None)
    if ref_prop is None:
        return None, None, "", "no reference flow property"

    ref_unit_raw = units.unit_of_flow_property(ref_prop["uuid"])
    unit = norm_unit(ref_unit_raw)
    declared = ("%s %s" % (fmt_num(amount), unit)) if unit else None
    ref_mean = ref_prop["mean"] or 1.0

    # 1. reference property is itself a mass
    if unit in MASS_UNITS and not NOT_MASS_RE.search(ref_prop["name"] or ""):
        return declared, round_sig(amount * MASS_UNITS[unit]), "ref flow property is mass", ""

    notes = []
    # 2. another flow property that is a mass
    for p in props:
        if p is ref_prop or not p["mean"]:
            continue
        pu = norm_unit(units.unit_of_flow_property(p["uuid"]))
        if is_mass_property(p, pu):
            mass = amount * p["mean"] * MASS_UNITS[pu] / ref_mean
            mm_mass = _matml_mass(flow, unit, amount)
            if mm_mass and abs(mm_mass - mass) > 0.02 * max(mass, mm_mass):
                notes.append("MatML suggests %s kg" % fmt_num(round_sig(mm_mass)))
            return declared, round_sig(mass), "flow property '%s'" % p["name"], "; ".join(notes)

    # 3. MatML material properties
    mm_mass, src = _matml_mass(flow, unit, amount, with_source=True)
    if mm_mass:
        return declared, round_sig(mm_mass), "MatML " + src, ""
    return declared, None, "", "no mass info for unit %r" % (unit or ref_unit_raw)


def _matml_mass(flow, unit, amount, with_source=False):
    mm = matml_props(flow)

    def get(*names):
        for n in names:
            if n in mm and mm[n][0] > 0:
                return matml_kg(*mm[n]), n
        return None, None

    val, src = None, None
    if unit == "m3":
        val, src = get("gross density", "bulk density", "density")
    elif unit == "m2":
        val, src = get("grammage", "area density", "area weight")
        if val is None:
            dens, _ = get("gross density", "bulk density")
            thick, _ = get("layer thickness")
            if dens and thick:
                val, src = dens * thick, "gross density * layer thickness"
    elif unit == "m":
        val, src = get("linear density")
    elif unit == "piece":
        val, src = get("weight per piece", "mass per piece")
    mass = val * amount if val else None
    return (mass, src) if with_source else mass


# --------------------------------------------------------------------------
# Supabase (PostgREST)
# --------------------------------------------------------------------------
class Supabase:
    def __init__(self, url, key):
        self.url = url.rstrip("/") + "/rest/v1/"
        self.s = requests.Session()
        self.s.headers.update({"apikey": key, "Authorization": "Bearer " + key})

    def _req(self, method, path, retries=4, **kw):
        for attempt in range(retries + 1):
            try:
                r = self.s.request(method, self.url + path, timeout=60, **kw)
                if r.status_code < 500 and r.status_code != 429:
                    return r
                err = "HTTP %s %s" % (r.status_code, r.text[:200])
            except requests.RequestException as e:
                err = str(e)
            if attempt < retries:
                time.sleep(min(2 ** attempt * 2, 30))
        raise RuntimeError("Supabase %s %s failed: %s" % (method, path, err))

    def read_processes(self, columns, uuid=None):
        rows, offset, page = [], 0, 1000
        while True:
            params = {"select": ",".join(columns), "order": "uuid",
                      "limit": page, "offset": offset}
            if uuid:
                params["uuid"] = "eq." + uuid
            r = self._req("GET", "process", params=params)
            if r.status_code != 200:
                raise RuntimeError("Supabase read failed: %s %s" % (r.status_code, r.text[:300]))
            chunk = r.json()
            rows.extend(chunk)
            if len(chunk) < page:
                return rows
            offset += page

    def patch(self, uuids, payload):
        uu = ",".join('"%s"' % u for u in uuids)
        r = self._req("PATCH", "process", params={"uuid": "in.(%s)" % uu},
                      json=payload, headers={"Prefer": "return=minimal",
                                             "Content-Type": "application/json"})
        if r.status_code not in (200, 204):
            raise RuntimeError("PATCH failed: %s %s" % (r.status_code, r.text[:300]))


def flush(sb, pending, apply, stats):
    """Group pending {uuid: payload} by identical payload and PATCH them."""
    if not pending:
        return
    groups = {}
    for u, payload in pending.items():
        groups.setdefault(json.dumps(payload, sort_keys=True), []).append(u)
    for key, uuids in groups.items():
        payload = json.loads(key)
        for i in range(0, len(uuids), 100):
            part = uuids[i:i + 100]
            if apply:
                sb.patch(part, payload)
            stats["patch_requests"] += 1
            stats["rows_written"] += len(part)
    pending.clear()


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def differs(field, new, old):
    if new in (None, ""):
        return False
    if field == "mass_per_unit":
        o = to_float(old)
        return not o or abs(o - new) > 1e-6 * max(abs(new), 1)
    return (old or "") != new


def process_row(row, client, units, use_latest):
    """Fetch + parse one dataset. Returns (fields, meta) or (None, reason)."""
    u = row["uuid"]
    proc, fetched = None, None
    if row.get("version") and not use_latest:
        proc = client.get_xml("processes/" + u, {"format": "xml", "version": row["version"]})
        fetched = "stored version"
    if proc is None:
        proc = client.get_xml("processes/" + u, {"format": "xml"})
        fetched = "latest (stored version not served)" if row.get("version") and not use_latest else "latest"
    if proc is None:
        if "processes/" + u in client.forbidden:
            return None, "not public in OEKOBAUDAT (HTTP 403)"
        return None, "not found in OEKOBAUDAT"

    fields, meta = parse_process(proc)
    meta["fetched"] = fetched
    if meta.get("flow_uuid"):
        flow = None
        if meta.get("flow_version"):
            flow = client.get_xml("flows/" + meta["flow_uuid"],
                                  {"format": "xml", "version": meta["flow_version"]})
        if flow is None:
            flow = client.get_xml("flows/" + meta["flow_uuid"], {"format": "xml"})
        if flow is None:
            fpath = "flows/" + meta["flow_uuid"]
            meta["mass_note"] = "reference flow %s %s" % (
                meta["flow_uuid"], "not public (HTTP 403)" if fpath in client.forbidden else "not found")
        else:
            declared, mass, msrc, note = parse_flow(flow, meta["amount"], units)
            if declared:
                fields["declared_unit"] = declared
            if mass and mass > 0:
                fields["mass_per_unit"] = mass
            meta["mass_src"], meta["mass_note"] = msrc, note
    else:
        meta["mass_note"] = "no reference exchange"
    return fields, meta


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="only print what would change (default)")
    mode.add_argument("--apply", action="store_true", help="write the changes to Supabase")
    ap.add_argument("--limit", type=int, help="process only the first N Supabase rows")
    ap.add_argument("--uuid", help="process a single dataset UUID")
    ap.add_argument("--only-missing", action="store_true",
                    help="skip rows where all target fields are already filled")
    ap.add_argument("--use-latest", action="store_true",
                    help="use the newest OEKOBAUDAT version instead of the version stored in Supabase")
    ap.add_argument("--delay", type=float, default=0.3,
                    help="min. seconds between OEKOBAUDAT requests (default 0.3)")
    ap.add_argument("--retries", type=int, default=5)
    ap.add_argument("--batch-size", type=int, default=200,
                    help="flush updates to Supabase every N rows (default 200)")
    ap.add_argument("--cache-dir", default=os.path.join(tempfile.gettempdir(), "oekobaudat_cache"),
                    help="XML download cache ('' disables)")
    ap.add_argument("--quiet", action="store_true", help="no per-dataset output")
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    sb_url = os.environ.get("SUPABASE_URL", DEFAULT_SUPABASE_URL)
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if args.apply and not key:
        sys.exit("--apply needs SUPABASE_SERVICE_ROLE_KEY in the environment.")
    if not key:
        key = os.environ.get("SUPABASE_ANON_KEY", "")
        if not key:
            sys.exit("Set SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_ANON_KEY for a read-only dry run).")
    sb = Supabase(sb_url, key)
    client = OBDClient(args.delay, args.retries, args.cache_dir or None)
    units = UnitResolver(client)

    base_cols = ["uuid", "version", "declared_unit", "mass_per_unit", "valid_until"]
    try:
        rows = sb.read_processes(base_cols + NEW_COLUMNS, uuid=args.uuid)
        have_new_cols = True
    except RuntimeError as e:
        if args.apply:
            sys.exit("Could not read the new columns (%s).\nRun the SQL migration that adds "
                     "%s first." % (e, ", ".join(NEW_COLUMNS)))
        log("NOTE: new columns not readable yet (migration not run?) - dry run compares "
            "against the old columns only.")
        rows = sb.read_processes(base_cols, uuid=args.uuid)
        have_new_cols = False
    all_sb_count = len(rows)
    if args.uuid and not rows:
        log("UUID %s is not in Supabase - extracting anyway, nothing would be written." % args.uuid)
        rows = [{"uuid": args.uuid, "version": None}]
    if args.only_missing:
        def complete(r):
            return all((to_float(r.get(f)) or 0) > 0 if f == "mass_per_unit" else r.get(f)
                       for f in FIELDS)
        rows = [r for r in rows if not complete(r)]
    if args.limit:
        rows = rows[:args.limit]

    log("%s: %d Supabase rows to check (%s)" % ("APPLY" if args.apply else "DRY RUN",
                                                len(rows), sb_url))
    found = Counter()       # fields extracted
    changes = Counter()     # fields that would change
    misc = Counter()
    stats = Counter()
    missing = []
    pending = {}
    in_sb = bool(all_sb_count)

    for i, row in enumerate(rows, 1):
        u = row["uuid"]
        try:
            fields, meta = process_row(row, client, units, args.use_latest)
        except RuntimeError as e:
            misc["errors"] += 1
            log("[%d/%d] %s  ERROR %s" % (i, len(rows), u, e))
            continue
        if fields is None:
            missing.append(u)
            log("[%d/%d] %s  -- %s" % (i, len(rows), u, meta))
            continue
        misc["fetched " + meta["fetched"]] += 1
        if meta.get("en_note"):
            misc["A1/A2 disagreement"] += 1
        if meta.get("en_src"):
            misc["en15804 from " + meta["en_src"]] += 1
        if meta.get("mass_src"):
            misc["mass from " + re.sub(r" '.*'", "", meta["mass_src"])] += 1
        elif meta.get("mass_note"):
            misc["mass not found: " + re.sub(r"reference flow \S+ ", "reference flow ",
                                             re.sub(r" '.*'", "", meta["mass_note"]))] += 1
        for f in fields:
            found[f] += 1
        # (if the new columns are not readable yet, row.get() is None for them,
        #  so every found value counts as a change - correct for a fresh column)
        payload = {f: v for f, v in fields.items() if differs(f, v, row.get(f))}
        for f in payload:
            changes[f] += 1
        if not args.quiet:
            log("[%d/%d] %s  v%s (%s)" % (i, len(rows), u, meta.get("dataset_version"), meta["fetched"]))
            for f in FIELDS:
                new = fields.get(f)
                old = row.get(f)
                mark = "*" if f in payload else " "
                extra = ""
                if f == "mass_per_unit":
                    extra = "  [%s]" % (meta.get("mass_src") or meta.get("mass_note") or "-")
                    if meta.get("mass_src") and meta.get("mass_note"):
                        extra += " (%s)" % meta["mass_note"]
                if f == "en15804_version" and (meta.get("en_src") or meta.get("en_note")):
                    extra = "  [%s%s]" % (meta.get("en_src"), (", " + meta["en_note"]) if meta.get("en_note") else "")
                log("   %s %-16s %-40s <- was %r%s" % (mark, f, "-" if new in (None, "") else repr(new),
                                                      old, extra))
        if payload and in_sb:
            pending[u] = payload
        if len(pending) >= args.batch_size:
            flush(sb, pending, args.apply, stats)
    flush(sb, pending, args.apply, stats)

    # Unmatched OEKOBAUDAT -> Supabase (needs the full listing; skipped for --uuid)
    obd_not_in_sb = None
    if not args.uuid:
        try:
            listed = client.list_process_uuids()
            sb_all = {r["uuid"] for r in sb.read_processes(["uuid"])}
            obd_not_in_sb = len(listed - sb_all)
            misc["checked rows not in OEKOBAUDAT listing (but served)"] = sum(
                1 for r in rows if r["uuid"] not in listed and r["uuid"] not in missing)
            misc["OEKOBAUDAT listing size"] = len(listed)
        except RuntimeError as e:
            log("Could not read the OEKOBAUDAT listing: %s" % e)

    log("")
    log("=" * 72)
    log("%s summary - %d rows checked, %d OEKOBAUDAT requests"
        % ("APPLY" if args.apply else "DRY RUN", len(rows), client.requests_made))
    log("  %-18s %8s %14s" % ("field", "found", "would change" if not args.apply else "changed"))
    for f in FIELDS:
        log("  %-18s %8d %14d" % (f, found[f], changes[f]))
    log("  rows with changes:            %d (%d PATCH requests%s)"
        % (stats["rows_written"], stats["patch_requests"], "" if args.apply else ", not sent"))
    log("  Supabase rows not in OEKOBAUDAT: %d%s" % (len(missing), (" " + ", ".join(missing[:20])) if missing else ""))
    if obd_not_in_sb is not None:
        log("  OEKOBAUDAT processes not in Supabase: %d" % obd_not_in_sb)
    for k, v in sorted(misc.items()):
        log("  %-45s %d" % (k, v))
    if not args.apply:
        log("Dry run only - nothing was written. Use --apply to write.")


if __name__ == "__main__":
    main()
