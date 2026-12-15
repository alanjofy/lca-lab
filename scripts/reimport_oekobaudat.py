#!/usr/bin/env python3
"""
reimport_oekobaudat.py - OEKOBAUDAT -> Supabase (metadata, impacts, new datasets)
================================================================================

Five modes, combinable; with no mode flag only --metadata runs. Every mode is
a DRY RUN unless --apply is given.

--metadata        (default) Re-reads each existing public.process row's dataset
                  from the public soda4LCA REST API of OEKOBAUDAT and fills:
    declared_unit    text     "1 m2", "1 kg", "1 m3", "1000 kg", "1 piece" ...
    mass_per_unit    numeric  kg per declared unit
    valid_until      text     "2027"
    en15804_version  text     'A1' | 'A2'
    epd_type         text     "specific dataset", "average dataset", ...
    publisher        text     programme operator, normalised (see below)
    registration_no  text     EPD registration number
                  A column is only sent when a non-empty value was found AND it
                  differs from what is stored (PATCH, never blanks anything).
                  Columns set by hand are never sent by any mode (PROTECTED_COLUMNS:
                  mass_unreliable, excluded, exclusion_reason). For a product with
                  mass_unreliable = true (20261224_mass_unreliable.sql) a changed
                  mass_per_unit is still written, the flag stays set and the product
                  is listed in the summary, to clear the flag by hand if the new
                  value is right.

--import-impacts  For existing products that have NO rows in public.impact:
                  parses the dataset's LCIA results and LCI exchanges
                  (epd:amount per epd:module) and inserts impact rows. Right
                  before inserting, the product is re-checked to still have 0
                  impact rows; existing impact rows are never changed/deleted.

--add-new         For every public dataset in the OEKOBAUDAT listing that is not
                  in public.process: inserts the process row (insert-or-ignore
                  on uuid), then its impact rows (same rules as above). Datasets
                  answering HTTP 403 are skipped and counted. If an impact insert
                  fails it is reported; a later --import-impacts run fills it.

--check-units     Only re-checks declared_unit and mass_per_unit of products whose
                  stored GWP A1-A3 per kg (GWP-total, else GWP) is above
                  --units-threshold (default 100 kg CO2-eq/kg) - typically
                  per-tonne results stored under "1 kg". Prints before/after
                  per product (--report FILE.csv writes the same table) and
                  PATCHes only those two columns with --apply.

--import-refs     For process rows with contact_uuid or source_uuid null: reads the
                  dataset's owner (referenceToOwnershipOfDataSet, else
                  referenceToCommissioner) and original EPD (referenceToOriginalEPD,
                  else the first referenceToExternalDocumentation), exactly like
                  --add-new. References missing from Supabase are fetched from
                  contacts/{uuid} and sources/{uuid} (referenced version, else newest)
                  and inserted (POST ?on_conflict=uuid, ignore-duplicates, 100 rows per
                  request - existing rows are never changed). Then PATCHes the process:
                  contact_uuid / source_uuid where null, pdf_uri where empty and the
                  source has a file, manufacturer where empty (contact name, else short
                  name). A reference answering 403/404 is counted and left null.
                  Column mapping, as in the existing rows:
                    contact:    shortName -> short_name, name -> full_name,
                                contactAddress -> address (ILCD has no separate
                                country; it is part of the address), telephone,
                                telefax, email, WWWAddress -> website,
                                dataSetVersion -> version
                    epd_source: shortName -> short_name, first
                                referenceToDigitalFile/@uri -> pdf_uri (stored as
                                given, like all existing rows: "../external_docs/X.pdf",
                                "X.pdf" or an http(s) URL; OEKOBAUDAT serves the file at
                                resource/sources/{uuid}/{file name}), dataSetVersion -> version
                  description / timestamp are null in all existing rows and not sent.

All modes are idempotent: re-running sends nothing that is already there.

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
    python scripts/reimport_oekobaudat.py                       # dry run, metadata, all rows
    python scripts/reimport_oekobaudat.py --limit 20            # dry run, first 20 rows
    python scripts/reimport_oekobaudat.py --uuid 004f3f4e-5bb8-4d9e-a104-6999a9e8ad5b
    python scripts/reimport_oekobaudat.py --only-missing        # skip rows already complete
    python scripts/reimport_oekobaudat.py --import-impacts --limit 10
    python scripts/reimport_oekobaudat.py --add-new --limit 10
    python scripts/reimport_oekobaudat.py --metadata --import-impacts --add-new --apply
    python scripts/reimport_oekobaudat.py --check-units --report units.csv   # dry run, suspects only
    python scripts/reimport_oekobaudat.py --check-units --apply
    python scripts/reimport_oekobaudat.py --import-refs --limit 20  # dry run, sample rows
    python scripts/reimport_oekobaudat.py --import-refs --apply --quiet

Suggested run order: (1) --metadata --apply (publisher normalisation),
(2) --import-impacts --apply, (3) --add-new --apply. Rough runtimes at the
default --delay 0.3 with an empty cache (re-runs with a warm cache are much
faster): metadata ~1 s/row -> ~30-50 min for 3,027 rows; import-impacts
~0.5-1 s per product -> ~20-35 min for ~2,031 products (+~1 min to read the
impact uuids); add-new ~1.5-2 s per dataset -> ~1.5-2.5 h for ~4,044 datasets
(about 300 impact rows each -> roughly 1.2 million new impact rows).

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
    contacts/{uuid}?format=xml[&version={v}]          --import-refs: owner contact data set
    sources/{uuid}?format=xml[&version={v}]           --import-refs: original EPD source data set
No data stock is needed: the node-level /resource/processes/{uuid} endpoint
serves every public process, including some that are not in the listing.

Extraction rules
----------------
declared_unit   Reference exchange (quantitativeReference/referenceToReferenceFlow
                -> exchange with that dataSetInternalID): meanAmount (fallback
                resultingAmount) and the meanValue of the flow's reference flow
                property, + that property's reference unit (flow property ->
                unit group -> referenceToReferenceUnit). OEKOBAUDAT shows the
                reference flow as "meanAmount * meanValue", e.g. "1.0 * 1000.0 kg
                (Mass)" for structural steel heavy plates, and data sets put the
                declared quantity in either field (see declared_quantity()):
                amount 1 -> meanValue; meanValue 1 -> amount; both equal -> that
                value once (1000 and 1000 = 1000 kg); otherwise amount, flagged.
                (Before 2026-12-11 the meanValue was ignored, which stored "1 kg"
                for ~100 datasets whose results are per tonne.)
                Unit names normalised: m^2/m²/qm -> m2, m^3/m³ -> m3,
                Item(s)/pcs/Stück -> piece.
                Tonne text rule: if that gives "1 kg" but the dataset's
                description says the declared/reference unit is 1 tonne (or
                1000 kg), e.g. "declared unit of 1 tonne", "Referenzeinheit ist
                1 Tonne", AND its fossil GWP A1-A3 (else GWP-total/GWP) is above
                20 kg CO2-eq - implausible per kg, ordinary per tonne - the
                declared unit is "1000 kg" (mass 1000). Some datasets (e.g.
                voestalpine wire products) declare 1 kg in the structure while
                their results and text are per tonne.
mass_per_unit   In this order, first hit wins (all in kg per declared unit;
                every flow property meanValue is per unit of the flow):
                1. reference flow property is a mass (unit group ref unit kg/t/g):
                   declared quantity * unit factor.
                2. the flow has another flow property that is the product mass
                   (unit group in kg AND ILCD Mass property or named
                   Mass/Masse/Weight/Gewicht; "biogenic carbon content"
                   properties are also in kg and are ignored):
                   declared quantity * mass.meanValue / reference.meanValue.
                3. MatML material properties of the flow (EPD format extension),
                   chosen by the declared unit:
                     m3    -> gross density | bulk density           (kg/m3)
                     m2    -> grammage, else gross density * layer thickness
                     m     -> linear density                         (kg/m)
                     piece -> weight per piece                       (kg)
                   multiplied by the declared quantity (amount * meanValue).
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
                fallback: common:referenceToRegistrationAuthority shortDescription;
                then normalised (rules below).
                (For generic datasets the publisher is BBSR, for EPDs it is the
                programme operator such as IBU.)
registration_no publicationAndOwnership/common:registrationNumber.

publisher rules (normalise_publisher; case-insensitive, first match wins,
                anything else stored trimmed as-is):
                  'IBU'                    <- institut\\s+bauen\\s+und\\s+umwelt | \\bIBU\\b | ibu-epd
                  'Kiwa-Ecobility Experts' <- kiwa | ecobility
                  'ift Rosenheim'          <- \\bift\\b | rosenheim
                  'Bau EPD'                <- bau\\s*epd | richter\\s+sarah
                  'BBSR'                   <- \\bBBSR\\b | bundesinstitut\\s+f.r\\s+bau |
                                              federal\\s+institute\\s+for\\s+research\\s+on\\s+building

Impact rows (--import-impacts / --add-new)
------------------------------------------
Columns sent: process_uuid, indicator_code, indicator_name, unit, module, value,
data_type ('LCIA' for LCIAResults, 'LCI' for exchanges); id is generated.
indicator_code  By LCIA method UUID / LCI flow UUID (tables LCIA_CODE_BY_UUID,
                LCI_CODE_BY_UUID, covering every indicator seen in OEKOBAUDAT);
                fallback: "(CODE)" in the name with aliases folded (SF->RSF,
                IR->IRP, user/Benutzer->WDP, carcinogenic->HTP-c, ...). Only
                canonical codes already used in public.impact are emitted:
                A2: GWP-total/-fossil/-biogenic/-luluc, ODP, AP, EP-freshwater/
                -marine/-terrestrial, POCP, ADPE, ADPF, WDP, PM, IRP, ETP-fw,
                HTP-c, HTP-nc, SQP; A1: GWP, EP (+ ODP, AP, POCP, ADPE, ADPF);
                GWP-GHG as 'Global warming potential except emissions and uptake
                of biogenic carbon'; LCI: PERE ... EET. Unknown indicators (e.g.
                Sphera's RMI/TMR raw-material indicators) are skipped and counted.
                If public.indicator_code_map exists, every emitted code must be
                in it (the script stops otherwise).
indicator_name  The most common name already stored for that code.
unit            First shortDescription of the result's epd:referenceToUnitGroupDataSet
                (as the original importer did, e.g. 'kg CO2 eq.').
module          epd:module; only A1, A2, A3, A1-A3, A4, A5, B1-B7, C1-C4, D.
value           Rounded to 6 significant digits (like the existing rows). An empty
                epd:amount (module not declared) gives no row; --empty-as-zero
                stores 0 instead, like the old importer did.
scenarios       Declared in epd:scenarios (epd:scenario epd:name, epd:default="true",
                optional epd:group); amounts carry epd:scenario. Per (indicator,
                module): amount without scenario > default scenario > first listed
                scenario. Never two rows for the same (process, code, module).

New process rows (--add-new) are shaped like the existing ones: names from
baseName, categories = last class per level over all classifications (as
import_epd.py did), manufacturer/contact_uuid = owner of the data set,
source_uuid = referenceToOriginalEPD (else first external documentation),
pdf_uri from public.epd_source, density = MatML gross density, '' for
standard/valid_from/description. contact_uuid / source_uuid are only set when
that uuid exists in public.contact / public.epd_source, else null (counted).

Writes
------
Metadata: PATCH /rest/v1/process?uuid=in.(...) with only the changed columns. Rows with an
identical payload are grouped into one request (up to 100 uuids). A PATCH can
only update rows that exist and only the columns in the body, so it can neither
insert rows nor wipe other columns (an upsert could hit NOT NULL constraints
on the insert path, or set missing columns to defaults).
Impacts: POST /rest/v1/impact, one request per product (atomic), never retried
automatically (a timed-out POST may have been committed; the zero-rows check
makes the next run skip that product). New processes: POST /rest/v1/process
?on_conflict=uuid with Prefer: resolution=ignore-duplicates.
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

# Set by hand in the SQL editor (Data quality page); no mode ever writes them, so a reimport never clears them
PROTECTED_COLUMNS = ("mass_unreliable", "excluded", "exclusion_reason")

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
# Publisher normalisation (one spelling per programme operator)
# --------------------------------------------------------------------------
# Case-insensitive, first match wins; anything else is stored trimmed as-is.
# Keep in sync with supabase/migrations/*normalise_publisher*.sql.
PUBLISHER_RULES = [
    ("IBU", r"institut\s+bauen\s+und\s+umwelt|\bIBU\b|ibu-epd"),
    ("Kiwa-Ecobility Experts", r"kiwa|ecobility"),
    ("ift Rosenheim", r"\bift\b|rosenheim"),
    ("Bau EPD", r"bau\s*epd|richter\s+sarah"),   # "Richter Sarah": Bau EPD contact person entered as publisher
    ("BBSR", r"\bBBSR\b|bundesinstitut\s+f.r\s+bau|federal\s+institute\s+for\s+research\s+on\s+building"),
]
_PUBLISHER_RES = [(name, re.compile(rx, re.I)) for name, rx in PUBLISHER_RULES]


def normalise_publisher(raw):
    """Map a publisher / programme operator name to its canonical spelling."""
    s = " ".join((raw or "").split())
    if not s:
        return ""
    for name, rx in _PUBLISHER_RES:
        if rx.search(s):
            return name
    return s


# --------------------------------------------------------------------------
# Impact indicators (LCIA results + LCI exchanges with epd:amount per module)
# --------------------------------------------------------------------------
MODULES = ["A1", "A2", "A3", "A1-A3", "A4", "A5", "B1", "B2", "B3", "B4", "B5",
           "B6", "B7", "C1", "C2", "C3", "C4", "D"]

GWP_GHG_CODE = "Global warming potential except emissions and uptake of biogenic carbon"

# LCIA method dataset UUID -> code (all seen in OEKOBAUDAT, Dec 2026)
LCIA_CODE_BY_UUID = {
    # EN 15804+A2, EF 3.0
    "6a37f984-a4b3-458a-a20a-64418c145fa2": "GWP-total",
    "5f635281-343e-44fb-83df-1971b155e6b6": "GWP-fossil",
    "2356e1ab-0185-4db5-86e5-16de51c7485c": "GWP-biogenic",
    "4331bbdb-978a-490d-8707-eeb047f01a55": "GWP-luluc",
    # EN 15804+A2, EF 3.1 ("Climate change", "Climate change-Fossil", ...)
    "a7ea142a-9749-11ed-a8fc-0242ac120002": "GWP-total",
    "a7ea19c0-9749-11ed-a8fc-0242ac120002": "GWP-fossil",
    "a7ea186c-9749-11ed-a8fc-0242ac120002": "GWP-biogenic",
    "a7ea1ae2-9749-11ed-a8fc-0242ac120002": "GWP-luluc",
    "b5c629d6-def3-11e6-bf01-fe55135034f3": "ODP",
    "b5c611c6-def3-11e6-bf01-fe55135034f3": "AP",
    "b53ec18f-7377-4ad3-86eb-cc3f4f276b2b": "EP-freshwater",
    "b5c619fa-def3-11e6-bf01-fe55135034f3": "EP-marine",
    "b5c614d2-def3-11e6-bf01-fe55135034f3": "EP-terrestrial",
    "b5c610fe-def3-11e6-bf01-fe55135034f3": "POCP",
    "b2ad6494-c78d-11e6-9d9d-cec0c932ce01": "ADPE",
    "b2ad6110-c78d-11e6-9d9d-cec0c932ce01": "ADPF",
    "b2ad66ce-c78d-11e6-9d9d-cec0c932ce01": "WDP",
    "b5c602c6-def3-11e6-bf01-fe55135034f3": "PM",
    "b5c632be-def3-11e6-bf01-fe55135034f3": "IRP",
    "ee1082d1-b0f7-43ca-a1f0-21e2a4a74511": "ETP-fw",
    "05316e7a-b254-4bea-9cf0-6bf33eb5c630": "ETP-fw",
    "2299222a-bbd8-474f-9d4f-4dd1f18aea7c": "HTP-c",
    "3af763a5-b7a1-48c9-9cee-1f223481fcef": "HTP-nc",
    "7cfdcfcf-b222-4b26-888a-a55f9fbf7ac8": "HTP-nc",
    "b2ad6890-c78d-11e6-9d9d-cec0c932ce01": "SQP",
    "fb774615-0575-45de-9a89-1ded92f19770": GWP_GHG_CODE,
    # EN 15804+A1 (CML)
    "77e416eb-a363-4258-a04e-171d843a6460": "GWP",
    "06dcd26f-025f-401a-a7c1-5e457eb54637": "ODP",
    "b4274add-93b7-4905-a5e4-2e878c4e4216": "AP",
    "f58827d0-b407-4ec6-be75-8b69efb98a0f": "EP",
    "1e84a202-dae6-42aa-9e9d-71ea48b8be00": "POCP",
    "f7c73bb9-ab1a-4249-9c6d-379a0de6f67e": "ADPE",
    "804ebcdf-309d-4098-8ed8-fdaf2f389981": "ADPF",
}
# LCI indicator flow UUID -> code
LCI_CODE_BY_UUID = {
    "20f32be5-0398-4288-9b6d-accddd195317": "PERE",
    "fb3ec0de-548d-4508-aea5-00b73bf6f702": "PERM",
    "53f97275-fa8a-4cdd-9024-65936002acd0": "PERT",
    "ac857178-2b45-46ec-892a-a9a4332f0372": "PENRE",
    "1421caa0-679d-4bf4-b282-0eb850ccae27": "PENRM",
    "06159210-646b-4c8d-8583-da9b3b95a6c1": "PENRT",
    "c6a1f35f-2d09-4f54-8dfb-97e502e1ce92": "SM",
    "64333088-a55f-4aa2-9a31-c10b07816787": "RSF",
    "89def144-d39a-4287-b86f-efde453ddcb2": "NRSF",
    "3cf952c8-f3a4-461d-8c96-96456ca62246": "FW",
    "430f9e0f-59b2-46a0-8e0d-55e0e84948fc": "HWD",
    "b29ef66b-e286-4afa-949f-62f1a7b4d7fa": "NHWD",
    "3449546e-52ad-4b39-b809-9fb77cea8ff6": "RWD",
    "a2b32f97-3fc7-4af2-b209-525bc6426f33": "CRU",
    "d7fe48a5-4103-49c8-9aae-b0b5dfdbd6ae": "MFR",
    "59a9181c-3aaf-46ee-8b13-2b3723b6e447": "MER",
    "4da0c987-2b76-40d6-9e9e-82a017aaaf29": "EEE",
    "98daf38a-7a79-46d3-9a37-2b7bd0955810": "EET",
}
# indicator_name per emitted code = the most common name already stored in impact
CODE_NAMES = {
    "GWP-total": "Global Warming Potential - total",
    "GWP-fossil": "Global Warming Potential - fossil",
    "GWP-biogenic": "Global Warming Potential - biogenic",
    "GWP-luluc": "Global Warming Potential - land use",
    "ODP": "Ozone Depletion Potential",
    "AP": "Acidification Potential",
    "EP-freshwater": "Eutrophication - freshwater",
    "EP-marine": "Eutrophication - marine",
    "EP-terrestrial": "Eutrophication - terrestrial",
    "POCP": "Photochemical Ozone Creation Potential",
    "ADPE": "Abiotic Depletion - non-fossil",
    "ADPF": "Abiotic Depletion - fossil",
    "WDP": "Water Deprivation Potential",
    "PM": "Potential incidence of disease due to PM emissions (PM)",
    "IRP": "Potential Human exposure efficiency relative to U235 (IRP)",
    "ETP-fw": "Potential Comparative Toxic Unit for ecosystems (ETP-fw)",
    "HTP-c": "Potential Comparative Toxic Unit for humans - cancer effects (HTP-c)",
    "HTP-nc": "Potential Comparative Toxic Unit for humans - non-cancer effects (HTP-nc)",
    "SQP": "Potential Soil quality index (SQP)",
    "GWP": "Global warming potential (GWP)",
    "EP": "Eutrophication potential (EP)",
    GWP_GHG_CODE: GWP_GHG_CODE,
    "PERE": "Renewable primary energy as energy carrier",
    "PERM": "Renewable primary energy as raw material",
    "PERT": "Total renewable primary energy",
    "PENRE": "Non-renewable primary energy as energy carrier",
    "PENRM": "Non-renewable primary energy as raw material",
    "PENRT": "Total non-renewable primary energy",
    "SM": "Use of secondary material",
    "RSF": "Renewable secondary fuels",
    "NRSF": "Non-renewable secondary fuels",
    "FW": "Net use of fresh water",
    "HWD": "Hazardous waste disposed",
    "NHWD": "Non-hazardous waste disposed",
    "RWD": "Radioactive waste disposed",
    "CRU": "Components for re-use",
    "MFR": "Materials for recycling",
    "MER": "Materials for energy recovery",
    "EEE": "Exported electrical energy",
    "EET": "Exported thermal energy",
}
LCI_CODES = {"PERE", "PERM", "PERT", "PENRE", "PENRM", "PENRT", "SM", "RSF", "NRSF", "FW",
             "HWD", "NHWD", "RWD", "CRU", "MFR", "MER", "EEE", "EET"}
# The 46 indicator_code values already in public.impact (Dec 2026). Every code
# this script emits must be in here (and in indicator_code_map if that exists).
CODES_IN_USE = set(CODE_NAMES) | {"SF", "IR", "user", "Benutzer", "carcinogenic",
                                  "noncarcinogenic"}
# fallback when a method/flow UUID is unknown: "(CODE)" in the name, aliases folded
CODE_ALIASES = {"SF": "RSF", "IR": "IRP", "user": "WDP", "Benutzer": "WDP",
                "carcinogenic": "HTP-c", "noncarcinogenic": "HTP-nc",
                "GWP-GHG": GWP_GHG_CODE, "ADP-fossil": "ADPF",
                "ADP-minerals&metals": "ADPE", "IR-P": "IRP"}
NAME_FALLBACKS = [  # (regex on the English/German name, code)
    (re.compile(r"^climate change$", re.I), "GWP-total"),
    (re.compile(r"^climate change-fossil", re.I), "GWP-fossil"),
    (re.compile(r"^climate change-biogenic", re.I), "GWP-biogenic"),
    (re.compile(r"^climate change-land use", re.I), "GWP-luluc"),
    (re.compile(r"except emissions and uptake of biogenic carbon", re.I), GWP_GHG_CODE),
]


def indicator_code(kind, ref_uuid, names):
    """Return the code for an LCIA method / LCI flow reference, or None."""
    uid = (ref_uuid or "").lower()
    table = LCIA_CODE_BY_UUID if kind == "LCIA" else LCI_CODE_BY_UUID
    if uid in table:
        return table[uid]
    for name in names:
        for rx, code in NAME_FALLBACKS:
            if rx.search(name):
                return code
        for m in re.finditer(r"\(([^()]+)\)", name):
            c = CODE_ALIASES.get(m.group(1).strip(), m.group(1).strip())
            if c in CODE_NAMES and ((c in LCI_CODES) == (kind == "LCI")):
                return c
    return None


def parse_impacts(proc, empty_as_zero=False):
    """Impact rows (without process_uuid) + a stats Counter.

    Scenarios: OEKOBAUDAT declares them in dataSetInformation/common:other/
    epd:scenarios (epd:scenario epd:name=.., epd:default="true", optional
    epd:group). An epd:amount may carry epd:scenario="<name>". Per
    (indicator, module) the kept value is: the amount without a scenario,
    else the one whose scenario is flagged default, else the one whose
    scenario is listed first. Exactly one row per (indicator, module); an
    empty amount (module not declared) gives no row, unless empty_as_zero
    (legacy importer behaviour: stored 0). Values are rounded to 6
    significant digits, like the existing impact rows."""
    E = "{%s}" % NS["epd"]
    stats = Counter()
    order, defaults = {}, set()
    for i, sc in enumerate(proc.iter(E + "scenario")):
        nm = sc.get(E + "name") or ""
        order.setdefault(nm, i)
        if (sc.get(E + "default") or "").lower() == "true":
            defaults.add(nm)
    if order:
        stats["datasets with scenarios"] += 1

    def rank(sc):
        if sc is None:
            return (0, 0)
        if sc in defaults:
            return (1, order.get(sc, 999))
        return (2, order.get(sc, 999))

    rows, seen = [], set()
    groups = ((P + "LCIAResult", P + "referenceToLCIAMethodDataSet", "LCIA"),
              (P + "exchange", P + "referenceToFlowDataSet", "LCI"))
    for parent_tag, ref_tag, kind in groups:
        for par in proc.iter(parent_tag):
            amounts = list(par.iter(E + "amount"))
            if not amounts:
                continue  # e.g. the reference flow exchange
            ref = par.find(ref_tag)
            if ref is None:
                continue
            names = [text(sd) for sd in ref.findall(C + "shortDescription") if text(sd)]
            code = indicator_code(kind, ref.get("refObjectId"), names)
            if code is None:
                stats["unknown indicator: %s" % (names[0] if names else ref.get("refObjectId"))] += 1
                continue
            ug = par.find(".//" + E + "referenceToUnitGroupDataSet")
            sd = ug.find(C + "shortDescription") if ug is not None else None
            unit = text(sd)
            best = {}
            for a in amounts:
                mod = (a.get(E + "module") or "").strip()
                if mod not in MODULES:
                    stats["skipped module %r" % mod] += 1
                    continue
                sc = a.get(E + "scenario")
                if mod not in best or rank(sc) < rank(best[mod].get(E + "scenario")):
                    if mod in best:
                        stats["scenario values dropped"] += 1
                    best[mod] = a
                else:
                    stats["scenario values dropped"] += 1
            for mod, a in best.items():
                val = to_float(text(a))
                if val is None:
                    stats["empty amounts (module not declared)"] += 1
                    if not empty_as_zero:
                        continue
                    val = 0.0
                val = round_sig(val, 6)
                if (code, mod) in seen:
                    stats["duplicate indicator/module dropped"] += 1
                    continue
                seen.add((code, mod))
                rows.append({"indicator_code": code, "indicator_name": CODE_NAMES[code],
                             "unit": unit, "module": mod, "value": val, "data_type": kind})
    return rows, stats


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
        out["publisher"] = normalise_publisher(pub)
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


def declared_quantity(amount, ref_mean):
    """(quantity in the reference unit, ref_mean was used, notes).

    OEKOBAUDAT shows the reference flow as "meanAmount * meanValue <unit>" (e.g.
    "1.0 * 1000.0 kg (Mass)") and data sets put the declared quantity in either field:
      amount 1                -> meanValue     (1 x 1000 kg, 1 x 15.4 kg washbasin, 1 x 6.6 m2 door),
                                 unless meanValue < 0.01 (data-entry error, e.g. "Meter = 0.00025")
      meanValue 1             -> amount        (the usual case)
      amount == meanValue     -> that value    (1000 and 1000: 1000 kg, not 1,000,000 kg)
      anything else           -> amount, flagged as ambiguous (previous behaviour)
    """
    if abs(ref_mean - 1) <= 1e-9:
        return amount, False, []
    if abs(amount - 1) <= 1e-9 and ref_mean >= 0.01:
        return round_sig(ref_mean), True, ["reference flow property meanValue %s" % fmt_num(ref_mean)]
    # (a meanValue below 0.01 - e.g. "Meter = 0.00025" on a bath - is a data-entry error, not a quantity)
    if abs(amount - ref_mean) <= 1e-9 * max(abs(amount), 1):
        return amount, False, ["meanAmount and meanValue both %s - used once" % fmt_num(amount)]
    return amount, False, ["ambiguous: meanAmount %s, reference meanValue %s - kept meanAmount"
                           % (fmt_num(amount), fmt_num(ref_mean))]


def parse_flow(flow, amount, units):
    """Return (declared_unit, mass_per_unit, mass_source, notes).

    The reference exchange amount counts units of the FLOW. Each flowProperty
    meanValue says how much of that property one flow unit has, including the
    reference flow property: e.g. structural steel heavy plates has
    meanAmount 1 and Mass meanValue 1000, which OEKOBAUDAT shows as
    "1.0 * 1000.0 kg (Mass)". The results refer to amount * meanValue of the
    reference property, so that is the declared unit, and every mass below is
    amount * (kg per flow unit).
    """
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
    ref_mean = ref_prop["mean"] or 1.0
    qty, per_flow_unit, notes = declared_quantity(amount, ref_mean)
    declared = ("%s %s" % (fmt_num(qty), unit)) if unit else None

    # 1. reference property is itself a mass
    if unit in MASS_UNITS and not NOT_MASS_RE.search(ref_prop["name"] or ""):
        return declared, round_sig(qty * MASS_UNITS[unit]), "ref flow property is mass", "; ".join(notes)

    # 2. another flow property that is a mass. Its meanValue is per flow unit, i.e. per
    #    ref_mean reference units; scaled to the declared quantity.
    for p in props:
        if p is ref_prop or not p["mean"]:
            continue
        pu = norm_unit(units.unit_of_flow_property(p["uuid"]))
        if is_mass_property(p, pu):
            mass = qty * p["mean"] * MASS_UNITS[pu] / ref_mean
            mm_mass = _matml_mass(flow, unit, qty)
            if mm_mass and abs(mm_mass - mass) > 0.02 * max(mass, mm_mass):
                notes.append("MatML suggests %s kg" % fmt_num(round_sig(mm_mass)))
            return declared, round_sig(mass), "flow property '%s'" % p["name"], "; ".join(notes)

    # 3. MatML material properties (per 1 reference unit)
    mm_mass, src = _matml_mass(flow, unit, qty, with_source=True)
    if mm_mass:
        return declared, round_sig(mm_mass), "MatML " + src, "; ".join(notes)
    return declared, None, "", "; ".join(notes + ["no mass info for unit %r" % (unit or ref_unit_raw)])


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

    def read_mass_unreliable(self):
        """uuids with process.mass_unreliable = true; empty set before 20261224_mass_unreliable.sql."""
        r = self._req("GET", "process", params={"select": "uuid", "mass_unreliable": "is.true", "limit": 10000})
        if r.status_code != 200:
            return set()
        return {x["uuid"] for x in r.json()}

    def read_all(self, table, columns, order):
        """All rows of a table (paged GETs of 1000). Returns None if the table is missing."""
        rows, offset, page = [], 0, 1000
        while True:
            r = self._req("GET", table, params={"select": columns, "order": order,
                                                "limit": page, "offset": offset})
            if r.status_code == 404:
                return None
            if r.status_code != 200:
                raise RuntimeError("Supabase read %s failed: %s %s" % (table, r.status_code, r.text[:300]))
            chunk = r.json()
            rows.extend(chunk)
            if len(chunk) < page:
                return rows
            offset += page

    def impact_count(self, process_uuid):
        """Exact number of impact rows of one process (GET with count=exact, 0 rows)."""
        r = self._req("GET", "impact", params={"select": "id", "process_uuid": "eq." + process_uuid,
                                               "limit": 1},
                      headers={"Prefer": "count=exact"})
        if r.status_code not in (200, 206):
            raise RuntimeError("Supabase impact count failed: %s %s" % (r.status_code, r.text[:300]))
        rng = r.headers.get("Content-Range", "*/0")
        return int(rng.rsplit("/", 1)[-1] or 0)

    def insert(self, table, rows, on_conflict=None, ignore_duplicates=False):
        if table == "process" and any(set(r) & set(PROTECTED_COLUMNS) for r in rows):
            raise RuntimeError("refusing to write hand-set columns %s" % ", ".join(PROTECTED_COLUMNS))
        """POST rows (all with the same keys). Returns the number of rows inserted."""
        params = {"on_conflict": on_conflict} if on_conflict else None
        prefer = ["return=representation"]
        if ignore_duplicates:
            prefer.append("resolution=ignore-duplicates")
        # no automatic retry: a POST that timed out may have been committed
        r = self._req("POST", table, retries=0, params=params, json=rows,
                      headers={"Prefer": ",".join(prefer), "Content-Type": "application/json"})
        if r.status_code not in (200, 201):
            raise RuntimeError("INSERT %s failed: %s %s" % (table, r.status_code, r.text[:300]))
        return len(r.json())

    def refresh_coverage(self):
        """Refresh process_coverage_mv (20261221_process_coverage.sql). Returns a summary line."""
        r = self._req("POST", "rpc/refresh_process_coverage", json={})
        if r.status_code in (200, 204):
            return "process_coverage_mv refreshed (recycled content / data completeness)."
        if r.status_code == 404 or "PGRST202" in r.text:
            return "NOTE: refresh_process_coverage() not found - run 20261221_process_coverage.sql."
        return "WARNING: could not refresh process_coverage_mv: HTTP %s %s" % (r.status_code, r.text[:200])

    def patch(self, uuids, payload):
        bad = set(payload) & set(PROTECTED_COLUMNS)
        if bad:
            raise RuntimeError("refusing to write hand-set column(s) %s" % ", ".join(sorted(bad)))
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
# Fetching + per-dataset extraction
# --------------------------------------------------------------------------
def differs(field, new, old):
    if new in (None, ""):
        return False
    if field == "mass_per_unit":
        o = to_float(old)
        return not o or abs(o - new) > 1e-6 * max(abs(new), 1)
    return (old or "") != new


def fetch_process(client, uuid, version=None, use_latest=False):
    """Return (root, how_fetched) or (None, reason)."""
    proc, fetched = None, None
    if version and not use_latest:
        proc = client.get_xml("processes/" + uuid, {"format": "xml", "version": version})
        fetched = "stored version"
    if proc is None:
        proc = client.get_xml("processes/" + uuid, {"format": "xml"})
        fetched = "latest (stored version not served)" if version and not use_latest else "latest"
    if proc is None:
        if "processes/" + uuid in client.forbidden:
            return None, "not public in OEKOBAUDAT (HTTP 403)"
        return None, "not found in OEKOBAUDAT"
    return proc, fetched


def extract_metadata(proc, client, units):
    """Metadata fields + meta info (incl. the parsed reference flow as meta['flow'])."""
    fields, meta = parse_process(proc)
    meta["flow"] = None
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
            meta["flow"] = flow
            declared, mass, msrc, note = parse_flow(flow, meta["amount"], units)
            if declared:
                fields["declared_unit"] = declared
            if mass and mass > 0:
                fields["mass_per_unit"] = mass
            meta["mass_src"], meta["mass_note"] = msrc, note
            meta["unit_src"] = "reference flow (amount x meanValue)"
            tonne_correction(proc, fields, meta)
    else:
        meta["mass_note"] = "no reference exchange"
    return fields, meta


# Declared-unit wording that says the results are per tonne (en/de), e.g.
# "Declared unit: The reference unit is 1 ton of ...", "declared unit of 1 tonne",
# "Die Referenzeinheit ist 1 Tonne", "deklarierte Einheit von 1 Tonne", "... unit is 1,000 kg".
_UNIT_WORD = r"(?:declared|reference|functional|deklariert\w*|referenz|bezugs|funktion\w*)[\s-]*(?:unit|einheit)\b"
TONNE_TEXT_RE = re.compile(
    _UNIT_WORD + r"[^.;]{0,120}?(?<![\d.,])(?:1|one|eine[rnm]?)\s*(?:metric\s+)?(?:tonnes?|tons?|tonnen|t)\b"
    r"|" + _UNIT_WORD + r"[^.;]{0,120}?(?<![\d.,])1[.,\s]?000\s*kg\b", re.I)
DESC_TAGS = {"technologyDescriptionAndIncludedProcesses", "generalComment", "functionalUnitOrOther",
             "useAdviceForDataSet", "technologicalApplicability"}
# A dataset that structurally declares 1 kg is only re-read as 1000 kg when its text
# says 1 tonne AND its fossil GWP A1-A3 is above this many kg CO2-eq "per kg" -
# implausible per kg for construction products, ordinary per tonne.
TONNE_TEXT_MIN_GWP_PER_KG = 20.0


def tonne_text(proc):
    """The sentence fragment in the dataset's descriptions that declares 1 tonne, or ''."""
    for el in proc.iter():
        if local(el.tag) in DESC_TAGS and el.text:
            m = TONNE_TEXT_RE.search(" ".join(el.text.split()))
            if m:
                return m.group(0)
    return ""


def gwp_a1a3(rows):
    """GWP A1-A3 from parsed impact rows: GWP-fossil, else GWP-total, else GWP (A1 EPDs);
    A1+A2+A3 when there is no A1-A3 value. Fossil first because biogenic carbon makes
    GWP-total of wood products small or negative per tonne."""
    for code in ("GWP-fossil", "GWP-total", "GWP"):
        mods = {r["module"]: r["value"] for r in rows if r["indicator_code"] == code}
        if "A1-A3" in mods:
            return mods["A1-A3"], code
        parts = [mods[m] for m in ("A1", "A2", "A3") if m in mods]
        if parts:
            return sum(parts), code
    return None, ""


def tonne_correction(proc, fields, meta):
    """Datasets whose reference flow says 1 kg while the declared-unit text says 1 tonne
    (e.g. voestalpine 'Rolled wire rod'): the results are per tonne, so declare 1000 kg.
    Applied only when the GWP confirms it (see TONNE_TEXT_MIN_GWP_PER_KG)."""
    if fields.get("declared_unit") != "1 kg":
        return
    phrase = tonne_text(proc)
    if not phrase:
        return
    gwp, code = gwp_a1a3(parse_impacts(proc)[0])
    meta["tonne_text"] = phrase
    if gwp is None or gwp <= TONNE_TEXT_MIN_GWP_PER_KG:
        meta["unit_note"] = "text says 1 tonne but %s A1-A3 %s per kg is plausible - kept 1 kg" % (code or "GWP", gwp)
        return
    fields["declared_unit"] = "1000 kg"
    fields["mass_per_unit"] = 1000.0
    meta["unit_src"] = "declared-unit text (%s A1-A3 = %s)" % (code, fmt_num(round_sig(gwp)))


def lang_text(parent, tag, prefer=("en", "de")):
    vals = {}
    for el in parent.iter(tag):
        t = text(el)
        if t:
            vals.setdefault(el.get(XML_LANG, ""), t)
    for lang in prefer:
        if lang in vals:
            return vals[lang]
    return next(iter(vals.values()), "")


def build_process_row(uuid, proc, fields, meta, known_contacts, source_pdf, counters):
    """A new public.process row, shaped like the rows the original importer made."""
    info = proc.find("%sprocessInformation/%sdataSetInformation" % (P, P))
    name_en = lang_text(info, P + "baseName", ("en", "de")) if info is not None else ""
    name_de = lang_text(info, P + "baseName", ("de",)) if info is not None else ""
    cats = {}
    if info is not None:   # like import_epd.py: last class of each level wins
        for cls in info.iter(C + "class"):
            cats[cls.get("level", "")] = text(cls)
    geo = proc.find(".//%slocationOfOperationSupplyOrProduction" % P)
    own = proc.find(".//%sreferenceToOwnershipOfDataSet" % C)
    if own is None:
        own = proc.find(".//%sreferenceToCommissioner" % C)
    contact = (own.get("refObjectId") or "").strip() if own is not None else ""
    if contact and contact not in known_contacts:
        counters["contact_uuid not in Supabase contact -> null"] += 1
        contact = None
    src = ""
    for el in proc.iter():
        if local(el.tag) == "referenceToOriginalEPD" and el.get("refObjectId"):
            src = el.get("refObjectId").strip()
            break
    if not src:
        ext = proc.find(".//%sreferenceToExternalDocumentation" % C)
        src = (ext.get("refObjectId") or "").strip() if ext is not None else ""
    if src and src not in source_pdf:
        counters["source_uuid not in Supabase epd_source -> null"] += 1
        src = None
    density = 0.0
    if meta.get("flow") is not None:
        mm = matml_props(meta["flow"])
        for n in ("gross density", "bulk density"):
            if n in mm and mm[n][0] > 0:
                density = matml_kg(*mm[n])
                break
    if not fields.get("declared_unit"):
        counters["declared_unit unknown -> ''"] += 1
    return {
        "uuid": uuid,
        "name_en": name_en or name_de,
        "name_de": name_de or name_en,
        "category_l0": cats.get("0", ""),
        "category_l1": cats.get("1", ""),
        "category_l2": cats.get("2", ""),
        "declared_unit": fields.get("declared_unit", ""),
        "ref_flow_qty": meta.get("amount", 1.0),
        "location": geo.get("location", "") if geo is not None else "",
        "manufacturer": short_desc(own) if own is not None else "",
        "standard": "",
        "reference_year": text(proc.find(".//%stime/%sreferenceYear" % (P, C))),
        "valid_from": "",
        "valid_until": fields.get("valid_until", ""),
        "contact_uuid": contact or None,
        "source_uuid": src or None,
        "flow_uuid": meta.get("flow_uuid") or "",
        "pdf_uri": (source_pdf.get(src) or "") if src else "",
        "mass_per_unit": fields.get("mass_per_unit", 0),
        "density": density,
        "version": meta.get("dataset_version", ""),
        "description": "",
        "en15804_version": fields.get("en15804_version"),
        "epd_type": fields.get("epd_type"),
        "publisher": fields.get("publisher"),
        "registration_no": fields.get("registration_no"),
    }


def insert_impacts(sb, uuid, rows, apply, stats):
    """Insert impact rows for one process (only if it still has none).

    All rows of a product go in ONE POST: PostgREST runs it as a single INSERT
    statement, so a product is either fully imported or not at all. (Splitting
    across requests could leave a product half-imported, and the zero-rows check
    would then skip it on every rerun.) A product has at most a few hundred rows.
    """
    if not rows:
        stats["no impact rows parsed"] += 1
        return
    if apply:
        if sb.impact_count(uuid) > 0:
            stats["skipped: already has impact rows"] += 1
            return
        stats["impact rows inserted"] += sb.insert("impact", [dict(r, process_uuid=uuid) for r in rows])
        stats["impact POST requests"] += 1
    else:
        stats["impact rows that would be inserted"] += len(rows)
        stats["impact POST requests (not sent)"] += 1
    stats["products with impacts written" if apply else "products that would get impacts"] += 1


def merge_impact_stats(stats, istats):
    for k, v in istats.items():
        if k.startswith("unknown indicator"):
            stats["unknown indicators skipped (values)"] += v
            stats["~ " + k] += v
        else:
            stats[k] += v


# --------------------------------------------------------------------------
# Modes
# --------------------------------------------------------------------------
def run_metadata(ctx, rows):
    args, client, units, sb = ctx["args"], ctx["client"], ctx["units"], ctx["sb"]
    found, changes, misc, stats = Counter(), Counter(), Counter(), Counter()
    missing, pending = [], {}
    unreliable, unreliable_changed = sb.read_mass_unreliable(), []
    log("\n### METADATA: %d Supabase rows to check" % len(rows))
    for i, row in enumerate(rows, 1):
        u = row["uuid"]
        try:
            proc, fetched = fetch_process(client, u, row.get("version"), args.use_latest)
            if proc is None:
                missing.append(u)
                log("[%d/%d] %s  -- %s" % (i, len(rows), u, fetched))
                continue
            fields, meta = extract_metadata(proc, client, units)
        except RuntimeError as e:
            misc["errors"] += 1
            log("[%d/%d] %s  ERROR %s" % (i, len(rows), u, e))
            continue
        meta["fetched"] = fetched
        misc["fetched " + fetched] += 1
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
        payload = {f: v for f, v in fields.items() if differs(f, v, row.get(f)) and f not in PROTECTED_COLUMNS}
        for f in payload:
            changes[f] += 1
        if u in unreliable and "mass_per_unit" in payload:
            unreliable_changed.append("%s (%s -> %s kg)" % (u, row.get("mass_per_unit"), payload["mass_per_unit"]))
        if not args.quiet:
            log("[%d/%d] %s  v%s (%s)" % (i, len(rows), u, meta.get("dataset_version"), fetched))
            for f in FIELDS:
                new, old = fields.get(f), row.get(f)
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
        if payload and row.get("_in_sb", True):
            pending[u] = payload
        if len(pending) >= args.batch_size:
            flush(sb, pending, args.apply, stats)
    flush(sb, pending, args.apply, stats)

    out = ["METADATA (%d rows checked)" % len(rows),
           "  %-18s %8s %14s" % ("field", "found", "changed" if args.apply else "would change")]
    out += ["  %-18s %8d %14d" % (f, found[f], changes[f]) for f in FIELDS]
    out.append("  rows updated: %d (%d PATCH requests%s)" % (
        stats["rows_written"], stats["patch_requests"], "" if args.apply else ", not sent"))
    out.append("  Supabase rows not in OEKOBAUDAT: %d%s" % (
        len(missing), (" " + ", ".join(missing[:20])) if missing else ""))
    out.append("  mass marked unreliable: %d products (flag never changed by this script)" % len(unreliable))
    if unreliable_changed:
        out.append("  ... of these, mass_per_unit %s for %d - check the new value and clear the flag by hand:"
                   % ("updated" if args.apply else "would change", len(unreliable_changed)))
        out += ["     " + x for x in unreliable_changed]
    out += ["  %-45s %d" % (k, v) for k, v in sorted(misc.items())]
    return out


def run_impacts(ctx, rows):
    """Import impacts for Supabase products that have no impact rows yet."""
    args, client, sb = ctx["args"], ctx["client"], ctx["sb"]
    have = ctx["impact_uuids"]
    todo = [r for r in rows if r["uuid"] not in have and r.get("_in_sb", True)]
    stats = Counter()
    stats["candidates (products without impact rows)"] = len(todo)
    stats["skipped: already has impact rows (initial read)"] = sum(1 for r in rows if r["uuid"] in have)
    if args.limit:
        todo = todo[:args.limit]
    log("\n### IMPACTS: %d products without impact rows" % len(todo))
    for i, row in enumerate(todo, 1):
        u = row["uuid"]
        try:
            proc, fetched = fetch_process(client, u, row.get("version"), args.use_latest)
            if proc is None:
                stats["skipped: " + fetched] += 1
                log("[%d/%d] %s  -- %s" % (i, len(todo), u, fetched))
                continue
            irows, istats = parse_impacts(proc, args.empty_as_zero)
            merge_impact_stats(stats, istats)
            if not args.quiet:
                codes = Counter(r["data_type"] for r in irows)
                log("[%d/%d] %s  %d rows (LCIA %d, LCI %d, %d indicators x %d modules)%s" % (
                    i, len(todo), u, len(irows), codes["LCIA"], codes["LCI"],
                    len({r["indicator_code"] for r in irows}), len({r["module"] for r in irows}),
                    "  [scenarios]" if istats["datasets with scenarios"] else ""))
            insert_impacts(sb, u, irows, args.apply, stats)
        except RuntimeError as e:
            stats["errors"] += 1
            log("[%d/%d] %s  ERROR %s" % (i, len(todo), u, e))
    return ["IMPACTS"] + ["  %-55s %d" % (k, v) for k, v in sorted(stats.items())]


def run_add_new(ctx, sb_uuids):
    """Insert process + impact rows for public OEKOBAUDAT datasets not in Supabase."""
    args, client, units, sb = ctx["args"], ctx["client"], ctx["units"], ctx["sb"]
    stats = Counter()
    if args.uuid:
        todo = [] if args.uuid in sb_uuids else [args.uuid]
    else:
        todo = sorted(ctx["listed"] - sb_uuids)
    stats["candidates (in OEKOBAUDAT listing, not in Supabase)"] = len(todo)
    if args.limit:
        todo = todo[:args.limit]
    known_contacts = ctx["contacts"]
    source_pdf = ctx["sources"]
    log("\n### ADD NEW: %d datasets" % len(todo))
    for i, u in enumerate(todo, 1):
        try:
            proc, fetched = fetch_process(client, u)
            if proc is None:
                stats["skipped: " + fetched] += 1
                log("[%d/%d] %s  -- %s" % (i, len(todo), u, fetched))
                continue
            fields, meta = extract_metadata(proc, client, units)
            prow = build_process_row(u, proc, fields, meta, known_contacts, source_pdf, stats)
            irows, istats = parse_impacts(proc, args.empty_as_zero)
            merge_impact_stats(stats, istats)
            if not args.quiet:
                log("[%d/%d] %s  %s | %s | %s | %s | mass %s | %s %s | %d impact rows%s" % (
                    i, len(todo), u, prow["name_en"][:40], prow["declared_unit"] or "-",
                    prow["category_l0"][:25], prow["version"], fmt_num(prow["mass_per_unit"]),
                    prow["en15804_version"], prow["publisher"], len(irows),
                    "  [scenarios]" if istats["datasets with scenarios"] else ""))
            if args.apply:
                n = sb.insert("process", [prow], on_conflict="uuid", ignore_duplicates=True)
                stats["process rows inserted" if n else "process row already existed"] += 1
            else:
                stats["process rows that would be inserted"] += 1
            try:
                insert_impacts(sb, u, irows, args.apply, stats)
            except RuntimeError as e:
                stats["IMPACT INSERT FAILED (rerun --import-impacts)"] += 1
                log("    impact insert failed for %s: %s" % (u, e))
        except RuntimeError as e:
            stats["errors"] += 1
            log("[%d/%d] %s  ERROR %s" % (i, len(todo), u, e))
    return ["ADD NEW"] + ["  %-55s %d" % (k, v) for k, v in sorted(stats.items())]


# --------------------------------------------------------------------------
# --import-refs: contact + epd_source rows referenced by process datasets
# --------------------------------------------------------------------------
REF_PROCESS_COLS = ["uuid", "version", "contact_uuid", "source_uuid", "pdf_uri", "manufacturer"]


def process_refs(proc):
    """(contact uuid, contact version, source uuid, source version) referenced by a process
    dataset - the same references build_process_row uses."""
    own = proc.find(".//%sreferenceToOwnershipOfDataSet" % C)
    if own is None:
        own = proc.find(".//%sreferenceToCommissioner" % C)
    contact = (own.get("refObjectId") or "").strip() if own is not None else ""
    cver = (own.get("version") or "").strip() if own is not None else ""
    src, sver = "", ""
    for el in proc.iter():
        if local(el.tag) == "referenceToOriginalEPD" and el.get("refObjectId"):
            src, sver = el.get("refObjectId").strip(), (el.get("version") or "").strip()
            break
    if not src:
        ext = proc.find(".//%sreferenceToExternalDocumentation" % C)
        if ext is not None:
            src, sver = (ext.get("refObjectId") or "").strip(), (ext.get("version") or "").strip()
    return contact, cver, src, sver


def _local_text(root, name, prefer=("en", "de")):
    """Text of the first element with this local name (any namespace prefix),
    preferring xml:lang en, then de, then any."""
    vals = {}
    for el in root.iter():
        if local(el.tag) == name:
            t = text(el)
            if t:
                vals.setdefault(el.get(XML_LANG, ""), t)
    for lang in prefer:
        if lang in vals:
            return vals[lang]
    return next(iter(vals.values()), "")


def parse_contact(root, uuid):
    """public.contact row, same columns and conventions as the existing rows
    (timestamp is null in every existing row, so it is not sent)."""
    return {
        "uuid": uuid,
        "short_name": _local_text(root, "shortName"),
        "full_name": _local_text(root, "name"),
        "address": _local_text(root, "contactAddress"),   # ILCD has no country field: it is part of the address
        "telephone": _local_text(root, "telephone"),
        "telefax": _local_text(root, "telefax"),
        "email": _local_text(root, "email"),
        "website": _local_text(root, "WWWAddress"),
        "version": _local_text(root, "dataSetVersion"),
    }


def parse_source(root, uuid):
    """public.epd_source row. pdf_uri = the first referenceToDigitalFile/@uri as given in
    the dataset, which is how every existing row stores it ("../external_docs/X.pdf",
    "X.pdf" or an external http(s) URL). OEKOBAUDAT serves non-http files at
    resource/sources/<uuid>/<file name> (see ref_download_url)."""
    uri = ""
    for el in root.iter():
        if local(el.tag) == "referenceToDigitalFile" and (el.get("uri") or "").strip():
            uri = el.get("uri").strip()
            break
    return {
        "uuid": uuid,
        "short_name": _local_text(root, "shortName"),
        "pdf_uri": uri,
        "version": _local_text(root, "dataSetVersion"),
    }


def ref_download_url(source_uuid, pdf_uri):
    """Full download URL for a stored pdf_uri (shown in the log only)."""
    if not pdf_uri or re.match(r"https?://", pdf_uri, re.I):
        return pdf_uri
    return "%ssources/%s/%s" % (OBD_BASE, source_uuid, pdf_uri.replace("\\", "/").rsplit("/", 1)[-1])


def fetch_ref(client, kind, uuid, version):
    """Contact / source dataset: referenced version first, else the newest.
    Returns (root, None) or (None, 'HTTP 403' | 'not found')."""
    root = None
    if version:
        root = client.get_xml("%s/%s" % (kind, uuid), {"format": "xml", "version": version})
    if root is None:
        root = client.get_xml("%s/%s" % (kind, uuid), {"format": "xml"})
    if root is not None:
        return root, None
    return None, "HTTP 403" if "%s/%s" % (kind, uuid) in client.forbidden else "not found"


def run_import_refs(ctx):
    """Link process rows to their contact / epd_source, adding missing rows from OEKOBAUDAT."""
    args, client, sb = ctx["args"], ctx["client"], ctx["sb"]
    stats = Counter()
    rows = sb.read_processes(REF_PROCESS_COLS, uuid=args.uuid)
    contacts = {r["uuid"]: r for r in sb.read_all("contact", "uuid,short_name,full_name", "uuid") or []}
    sources = {r["uuid"]: r.get("pdf_uri") or "" for r in
               sb.read_all("epd_source", "uuid,pdf_uri", "uuid") or []}
    todo = [r for r in rows if not r.get("contact_uuid") or not r.get("source_uuid")]
    stats["candidates (contact_uuid or source_uuid null)"] = len(todo)
    if args.limit:
        todo = todo[:args.limit]
    log("\n### IMPORT REFS: %d process rows with contact_uuid or source_uuid null "
        "(%d contacts, %d sources in Supabase)" % (len(todo), len(contacts), len(sources)))

    new_contacts, new_sources, pending = {}, {}, {}
    failed = {}            # "contacts/<uuid>" -> reason, so a missing dataset is fetched once
    samples = []

    def get_ref(kind, uuid, version):
        """Supabase row (existing or newly fetched) for a reference, or None."""
        have, new, parse = ((contacts, new_contacts, parse_contact) if kind == "contacts"
                            else (sources, new_sources, parse_source))
        if uuid in have or uuid in new:
            return have.get(uuid) if uuid in have else new[uuid]
        key = "%s/%s" % (kind, uuid)
        if key in failed:
            stats["%s: %s (repeat reference)" % (kind[:-1], failed[key])] += 1
            return None
        root, why = fetch_ref(client, kind, uuid, version)
        if root is None:
            failed[key] = why
            stats["%s not served: %s" % (kind[:-1], why)] += 1
            log("    %s %s: %s - skipped" % (kind[:-1], uuid, why))
            return None
        new[uuid] = parse(root, uuid)
        return new[uuid]

    def write():
        """New contacts and sources first (one POST per 100 rows), then the process PATCHes."""
        for table, new in (("contact", new_contacts), ("epd_source", new_sources)):
            todo_rows = [r for u, r in new.items() if not r.get("_written")]
            for i in range(0, len(todo_rows), 100):
                part = todo_rows[i:i + 100]
                if args.apply:
                    sb.insert(table, [{k: v for k, v in r.items() if k != "_written"} for r in part],
                              on_conflict="uuid", ignore_duplicates=True)
                stats["%s POST requests" % table] += 1
                for r in part:
                    r["_written"] = True
        flush(sb, pending, args.apply, stats)

    for i, row in enumerate(todo, 1):
        u = row["uuid"]
        try:
            proc, fetched = fetch_process(client, u, row.get("version"), args.use_latest)
            if proc is None:
                stats["process not served: " + ("HTTP 403" if "403" in fetched else "not found")] += 1
                log("[%d/%d] %s  -- %s" % (i, len(todo), u, fetched))
                continue
            c_uuid, c_ver, s_uuid, s_ver = process_refs(proc)
            payload, notes = {}, []
            contact = None
            if not row.get("contact_uuid"):
                if not c_uuid:
                    stats["no contact reference in the dataset"] += 1
                else:
                    was_new = c_uuid not in contacts and c_uuid not in new_contacts
                    contact = get_ref("contacts", c_uuid, c_ver)
                    if contact is not None:
                        payload["contact_uuid"] = c_uuid
                        stats["contact_uuid linked"] += 1
                        notes.append("contact %s%s" % (c_uuid[:8], " NEW" if was_new else ""))
            elif row["contact_uuid"] in contacts:
                contact = contacts[row["contact_uuid"]]
            if not row.get("source_uuid"):
                if not s_uuid:
                    stats["no source reference in the dataset"] += 1
                else:
                    was_new = s_uuid not in sources and s_uuid not in new_sources
                    src = get_ref("sources", s_uuid, s_ver)
                    if src is not None:
                        payload["source_uuid"] = s_uuid
                        stats["source_uuid linked"] += 1
                        notes.append("source %s%s" % (s_uuid[:8], " NEW" if was_new else ""))
                        pdf = src if isinstance(src, str) else src.get("pdf_uri", "")
                        if pdf and not (row.get("pdf_uri") or "").strip():
                            payload["pdf_uri"] = pdf
                            stats["pdf_uri filled"] += 1
            if contact is not None and not (row.get("manufacturer") or "").strip():
                name = contact.get("full_name") or contact.get("short_name") or ""
                if name:
                    payload["manufacturer"] = name
                    stats["manufacturer filled"] += 1
            if payload:
                stats["process rows linked/updated"] += 1
                pending[u] = payload
                if len(samples) < 25:
                    samples.append((u, payload))
            if not args.quiet:
                log("[%d/%d] %s  %s" % (i, len(todo), u, ", ".join(notes) or "nothing to link") +
                    ("" if not payload.get("pdf_uri") else "  pdf %s" % payload["pdf_uri"]) +
                    ("" if not payload.get("manufacturer") else "  manufacturer %r" % payload["manufacturer"]))
        except RuntimeError as e:
            stats["errors"] += 1
            log("[%d/%d] %s  ERROR %s" % (i, len(todo), u, e))
            continue
        if len(pending) >= args.batch_size:
            write()
    write()

    stats["contacts added" if args.apply else "contacts that would be added"] = len(new_contacts)
    stats["sources added" if args.apply else "sources that would be added"] = len(new_sources)
    out = ["IMPORT REFS"] + ["  %-55s %d" % (k, v) for k, v in sorted(stats.items())]
    if not args.quiet and (new_contacts or new_sources or samples):
        out.append("  sample new contact rows:")
        out += ["    " + json.dumps({k: v for k, v in r.items() if k != "_written"}, ensure_ascii=False)
                for r in list(new_contacts.values())[:5]]
        out.append("  sample new epd_source rows (download URL in brackets):")
        out += ["    %s  [%s]" % (json.dumps({k: v for k, v in r.items() if k != "_written"}, ensure_ascii=False),
                                  ref_download_url(r["uuid"], r["pdf_uri"]) or "no file")
                for r in list(new_sources.values())[:5]]
        out.append("  sample process PATCHes:")
        out += ["    %s %s" % (u, json.dumps(p, ensure_ascii=False)) for u, p in samples[:8]]
    return out


def stored_kg(declared_unit, mass_per_unit):
    """kg per declared unit from the stored columns, or None."""
    m = re.match(r"^\s*([\d.,]+)\s*(\S+)\s*$", declared_unit or "")
    if m and m.group(2) in MASS_UNITS:
        amt = to_float(m.group(1))
        if amt:
            return amt * MASS_UNITS[m.group(2)]
    mpu = to_float(mass_per_unit)
    return mpu if mpu and mpu > 0 else None


def find_unit_suspects(sb, threshold):
    """Products whose stored GWP A1-A3 per kg (GWP-total, else GWP for EN 15804+A1 EPDs),
    computed from the stored declared_unit / mass_per_unit, is above `threshold`."""
    gwp = {}
    for code in ("GWP", "GWP-total"):   # GWP-total read last so it wins
        rows, offset = [], 0
        while True:
            r = sb._req("GET", "impact", params={
                "select": "process_uuid,value", "indicator_code": "eq." + code, "module": "eq.A1-A3",
                "data_type": "eq.LCIA", "order": "id", "limit": 1000, "offset": offset})
            if r.status_code != 200:
                raise RuntimeError("Supabase impact read failed: %s %s" % (r.status_code, r.text[:300]))
            chunk = r.json()
            rows += chunk
            if len(chunk) < 1000:
                break
            offset += 1000
        for x in rows:
            if x["value"] is not None:
                gwp[x["process_uuid"]] = (x["value"], code)
    procs = {r["uuid"]: r for r in sb.read_processes(["uuid", "version", "name_en", "declared_unit", "mass_per_unit"])}
    out = []
    for u, (val, code) in gwp.items():
        p = procs.get(u)
        kg = stored_kg(p["declared_unit"], p["mass_per_unit"]) if p else None
        if kg and val / kg > threshold:
            out.append(dict(p, _gwp=val, _gwp_code=code, _per_kg=val / kg))
    out.sort(key=lambda r: -r["_per_kg"])
    return out


def run_check_units(ctx):
    """Re-check declared_unit / mass_per_unit of products whose GWP per kg looks like
    per-tonne values under a kg declared unit. Writes only those two columns."""
    args, client, units, sb = ctx["args"], ctx["client"], ctx["units"], ctx["sb"]
    suspects = find_unit_suspects(sb, args.units_threshold)
    if args.uuid:
        suspects = [r for r in suspects if r["uuid"] == args.uuid]
    if args.limit:
        suspects = suspects[:args.limit]
    log("\n### CHECK UNITS: %d products with stored GWP A1-A3 above %s kg CO2-eq per kg"
        % (len(suspects), fmt_num(args.units_threshold)))
    stats, pending, report = Counter(), {}, []
    for i, row in enumerate(suspects, 1):
        u = row["uuid"]
        rec = {"uuid": u, "name": row.get("name_en") or "", "gwp_code": row["_gwp_code"],
               "gwp_a1a3": row["_gwp"], "declared_before": row.get("declared_unit") or "",
               "mass_before": row.get("mass_per_unit"), "per_kg_before": row["_per_kg"]}
        try:
            proc, fetched = fetch_process(client, u, row.get("version"), args.use_latest)
            if proc is None:
                rec.update(outcome="unchanged", reason=fetched)
                stats["unchanged: " + fetched] += 1
                report.append(rec)
                continue
            fields, meta = extract_metadata(proc, client, units)
        except RuntimeError as e:
            rec.update(outcome="error", reason=str(e))
            stats["errors"] += 1
            report.append(rec)
            continue
        new_decl = fields.get("declared_unit") or rec["declared_before"]
        new_mass = fields.get("mass_per_unit") or to_float(rec["mass_before"])
        payload = {f: fields[f] for f in ("declared_unit", "mass_per_unit")
                   if f in fields and differs(f, fields[f], row.get(f))}
        kg_after = stored_kg(new_decl, new_mass)
        rec.update(declared_after=new_decl, mass_after=new_mass,
                   per_kg_after=(rec["gwp_a1a3"] / kg_after) if kg_after else None)
        if payload:
            how = ("declared-unit text: \"%s\"" % meta["tonne_text"]) if "text" in (meta.get("unit_src") or "") \
                else (meta.get("mass_note") or meta.get("mass_src") or "reference flow")
            rec.update(outcome="fixed", reason=how)
            stats["fixed: " + ("declared-unit text says 1 tonne" if "text" in (meta.get("unit_src") or "")
                               else "reference flow property meanValue" if "meanValue" in (meta.get("mass_note") or "")
                               else "other reference-flow difference")] += 1
            if row.get("_in_sb", True):
                pending[u] = payload
        else:
            reason = meta.get("unit_note") or (
                "source dataset declares %s and gives no other amount; values look per tonne or are "
                "wrong in the source - check the EPD" % new_decl)
            rec.update(outcome="unchanged", reason=reason)
            stats["unchanged: " + ("text says tonne, GWP plausible per kg" if meta.get("unit_note")
                                   else "no evidence of a different declared amount")] += 1
        report.append(rec)
        if not args.quiet:
            log("[%d/%d] %s %s\n      %s A1-A3 %s | %-10s mass %-8s -> %-10s mass %-8s | per kg %s -> %s | %s: %s" % (
                i, len(suspects), u, rec["name"][:70], rec["gwp_code"], fmt_num(round_sig(rec["gwp_a1a3"])),
                rec["declared_before"], fmt_num(to_float(rec["mass_before"])), rec["declared_after"],
                fmt_num(to_float(rec["mass_after"])), fmt_num(round_sig(rec["per_kg_before"], 4)),
                fmt_num(round_sig(rec["per_kg_after"], 4)) if rec["per_kg_after"] else "-",
                rec["outcome"].upper(), rec["reason"]))
        if len(pending) >= args.batch_size:
            flush(sb, pending, args.apply, stats)
    flush(sb, pending, args.apply, stats)

    if args.report:
        import csv
        cols = ["uuid", "name", "gwp_code", "gwp_a1a3", "declared_before", "mass_before", "per_kg_before",
                "declared_after", "mass_after", "per_kg_after", "outcome", "reason"]
        with open(args.report, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(report)
    still = sum(1 for r in report if r.get("per_kg_after") and r["per_kg_after"] > args.units_threshold)
    out = ["CHECK UNITS (%d products above %s kg CO2-eq/kg)" % (len(suspects), fmt_num(args.units_threshold))]
    out += ["  %-55s %d" % (k, v) for k, v in sorted(stats.items()) if k not in ("rows_written", "patch_requests")]
    out.append("  rows %s: %d (%d PATCH requests%s)" % ("updated" if args.apply else "that would be updated",
               stats["rows_written"], stats["patch_requests"], "" if args.apply else ", not sent"))
    out.append("  still above %s kg CO2-eq/kg afterwards: %d" % (fmt_num(args.units_threshold), still))
    if args.report:
        out.append("  report: %s" % args.report)
    return out


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", default=True,
                      help="only print what would change (default)")
    mode.add_argument("--apply", action="store_true", help="write the changes to Supabase")
    ap.add_argument("--metadata", action="store_true",
                    help="mode 1: refresh metadata of existing process rows (default if no mode given)")
    ap.add_argument("--import-impacts", action="store_true",
                    help="mode 2: insert impact rows for existing products that have none")
    ap.add_argument("--add-new", action="store_true",
                    help="mode 3: insert process + impact rows for OEKOBAUDAT datasets not in Supabase")
    ap.add_argument("--check-units", action="store_true",
                    help="mode 4: only re-check declared_unit / mass_per_unit of products whose stored "
                         "GWP A1-A3 per kg is above --units-threshold (per-tonne values under a kg unit)")
    ap.add_argument("--import-refs", action="store_true",
                    help="mode 5: add the contact / epd_source rows that process datasets reference but "
                         "Supabase lacks, and fill process.contact_uuid / source_uuid / pdf_uri / manufacturer")
    ap.add_argument("--units-threshold", type=float, default=100.0,
                    help="check-units: kg CO2-eq per kg above which a product is re-checked (default 100)")
    ap.add_argument("--report", help="check-units: also write the before/after table to this CSV file")
    ap.add_argument("--empty-as-zero", action="store_true",
                    help="impact modes: store empty epd:amount (module not declared) as 0 like the "
                         "old importer did (default: no row)")
    ap.add_argument("--limit", type=int, help="process only the first N candidates (per mode)")
    ap.add_argument("--uuid", help="process a single dataset UUID")
    ap.add_argument("--only-missing", action="store_true",
                    help="metadata mode: skip rows where all target fields are already filled")
    ap.add_argument("--use-latest", action="store_true",
                    help="use the newest OEKOBAUDAT version instead of the version stored in Supabase")
    ap.add_argument("--delay", type=float, default=0.3,
                    help="min. seconds between OEKOBAUDAT requests (default 0.3)")
    ap.add_argument("--retries", type=int, default=5)
    ap.add_argument("--batch-size", type=int, default=200,
                    help="metadata mode: flush updates to Supabase every N rows (default 200)")
    ap.add_argument("--cache-dir", default=os.path.join(tempfile.gettempdir(), "oekobaudat_cache"),
                    help="XML download cache ('' disables)")
    ap.add_argument("--quiet", action="store_true", help="no per-dataset output")
    args = ap.parse_args()
    if not (args.metadata or args.import_impacts or args.add_new or args.check_units or args.import_refs):
        args.metadata = True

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
    ctx = {"args": args, "sb": sb, "client": client, "units": UnitResolver(client)}
    t0 = time.time()

    base_cols = ["uuid", "version", "declared_unit", "mass_per_unit", "valid_until"]
    try:
        all_rows = sb.read_processes(base_cols + NEW_COLUMNS)
    except RuntimeError as e:
        if args.apply:
            sys.exit("Could not read the new columns (%s).\nRun the SQL migration that adds "
                     "%s first." % (e, ", ".join(NEW_COLUMNS)))
        log("NOTE: new columns not readable yet (migration not run?) - dry run compares "
            "against the old columns only.")
        all_rows = sb.read_processes(base_cols)
    sb_uuids = {r["uuid"] for r in all_rows}
    rows = all_rows
    if args.uuid:
        rows = [r for r in all_rows if r["uuid"] == args.uuid]
        if not rows and not args.add_new:
            log("UUID %s is not in Supabase - extracting anyway, nothing would be written." % args.uuid)
            rows = [{"uuid": args.uuid, "version": None, "_in_sb": False}]

    log("%s (%s) - modes: %s" % ("APPLY" if args.apply else "DRY RUN", sb_url, ", ".join(
        m for m, on in (("metadata", args.metadata), ("import-impacts", args.import_impacts),
                        ("add-new", args.add_new), ("check-units", args.check_units),
                        ("import-refs", args.import_refs)) if on)))
    summaries = []

    if args.check_units:
        summaries += run_check_units(ctx)

    if args.import_refs:
        summaries += run_import_refs(ctx)

    # emitted codes must exist in indicator_code_map when that table exists
    if args.import_impacts or args.add_new:
        icm = sb.read_all("indicator_code_map", "source_code", "source_code")
        if icm is None:
            summaries.append("NOTE: indicator_code_map not found in Supabase - codes checked "
                             "against the built-in list of %d codes in use." % len(CODES_IN_USE))
        else:
            missing_codes = set(CODE_NAMES) - {r["source_code"] for r in icm}
            if missing_codes:
                sys.exit("Codes not in indicator_code_map: %s" % sorted(missing_codes))
            summaries.append("indicator_code_map: all %d emitted codes present." % len(CODE_NAMES))

    if args.metadata:
        mrows = rows
        if args.only_missing:
            def complete(r):
                return all((to_float(r.get(f)) or 0) > 0 if f == "mass_per_unit" else r.get(f)
                           for f in FIELDS)
            mrows = [r for r in mrows if not complete(r)]
        if args.limit:
            mrows = mrows[:args.limit]
        summaries += run_metadata(ctx, mrows)

    if args.import_impacts:
        if args.uuid:
            ctx["impact_uuids"] = {args.uuid} if (args.uuid in sb_uuids and sb.impact_count(args.uuid)) else set()
        else:
            log("Reading impact.process_uuid (about 260 paged GETs) ...")
            ctx["impact_uuids"] = {r["process_uuid"] for r in
                                   sb.read_all("impact", "process_uuid", "id") or []}
        summaries += run_impacts(ctx, rows)

    listed = None
    if args.add_new or (args.metadata and not args.uuid):
        try:
            listed = client.list_process_uuids()
        except RuntimeError as e:
            log("Could not read the OEKOBAUDAT listing: %s" % e)
    if args.add_new:
        if listed is None and not args.uuid:
            sys.exit("--add-new needs the OEKOBAUDAT listing.")
        ctx["listed"] = listed or set()
        ctx["contacts"] = {r["uuid"] for r in sb.read_all("contact", "uuid", "uuid") or []}
        ctx["sources"] = {r["uuid"]: r.get("pdf_uri") or "" for r in
                          sb.read_all("epd_source", "uuid,pdf_uri", "uuid") or []}
        summaries += run_add_new(ctx, sb_uuids)

    # impact / process rows changed: the per-EPD coverage figures are precomputed
    if args.apply and (args.import_impacts or args.add_new or args.check_units or args.metadata):
        summaries.append(sb.refresh_coverage())

    log("")
    log("=" * 72)
    log("%s summary - %d OEKOBAUDAT requests, %.0f s" % (
        "APPLY" if args.apply else "DRY RUN", client.requests_made, time.time() - t0))
    for line in summaries:
        log(line)
    if listed is not None:
        log("OEKOBAUDAT listing: %d processes, %d not in Supabase, %d Supabase rows not listed "
            "(may still be served)" % (len(listed), len(listed - sb_uuids), len(sb_uuids - listed)))
    if not args.apply:
        log("Dry run only - nothing was written. Use --apply to write.")


if __name__ == "__main__":
    main()
