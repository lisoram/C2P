"""
Generate every seed CSV for the C2P Module 3 tooling database.

Run:  python scripts/generate_seed.py --sandvik reference/sandvik_2026_02_raw.jsonl.gz \
                                       --glossary reference/iso13399_glossary.txt --out seed/

Everything here is deterministic: same inputs -> byte-identical CSVs, so the seed data can be
reviewed in git diffs. Numbers that come from a standard, a vendor catalogue or a published
guide carry a source_id; numbers that are engineering judgement are marked as such.
"""
import argparse, csv, gzip, json, math, os, re
from collections import OrderedDict, defaultdict

ap = argparse.ArgumentParser()
ap.add_argument("--sandvik", required=True)
ap.add_argument("--glossary", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)

TABLES = OrderedDict()          # table -> (columns, rows)

def table(name, cols):
    TABLES[name] = (cols, [])
    return TABLES[name][1]

def pg_array(xs):
    def q(x):
        x = str(x)
        return '"' + x.replace('"', '\\"') + '"' if re.search(r'[,{}"\s]', x) else x
    return "{" + ",".join(q(x) for x in xs) + "}"

def r2(x, nd=2):
    return None if x is None else round(float(x), nd)

def fnum(x):
    """format a diameter for tool codes: 6.8 -> '06.80'"""
    return f"{x:05.2f}"

# =====================================================================
# A. data sources
# =====================================================================
SRC = table("data_sources", ["source_id", "title", "publisher", "url", "source_kind", "accessed_on", "notes"])
SOURCES = [
    ("ISO-513", "ISO 513:2012 Classification and application of hard cutting materials (P/M/K/N/S/H)", "ISO", "https://services.bis.gov.in/tmp/F1PGD16922453_08122023_1.pdf", "standard", "2026-12-07", "Main groups of application, colour codes"),
    ("VDI-3323", "VDI 3323 workpiece material groups 1-41 as tabulated in ISCAR solid-carbide drill cutting data", "ISCAR / VDI", "https://www.iscar.com/eCatalog/Ecat/datafileENM/INFO/4714.pdf", "vendor_guidance", "2026-12-07", "Group descriptions, tensile strength and hardness per VDI group"),
    ("SANDVIK-2026-02", "Sandvik Coromant - Latest cutting tools and solutions 2026.02 (C-1040:407 en-GB)", "AB Sandvik Coromant", "https://www.sandvik.coromant.com/tools", "vendor_catalog", "2026-12-07", "Uploaded by the C2P team. Ordering codes, ISO 13399 parameters, P-M-K-N-S-H suitability, ISO 13399 glossary (p.470-472)"),
    ("SANDVIK-THREAD-FORMULAS", "Sandvik Coromant - Threading formulas and definitions (tap hole size for cutting and forming taps)", "AB Sandvik Coromant", "https://www.sandvik.coromant.com/en-gb/knowledge/machining-formulas-definitions/threading-formulas-definitions", "vendor_guidance", "2026-12-07", "Cutting tap: D = TD - TP. Forming tap: D = TD - TP/2"),
    ("ISO-261-262", "ISO 261 / ISO 262 ISO general purpose metric screw threads - selected sizes and pitches", "ISO", None, "standard", None, "Coarse and common fine pitches"),
    ("ISO-273-4762", "ISO 273 clearance holes for bolts and ISO 4762 / DIN 974-1 counterbores for socket head cap screws", "ISO / DIN", None, "standard", None, "Clearance series fine/medium/coarse; counterbore diameters"),
    ("HARTNER-REAMERS", "Hartner - Reamers catalogue: recommended stock allowance by diameter", "Hartner GmbH", "https://www.hartner.de/wp-content/uploads/prospekte/en/reibahlen_en.pdf", "vendor_guidance", "2026-12-07", "Allowance on diameter: <=6: 0.1-0.2, <=10: 0.2, <=16: 0.2-0.3, <=25: 0.3, <=40: 0.3-0.4; hardened <=48 HRC lower"),
    ("MH-IT-GRADES", "Machinery's Handbook 31st ed., Table 8 Relation of machining processes to IT tolerance grades (ANSI B4.2)", "Industrial Press", "https://online.flippingbook.com/view/954192180/755", "handbook", "2026-12-07", "Conventional process capability; also reproduced by Engineering ToolBox"),
    ("SPRINGER-MACHINING-2025", "Fundamental machining processes - accuracy class and Ra for rough / fine turning and boring", "Springer", "https://link.springer.com/10.1007/978-3-031-74360-3_6", "handbook", "2026-12-07", "Rough turning IT12-14 Ra 6.3-25; fine turning IT6-7 Ra 0.2-1.6"),
    ("HAAS-TURNING-DATA", "Haas Tooling - Turning inserts speeds and feeds (by ISO / VDI group)", "Haas Automation", "https://www.haascnc.com/content/dam/haascnc/ecommerce-assets/linedrawings/lathe_tooling/turning_inserts/speeds-n-feeds/Turning%20Inserts,%20Speeds%20and%20Feeds.pdf", "vendor_guidance", "2026-12-07", "vc ranges per group/grade, used to cross-check turning starting values"),
    ("HAAS-ENDMILL-DATA", "Haas Tooling - HTM solid carbide end mills speeds and feeds (metric)", "Haas Automation", "https://haascnc.com/content/dam/haascnc/ecommerce-assets/linedrawings/milling/end_mills/speeds-and-feeds/End%20Mills_03-3136%20to%2003-3155,%20HTM,%20Speeds%20and%20Feeds,%20Metric.pdf", "vendor_guidance", "2026-12-07", "Slotting vs heavy side cutting vc and fz by VDI group"),
    ("ISCAR-DRILL-DATA", "ISCAR - Machining data for solid carbide drills D=3.0-20.0 mm", "ISCAR", "https://www.iscar.com/eCatalog/Ecat/datafileENM/INFO/4714.pdf", "vendor_guidance", "2026-12-07", "vc and fn by diameter band; start mid-range; -10% vc with external coolant"),
    ("DIN-TOOL-STANDARDS", "Tool dimension standards: DIN 338 / ISO 235 (jobber drills), DIN 6537 + DIN 6535 HA (carbide drills), DIN 371/376/374 (machine taps), DIN 212 (machine reamers), DIN 333 (centre drills), DIN 335 (countersinks), DIN 373 (counterbores), DIN 6527 (carbide end mills), ISO 1832 (indexable inserts), ISO 5608 (turning holders), ISO 6261 laydown threading", "DIN / ISO", None, "standard", None, "Used for size series and nominal dimensions; rows marked dimension_basis='nominal_rule' are approximations"),
    ("MATERIAL-EQUIV", "Steel grade cross-references (EN 10027 comparison table; BS 970 / AISI / Werkstoff equivalence tables)", "Wikipedia / public equivalence tables", "https://en.wikipedia.com/wiki/EN_10027", "handbook", "2026-12-07", "Nearest equivalents only; chemistry may differ slightly between standards"),
    ("LMW-PUBLIC-SPECS", "LMW (Lakshmi Machine Works) machine specifications as listed on DirectIndustry", "LMW / DirectIndustry", "https://www.directindustry.com/prod/lmw/product-172180-2511854.html", "public_listing", "2026-12-07", "JV 40, SMART XPRS, LL25T L7 specs"),
    ("GENERIC-VMC-SPEC", "Typical BT40 VMC specification (public tender / dealer spec sheets)", "CSIR tender spec; Machinery House LG1000 sheet", "https://www.csir.co.za/sites/default/files/Documents/CNC%20Milling%20Machine%20-%20Annexure%20A%20-%20Technical%20specifications.pdf", "public_listing", "2026-12-07", "Used for the 'typical 850-class VMC' profile"),
    ("C2P-RULES", "C2P feature -> operation rule book (derived from the process-capability and tooling sources above)", "C2P team", None, "derived_rule", "2026-12-07", "Deterministic; review with a process engineer before production use"),
    ("C2P-ASSUMPTION", "C2P engineering estimate / demo data", "C2P team", None, "c2p_assumption", "2026-12-07", "Demo shop, inventory and values not traceable to a single published table"),
]
SRC.extend(SOURCES)

# =====================================================================
# B. materials
# =====================================================================
ISO_GROUPS = table("iso_material_groups", ["iso_group", "name", "description", "color_hex", "source_id"])
ISO_GROUPS.extend([
    ("P", "Steel", "Unalloyed, low- and high-alloy steel, cast steel; ferritic and martensitic stainless steel", "#0072CE", "ISO-513"),
    ("M", "Stainless steel", "Austenitic and austenitic-ferritic (duplex) stainless steel and cast stainless", "#FFD100", "ISO-513"),
    ("K", "Cast iron", "Grey, nodular (ductile), malleable and compacted-graphite cast iron", "#E4002B", "ISO-513"),
    ("N", "Non-ferrous", "Aluminium and aluminium alloys, copper, brass, bronze, plastics, composites", "#43B02A", "ISO-513"),
    ("S", "Heat-resistant superalloys and titanium", "Fe-, Ni- and Co-based heat-resistant alloys; titanium and titanium alloys", "#E87722", "ISO-513"),
    ("H", "Hardened materials", "Hardened and tempered steel (approx. 45-65 HRC), chilled and hardened cast iron", "#A2AAAD", "ISO-513"),
])

VDI = table("vdi_material_groups", ["vdi_group", "iso_group", "description", "condition", "tensile_mpa", "hardness_hb", "hardness_hrc", "source_id"])
VDI_ROWS = [
    (1, "P", "Non-alloy steel, cast steel, free-cutting steel, C < 0.25 %", "annealed", 420, 125, None),
    (2, "P", "Non-alloy steel, cast steel, free-cutting steel, C >= 0.25 %", "annealed", 650, 190, None),
    (3, "P", "Non-alloy steel, C < 0.55 %", "quenched and tempered", 850, 250, None),
    (4, "P", "Non-alloy steel, C >= 0.55 %", "annealed", 750, 220, None),
    (5, "P", "Non-alloy steel, C >= 0.55 %", "quenched and tempered", 1000, 300, None),
    (6, "P", "Low-alloy steel and cast steel (alloying elements < 5 %)", "annealed", 600, 200, None),
    (7, "P", "Low-alloy steel and cast steel", "quenched and tempered", 930, 275, None),
    (8, "P", "Low-alloy steel and cast steel", "quenched and tempered", 1000, 300, None),
    (9, "P", "Low-alloy steel and cast steel", "quenched and tempered", 1200, 350, None),
    (10, "P", "High-alloy steel, cast steel and tool steel", "annealed", 680, 200, None),
    (11, "P", "High-alloy steel, cast steel and tool steel", "hardened and tempered", 1100, 325, None),
    (12, "P", "Stainless steel and cast steel, ferritic / martensitic", "annealed", 680, 200, None),
    (13, "P", "Stainless steel and cast steel, martensitic", "quenched and tempered", 820, 240, None),
    (14, "M", "Stainless steel and cast steel, austenitic / duplex", "solution annealed", 600, 180, None),
    (15, "K", "Grey cast iron, ferritic / pearlitic", "as cast", None, 180, None),
    (16, "K", "Grey cast iron, pearlitic / martensitic", "as cast", None, 260, None),
    (17, "K", "Nodular (ductile) cast iron, ferritic", "as cast", None, 160, None),
    (18, "K", "Nodular (ductile) cast iron, pearlitic", "as cast", None, 250, None),
    (19, "K", "Malleable cast iron, ferritic", "as cast", None, 130, None),
    (20, "K", "Malleable cast iron, pearlitic", "as cast", None, 230, None),
    (21, "N", "Aluminium wrought alloy, not age-hardenable", "as supplied", None, 60, None),
    (22, "N", "Aluminium wrought alloy, age-hardenable", "age hardened", None, 100, None),
    (23, "N", "Aluminium cast alloy, Si <= 12 %, not hardenable", "as cast", None, 75, None),
    (24, "N", "Aluminium cast alloy, Si <= 12 %, age-hardenable", "age hardened", None, 90, None),
    (25, "N", "Aluminium cast alloy, Si > 12 %", "as cast", None, 130, None),
    (26, "N", "Copper alloy, free-cutting, Pb > 1 %", "as supplied", None, 110, None),
    (27, "N", "Brass, bronze (CuZn, CuSn)", "as supplied", None, 90, None),
    (28, "N", "Electrolytic copper", "as supplied", None, 100, None),
    (29, "N", "Non-metallic: duroplastics, fibre-reinforced plastics", "as supplied", None, None, None),
    (30, "N", "Non-metallic: hard rubber, wood", "as supplied", None, None, None),
    (31, "S", "Heat-resistant alloy, Fe-based", "annealed", None, 200, None),
    (32, "S", "Heat-resistant alloy, Fe-based", "hardened", None, 280, None),
    (33, "S", "Heat-resistant alloy, Ni- or Co-based", "annealed", None, 250, None),
    (34, "S", "Heat-resistant alloy, Ni- or Co-based", "hardened", None, 350, None),
    (35, "S", "Heat-resistant alloy, Ni- or Co-based", "as cast", None, 320, None),
    (36, "S", "Titanium, commercially pure", "as supplied", 400, 190, None),
    (37, "S", "Titanium alloy, alpha+beta", "hardened", 1050, 310, None),
    (38, "H", "Hardened steel", "hardened", None, None, 55),
    (39, "H", "Hardened steel", "hardened", None, None, 60),
    (40, "H", "Chilled cast iron", "as cast", None, 400, None),
    (41, "H", "Cast iron, hardened", "hardened", None, None, 55),
]
for g, iso, d, c, t, hb, hrc in VDI_ROWS:
    VDI.append((g, iso, d, c, t, hb, hrc, "VDI-3323"))
VDI_ISO = {g: iso for g, iso, *_ in VDI_ROWS}

MAT = table("materials", ["material_code", "common_name", "category", "vdi_group", "iso_group", "condition",
                          "hardness_hb_typ", "hardness_hrc_typ", "tensile_mpa_typ", "en_number", "en_name", "aisi_sae",
                          "bs970_old", "is_designation", "jis", "uns", "equivalence_confidence", "machinability_note", "source_id"])
# (code, name, category, vdi, condition, HB, HRC, Rm, en_no, en_name, aisi, bs970, IS, jis, uns, confidence, note, extra_aliases)
MATERIALS = [
    # ---- P : carbon & alloy steels --------------------------------------------------------------
    ("MS_E250", "Mild steel IS 2062 E250 (structural)", "carbon_steel", 1, "hot rolled", 130, None, 410, None, "S275JR (nearest)", "A36 (nearest)", None, "IS 2062 E250", "SS400 (nearest)", None, "nearest_equivalent", "Gummy chips at low speed; use sharp positive geometry", ["MS", "MILD STEEL", "E250", "FE410", "IS2062"]),
    ("EN1A_FREE_CUT", "EN1A free-cutting steel (230M07)", "free_cutting_steel", 1, "cold drawn", 140, None, 450, "1.0715", "11SMn30", "1215", "EN1A", "11C10S25 (verify)", "SUM22", "G12150", "needs_verification", "Excellent machinability; short chips", ["230M07", "11SMN30", "FREE CUTTING STEEL"]),
    ("EN3B_C20", "EN3B / C20 low-carbon steel", "carbon_steel", 1, "normalized", 150, None, 480, "1.0402", "C22", "1020", "EN3B", "20C8", "S20C", "G10200", "nearest_equivalent", None, ["070M20", "C20", "C22", "20C8", "SAE1020"]),
    ("EN8_C40", "EN8 medium-carbon steel (080M40)", "carbon_steel", 2, "normalized", 200, None, 650, "1.0511", "C40", "1040", "EN8", "40C8", "S40C", "G10400", "nearest_equivalent", "Most common general engineering shaft steel in India; often sold as 'C45 equivalent'", ["080M40", "C40", "40C8", "SAE1040"]),
    ("C45_QT", "C45 / EN9-type steel, quenched and tempered", "carbon_steel", 3, "quenched and tempered", 250, None, 800, "1.0503", "C45", "1045", None, "45C8", "S45C", "G10450", "nearest_equivalent", None, ["C45", "CK45", "45C8", "SAE1045"]),
    ("EN9_C55", "EN9 / C55 high-carbon steel", "carbon_steel", 4, "normalized", 220, None, 750, "1.0535", "C55", "1055", "EN9", "55C8", "S55C", "G10550", "nearest_equivalent", None, ["070M55", "C55", "55C8", "SAE1055"]),
    ("EN19_ANN", "EN19 / 42CrMo4 alloy steel, annealed", "alloy_steel", 6, "annealed", 210, None, 700, "1.7225", "42CrMo4", "4140", "EN19", "40Cr4Mo3 (verify)", "SCM440", "G41400", "needs_verification", None, ["EN19 ANNEALED", "42CRMO4 ANNEALED"]),
    ("EN19_QT", "EN19 / 42CrMo4 alloy steel, hardened and tempered (T condition)", "alloy_steel", 7, "quenched and tempered", 285, 30, 925, "1.7225", "42CrMo4", "4140", "EN19", "40Cr4Mo3 (verify)", "SCM440", "G41400", "needs_verification", "Usually supplied in T condition (850-1000 MPa) in India", ["EN19", "709M40", "42CRMO4", "4140", "AISI4140", "SAE4140", "SCM440", "1.7225", "G41400", "EN19T"]),
    ("EN24_QT", "EN24 / 34CrNiMo6 alloy steel, hardened and tempered", "alloy_steel", 8, "quenched and tempered", 300, 32, 1000, "1.6582", "34CrNiMo6", "4340", "EN24", "40Ni2Cr1Mo28 (verify)", "SNCM439", "G43400", "needs_verification", "Tougher than EN19; reduce vc ~15 %", ["817M40", "34CRNIMO6", "4340", "SAE4340", "EN24T"]),
    ("EN31_ANN", "EN31 / 100Cr6 bearing steel, annealed", "alloy_steel", 6, "annealed", 207, None, 750, "1.3505", "100Cr6", "52100", "EN31", "103Cr1 (verify)", "SUJ2", "G52986", "needs_verification", "Machine annealed; hardened afterwards to 58-62 HRC (then H group)", ["535A99", "100CR6", "52100", "SAE52100", "SUJ2"]),
    ("EN353_ANN", "EN353 case-hardening steel, annealed", "alloy_steel", 6, "annealed", 190, None, 650, None, "17NiCrMo6-4 (nearest)", "4320 (nearest)", "EN353", "15Ni4Cr1 (verify)", None, None, "needs_verification", "Gear steel; carburised after machining", ["815M17"]),
    ("16MNCR5_ANN", "16MnCr5 case-hardening steel, annealed", "alloy_steel", 6, "annealed", 180, None, 600, "1.7131", "16MnCr5", "5115", None, "16Mn5Cr4", None, "G51150", "nearest_equivalent", None, ["16MNCR5", "SAE5115"]),
    ("20MNCR5_ANN", "20MnCr5 case-hardening steel, annealed", "alloy_steel", 6, "annealed", 190, None, 650, "1.7147", "20MnCr5", "5120", None, "20MnCr5", "SCr420 (nearest)", "G51200", "nearest_equivalent", None, ["20MNCR5", "SAE5120"]),
    ("EN36_ANN", "EN36 nickel-chrome case-hardening steel, annealed", "alloy_steel", 6, "annealed", 200, None, 680, "1.5752", "15NiCr13", "3310 (nearest)", "EN36", "15Ni13Cr3 (verify)", None, None, "needs_verification", None, ["655M13", "15NICR13"]),
    ("D2_ANN", "D2 cold-work tool steel, annealed", "tool_steel", 10, "annealed", 230, None, 780, "1.2379", "X153CrMoV12", "D2", None, "XT160Cr12 (verify)", "SKD11", "T30402", "needs_verification", "Abrasive carbides; prefer coated carbide", ["X153CRMOV12", "SKD11", "AISI D2", "HCHCR"]),
    ("H13_ANN", "H13 hot-work tool steel, annealed", "tool_steel", 10, "annealed", 200, None, 700, "1.2344", "X40CrMoV5-1", "H13", None, "XT35Cr5MoV1 (verify)", "SKD61", "T20813", "needs_verification", None, ["X40CRMOV51", "SKD61", "AISI H13"]),
    ("P20_PREHARD", "P20 mould steel, pre-hardened (~30 HRC)", "tool_steel", 11, "pre-hardened", 300, 30, 1000, "1.2311", "40CrMnMo7", "P20", None, None, None, "T51620", "nearest_equivalent", None, ["40CRMNMO7", "AISI P20", "1.2738"]),
    ("GENERIC_STEEL", "Steel (unspecified grade) - assume medium-carbon, normalized", "carbon_steel", 2, "assumed", 190, None, 650, None, None, None, None, None, None, None, "nearest_equivalent", "Fallback when the drawing only says 'steel'; ask the user to confirm", ["STEEL", "CS", "CARBON STEEL"]),
    # ---- P : ferritic / martensitic / PH stainless ----------------------------------------------
    ("SS410", "AISI 410 martensitic stainless, annealed", "stainless_martensitic", 12, "annealed", 180, None, 600, "1.4006", "X12Cr13", "410", None, "X12Cr12", "SUS410", "S41000", "nearest_equivalent", "ISO P group (not M)", ["X12CR13", "SS410", "AISI410"]),
    ("SS420", "AISI 420 martensitic stainless, hardened and tempered", "stainless_martensitic", 13, "quenched and tempered", 240, None, 800, "1.4021", "X20Cr13", "420", None, "X20Cr13", "SUS420J1", "S42000", "nearest_equivalent", None, ["X20CR13", "SS420", "AISI420"]),
    ("SS430", "AISI 430 ferritic stainless", "stainless_ferritic", 12, "annealed", 170, None, 500, "1.4016", "X6Cr17", "430", None, "X07Cr17", "SUS430", "S43000", "nearest_equivalent", None, ["X6CR17", "SS430", "AISI430"]),
    ("SS17_4PH", "17-4PH precipitation-hardening stainless (H1150)", "stainless_ph", 13, "precipitation hardened", 300, 31, 950, "1.4542", "X5CrNiCuNb16-4", "630", None, None, "SUS630", "S17400", "nearest_equivalent", "PH grades are treated as P (VDI 13) by most tool makers", ["17-4PH", "174PH", "SS630", "AISI630", "X5CRNICUNB164"]),
    # ---- M : austenitic / duplex ----------------------------------------------------------------
    ("SS304", "AISI 304 austenitic stainless", "stainless_austenitic", 14, "solution annealed", 180, None, 600, "1.4301", "X5CrNi18-10", "304", "304S15", "X04Cr18Ni10", "SUS304", "S30400", "nearest_equivalent", "Work-hardens: keep feed up, avoid dwell", ["SS304", "SS 304", "AISI304", "X5CRNI1810", "A2", "18/8", "SS", "STAINLESS STEEL"]),
    ("SS304L", "AISI 304L austenitic stainless", "stainless_austenitic", 14, "solution annealed", 170, None, 560, "1.4307", "X2CrNi18-9", "304L", "304S11", "X02Cr19Ni10", "SUS304L", "S30403", "nearest_equivalent", None, ["SS304L", "AISI304L", "X2CRNI189"]),
    ("SS303", "AISI 303 free-machining austenitic stainless", "stainless_austenitic", 14, "solution annealed", 180, None, 600, "1.4305", "X8CrNiS18-9", "303", "303S31", None, "SUS303", "S30300", "nearest_equivalent", "Best-machining stainless", ["SS303", "AISI303", "X8CRNIS189"]),
    ("SS316", "AISI 316 austenitic stainless", "stainless_austenitic", 14, "solution annealed", 180, None, 580, "1.4401", "X5CrNiMo17-12-2", "316", "316S31", "X04Cr17Ni12Mo2", "SUS316", "S31600", "nearest_equivalent", None, ["SS316", "AISI316", "X5CRNIMO17122", "A4"]),
    ("SS316L", "AISI 316L austenitic stainless", "stainless_austenitic", 14, "solution annealed", 170, None, 550, "1.4404", "X2CrNiMo17-12-2", "316L", "316S11", "X02Cr17Ni12Mo2", "SUS316L", "S31603", "nearest_equivalent", None, ["SS316L", "AISI316L", "X2CRNIMO17122"]),
    ("DUPLEX_2205", "Duplex stainless 2205", "stainless_duplex", 14, "solution annealed", 250, None, 750, "1.4462", "X2CrNiMoN22-5-3", "2205", None, None, "SUS329J3L", "S32205", "nearest_equivalent", "~30 % lower vc than 304", ["2205", "DUPLEX", "S31803", "S32205", "X2CRNIMON2253"]),
    # ---- K : cast irons -------------------------------------------------------------------------
    ("CI_FG200", "Grey cast iron IS 210 FG 200", "grey_cast_iron", 15, "as cast", 180, None, 200, None, "EN-GJL-200", "ASTM A48 Cl.30", None, "IS 210 FG 200", "FC200", "F12101", "nearest_equivalent", "Short chips, abrasive; dry or with air blast", ["FG200", "GG20", "ENGJL200", "GREY CAST IRON", "CI"]),
    ("CI_FG260", "Grey cast iron IS 210 FG 260", "grey_cast_iron", 16, "as cast", 230, None, 260, None, "EN-GJL-250", "ASTM A48 Cl.40", None, "IS 210 FG 260", "FC250", "F12801", "nearest_equivalent", None, ["FG260", "GG25", "ENGJL250"]),
    ("SG_400_15", "Ductile iron IS 1865 SG 400/15", "ductile_cast_iron", 17, "as cast", 160, None, 400, None, "EN-GJS-400-15", "ASTM A536 60-40-18", None, "IS 1865 SG 400/15", "FCD400", "F32800", "nearest_equivalent", None, ["SG400", "SG 400/15", "GGG40", "ENGJS40015"]),
    ("SG_500_7", "Ductile iron IS 1865 SG 500/7", "ductile_cast_iron", 18, "as cast", 200, None, 500, None, "EN-GJS-500-7", "ASTM A536 70-50-05", None, "IS 1865 SG 500/7", "FCD500", "F33100", "nearest_equivalent", None, ["SG500", "SG 500/7", "GGG50", "ENGJS5007", "SG IRON", "DUCTILE IRON"]),
    ("SG_600_3", "Ductile iron IS 1865 SG 600/3", "ductile_cast_iron", 18, "as cast", 240, None, 600, None, "EN-GJS-600-3", "ASTM A536 80-55-06", None, "IS 1865 SG 600/3", "FCD600", "F34100", "nearest_equivalent", None, ["SG600", "SG 600/3", "GGG60", "ENGJS6003"]),
    # ---- N : aluminium, copper alloys -----------------------------------------------------------
    ("AL_1050", "Aluminium 1050A (commercially pure)", "aluminium_wrought", 21, "H14", 35, None, 110, "EN AW-1050A", "Al99.5", "1050", None, "IS 737 19500 (verify)", "A1050", "A91050", "needs_verification", "Very gummy: sharp, polished, high-helix tools", ["1050", "1050A", "PURE ALUMINIUM", "AL99.5"]),
    ("AL_6063_T6", "Aluminium 6063-T6", "aluminium_wrought", 22, "T6", 75, None, 240, "EN AW-6063", "AlMg0.7Si", "6063", None, "IS 733 63400 / HE9 (verify)", "A6063", "A96063", "needs_verification", None, ["6063", "HE9", "63400"]),
    ("AL_6061_T6", "Aluminium 6061-T6", "aluminium_wrought", 22, "T6", 95, None, 310, "EN AW-6061", "AlMg1SiCu", "6061", None, "IS 733 65032 / HE20 (verify)", "A6061", "A96061", "needs_verification", "Most common machining aluminium", ["6061", "HE20", "65032", "AL6061", "ALUMINIUM", "AL"]),
    ("AL_6082_T6", "Aluminium 6082-T6", "aluminium_wrought", 22, "T6", 95, None, 310, "EN AW-6082", "AlSi1MgMn", "6082", "HE30 (BS 1474)", "IS 733 64430 / HE30 (verify)", None, "A96082", "needs_verification", "Common in India as HE30", ["6082", "HE30", "64430", "AL6082"]),
    ("AL_2014_T6", "Aluminium 2014-T6", "aluminium_wrought", 22, "T6", 135, None, 480, "EN AW-2014", "AlCu4SiMg", "2014", "HE15 (BS 1474)", "IS 733 24345 / HE15 (verify)", "A2014", "A92014", "needs_verification", None, ["2014", "HE15", "24345"]),
    ("AL_7075_T6", "Aluminium 7075-T6", "aluminium_wrought", 22, "T6", 150, None, 570, "EN AW-7075", "AlZn5.5MgCu", "7075", None, None, "A7075", "A97075", "nearest_equivalent", None, ["7075", "AL7075"]),
    ("AL_LM6", "Cast aluminium LM6 (AlSi12)", "aluminium_cast", 23, "as cast", 55, None, 170, "EN AC-44100", "AlSi12(b)", "A413 (nearest)", "LM6 (BS 1490)", "IS 617 A4600 (verify)", None, None, "needs_verification", None, ["LM6", "ALSI12", "A413"]),
    ("AL_LM25_T6", "Cast aluminium LM25-TF (AlSi7Mg)", "aluminium_cast", 24, "T6", 80, None, 250, "EN AC-42000", "AlSi7Mg", "A356 (nearest)", "LM25 (BS 1490)", "IS 617 A4600? (verify)", None, None, "needs_verification", None, ["LM25", "ALSI7MG", "A356"]),
    ("AL_A390", "Hypereutectic cast aluminium A390 (Si > 12 %)", "aluminium_cast", 25, "as cast", 110, None, 200, None, "AlSi17Cu4Mg", "A390", None, None, None, "A13900", "nearest_equivalent", "Very abrasive; PCD tools preferred", ["A390", "ALSI17"]),
    ("BRASS_FREE_CUT", "Free-cutting brass CuZn39Pb3 (CW614N)", "copper_alloy", 26, "half hard", 110, None, 430, "CW614N", "CuZn39Pb3", "C38500", "CZ121 (BS)", "IS 319 Type I (verify)", "C3604", "C38500", "needs_verification", "Excellent machinability; zero/negative rake avoids grabbing", ["CW614N", "CUZN39PB3", "CZ121", "C3604", "BRASS", "FREE CUTTING BRASS"]),
    ("BRASS_CUZN37", "Brass CuZn37 (CW508L)", "copper_alloy", 27, "half hard", 90, None, 370, "CW508L", "CuZn37", "C27200", "CZ108 (BS)", None, "C2720", "C27200", "nearest_equivalent", None, ["CW508L", "CUZN37", "CZ108"]),
    ("BRONZE_PB", "Phosphor bronze CuSn8 (CW453K)", "copper_alloy", 27, "half hard", 120, None, 450, "CW453K", "CuSn8", "C52100", "PB103 (BS)", None, "C5212", "C52100", "nearest_equivalent", None, ["PHOSPHOR BRONZE", "CUSN8", "PB103", "CW453K"]),
    ("COPPER_ETP", "Electrolytic tough-pitch copper Cu-ETP (CW004A)", "copper", 28, "half hard", 90, None, 260, "CW004A", "Cu-ETP", "C11000", "C101 (BS)", "IS 191 ETP (verify)", "C1100", "C11000", "needs_verification", "Gummy; very sharp positive tools", ["CUETP", "C11000", "ETP COPPER", "COPPER", "CU"]),
    # ---- S : HRSA and titanium ------------------------------------------------------------------
    ("A286", "A-286 iron-based heat-resistant alloy, aged", "hrsa_fe", 32, "aged", 290, 30, 1000, "1.4980", "X6NiCrTiMoVB25-15-2", "A-286", None, None, None, "S66286", "nearest_equivalent", None, ["A286", "1.4980"]),
    ("INCONEL_625", "Inconel 625, annealed", "hrsa_ni", 33, "annealed", 220, None, 830, "2.4856", "NiCr22Mo9Nb", "625", None, None, None, "N06625", "nearest_equivalent", "Low vc, sharp positive edges, high-pressure coolant", ["INCONEL625", "IN625", "ALLOY625", "N06625"]),
    ("INCONEL_718", "Inconel 718, solution treated and aged", "hrsa_ni", 34, "aged", 380, 40, 1300, "2.4668", "NiCr19Fe19Nb5Mo3", "718", None, None, None, "N07718", "nearest_equivalent", None, ["INCONEL718", "IN718", "ALLOY718", "N07718", "INCONEL"]),
    ("TI_GR2", "Titanium grade 2 (commercially pure)", "titanium", 36, "annealed", 190, None, 400, "3.7035", "Ti2", "Grade 2", None, None, "TP340", "R50400", "nearest_equivalent", None, ["TI GR2", "TIGR2", "CP TITANIUM", "R50400"]),
    ("TI_6AL4V", "Titanium Ti-6Al-4V (grade 5)", "titanium", 37, "annealed", 330, 35, 950, "3.7165", "TiAl6V4", "Grade 5", None, None, "TAP6400", "R56400", "nearest_equivalent", "Low vc, generous coolant, avoid rubbing", ["TI6AL4V", "TI64", "TI GR5", "GRADE 5 TITANIUM", "R56400", "TITANIUM"]),
    # ---- H : hardened ---------------------------------------------------------------------------
    ("HARDENED_45_55", "Hardened steel 45-55 HRC (e.g. EN19/EN24 through-hardened, H13 hardened)", "hardened_steel", 38, "hardened", None, 50, None, None, None, None, None, None, None, None, "nearest_equivalent", "Carbide (AlTiN) or CBN only; use when machining after heat treatment", ["HARDENED STEEL", "HRC50"]),
    ("HARDENED_55_65", "Hardened steel 55-65 HRC (e.g. EN31 / D2 hardened)", "hardened_steel", 39, "hardened", None, 60, None, None, None, None, None, None, None, None, "nearest_equivalent", "CBN turning, hard-milling end mills, or grinding", ["HRC60", "FULLY HARDENED"]),
    ("CHILLED_CI", "Chilled cast iron", "chilled_cast_iron", 40, "as cast", 400, None, None, None, None, None, None, None, None, None, "nearest_equivalent", None, ["CHILLED CAST IRON"]),
]
ALIAS = table("material_aliases", ["alias_normalized", "alias_display", "material_code", "alias_kind"])
def norm_alias(s):
    return re.sub(r"[\s\-\._/()]", "", s.upper())
alias_seen = {}
alias_conflicts = []
def add_alias(display, code, kind):
    if not display: return
    display = re.sub(r"\s*\((verify|nearest)\)\s*", "", display).strip()
    for part in re.split(r"\s*/\s*", display) if kind == "is" else [display]:
        key = norm_alias(part)
        if not key or len(key) < 2: continue
        if key in alias_seen:
            if alias_seen[key] != code: alias_conflicts.append((key, alias_seen[key], code))
            continue
        alias_seen[key] = code
        ALIAS.append((key, part, code, kind))
for m in MATERIALS:
    (code, name, cat, vdi, cond, hb, hrc, rm, en_no, en_name, aisi, bs, isd, jis, uns, conf, note, extra) = m
    MAT.append((code, name, cat, vdi, VDI_ISO[vdi], cond, hb, hrc, rm, en_no, en_name, aisi, bs, isd, jis, uns, conf, note, "MATERIAL-EQUIV" if en_no or bs or isd else "C2P-ASSUMPTION"))
# explicit aliases first (they decide ambiguous names such as '4140' -> the T-condition row)
for m in MATERIALS:
    for a in m[-1]: add_alias(a, m[0], "shop_floor")
for m in MATERIALS:
    code, en_no, en_name, aisi, bs, isd, jis, uns = m[0], m[8], m[9], m[10], m[11], m[12], m[13], m[14]
    add_alias(bs, code, "bs970"); add_alias(en_name, code, "en_name"); add_alias(en_no, code, "en_number")
    if aisi and not aisi.startswith(("ASTM", "Grade")): add_alias("AISI" + aisi.split(" ")[0], code, "aisi_sae")
    add_alias(isd, code, "is"); add_alias(jis, code, "jis"); add_alias(uns, code, "uns")

# =====================================================================
# C. standards lookups
# =====================================================================
GLOSS = table("iso13399_parameters", ["symbol", "definition", "source_id"])
seen = set()
for line in open(args.glossary, encoding="utf-8"):
    m = re.match(r"^\s{0,2}([A-Z][A-Z0-9_]*(?: (?:MS|WS))?)\s{2,}(\S.*?)\s*$", line)
    if not m: continue
    sym, d = m.group(1).strip(), m.group(2).strip()
    if sym in ("Parameter", "General", "Code", "C") or sym in seen or len(d) < 3: continue
    if re.match(r"^\d+$", d): continue
    seen.add(sym); GLOSS.append((sym, d, "SANDVIK-2026-02"))

THREADS = table("metric_threads", ["designation", "nominal_d_mm", "pitch_mm", "series", "tap_drill_cut_mm", "tap_drill_form_mm", "internal_class", "source_id"])
COARSE = OrderedDict([(3, 0.5), (4, 0.7), (5, 0.8), (6, 1.0), (8, 1.25), (10, 1.5), (12, 1.75), (14, 2.0), (16, 2.0), (18, 2.5), (20, 2.5), (22, 2.5), (24, 3.0), (27, 3.0), (30, 3.5), (36, 4.0)])
FINE = [(8, 1.0), (10, 1.0), (10, 1.25), (12, 1.25), (12, 1.5), (14, 1.5), (16, 1.5), (18, 1.5), (20, 1.5), (22, 1.5), (24, 2.0), (30, 2.0)]
def tdesig(d, p, coarse): return f"M{d}" if coarse else f"M{d}x{p:g}"
def form_drill(d, p): return round(round((d - p / 2) / 0.05) * 0.05, 2)
DIN336_OVERRIDE = {"M12": 10.2}       # DIN 336 practical size where half-up rounding of D-P differs
def cut_drill(desig, d, p):
    """Practical tap-drill size: D - P rounded half-up to 0.1 mm (standard drill sizes), DIN 336 overrides."""
    if desig in DIN336_OVERRIDE: return DIN336_OVERRIDE[desig]
    return math.floor((d - p) * 10 + 0.5 + 1e-9) / 10
THREAD_INFO = {}
for d, p in COARSE.items():
    THREADS.append((tdesig(d, p, True), d, p, "coarse", cut_drill(tdesig(d, p, True), d, p), form_drill(d, p), "6H", "ISO-261-262"))
    THREAD_INFO[tdesig(d, p, True)] = (d, p, "coarse")
for d, p in FINE:
    THREADS.append((tdesig(d, p, False), d, p, "fine", cut_drill(tdesig(d, p, False), d, p), form_drill(d, p), "6H", "ISO-261-262"))
    THREAD_INFO[tdesig(d, p, False)] = (d, p, "fine")

FAST = table("fastener_holes", ["thread", "clearance_fine_mm", "clearance_medium_mm", "clearance_coarse_mm", "cbore_dia_mm", "head_height_mm", "csk_dia_90deg_mm", "source_id"])
FASTENER = [("M3", 3.2, 3.4, 3.6, 6.5, 3, 6.72), ("M4", 4.3, 4.5, 4.8, 8.0, 4, 8.96), ("M5", 5.3, 5.5, 5.8, 10.0, 5, 11.2),
            ("M6", 6.4, 6.6, 7.0, 11.0, 6, 13.44), ("M8", 8.4, 9.0, 10.0, 15.0, 8, 17.92), ("M10", 10.5, 11.0, 12.0, 18.0, 10, 22.4),
            ("M12", 13.0, 13.5, 14.5, 20.0, 12, 26.88), ("M16", 17.0, 17.5, 18.5, 26.0, 16, 33.6), ("M20", 21.0, 22.0, 24.0, 33.0, 20, 40.32),
            ("M24", 25.0, 26.0, 28.0, 40.0, 24, None)]
for r in FASTENER: FAST.append(r + ("ISO-273-4762",))

REAM = table("ream_allowances", ["dia_over_mm", "dia_upto_mm", "material_scope", "allowance_min_mm", "allowance_max_mm", "source_id"])
for lo, hi, a, b in [(0, 6, 0.1, 0.2), (6, 10, 0.2, 0.2), (10, 16, 0.2, 0.3), (16, 25, 0.3, 0.3), (25, 40, 0.3, 0.4), (40, 60, 0.4, 0.5)]:
    REAM.append((lo, hi, "general", a, b, "HARTNER-REAMERS"))
for lo, hi, a, b in [(0, 6, 0.1, 0.2), (6, 10, 0.2, 0.2), (10, 16, 0.2, 0.2), (16, 25, 0.2, 0.2), (25, 40, 0.3, 0.3), (40, 60, 0.3, 0.3)]:
    REAM.append((lo, hi, "hardened_H", a, b, "HARTNER-REAMERS"))
def ream_predrill(D):
    for lo, hi, a, b in [(0, 6, 0.1, 0.2), (6, 10, 0.2, 0.2), (10, 16, 0.2, 0.3), (16, 25, 0.3, 0.3), (25, 40, 0.3, 0.4)]:
        if lo < D <= hi: return math.floor((D - (a + b) / 2) * 10 + 1e-9) / 10
    return round(D - 0.4, 1)

# =====================================================================
# D. tools
# =====================================================================
SUB = table("tool_substrates", ["substrate_code", "name", "description", "iso513_code"])
SUB.extend([
    ("HSS", "High-speed steel", "Conventional HSS (M2). Cheap, tough, low speed.", "HS"),
    ("HSS-E", "Cobalt high-speed steel", "HSS with ~5 % Co (M35/M42); better hot hardness than HSS.", "HS"),
    ("HSS-E-PM", "Powder-metallurgy HSS-E", "Powder-metallurgy cobalt HSS; standard for production taps.", "HS"),
    ("HM", "Cemented carbide (coated)", "Tungsten-carbide; usually PVD/CVD coated (TiAlN, AlCrN, TiCN/Al2O3).", "HC"),
    ("HM-UNCOATED", "Cemented carbide (uncoated / polished)", "Sharp polished carbide for aluminium and non-ferrous.", "HW"),
    ("CERMET", "Cermet", "TiC/TiN-based; finishing steel with excellent surface finish.", "HT"),
    ("CBN", "Cubic boron nitride", "For hardened steel 45-65 HRC and chilled cast iron.", "BN"),
    ("PCD", "Polycrystalline diamond", "For high-Si aluminium, composites, non-ferrous; not for steel.", "DP"),
])

TT = table("tool_types", ["tool_type", "name", "category", "machine_kind", "is_insert", "is_holder", "standard_refs", "key_params", "cutting_family", "description"])
TOOL_TYPES = [
    # holemaking
    ("DRILL_HSS", "Twist drill, HSS / HSS-E", "holemaking", "both", False, False, "DIN 338 / ISO 235", ["DC", "LU", "OAL", "SIG"], "DRILL_HSS", "General-purpose jobber drill; low cost, external coolant."),
    ("DRILL_SOLID_CARBIDE", "Solid carbide drill", "holemaking", "both", False, False, "DIN 6537 K/L, DIN 6535 HA", ["DC", "LU", "DCON", "SIG", "TCHA"], "DRILL_CARBIDE", "Coated solid carbide drill, 3xD / 5xD; holds ~H9 without spot drilling."),
    ("DRILL_DEEP_HOLE", "Solid carbide deep-hole drill (>5xD)", "holemaking", "both", False, False, None, ["DC", "LU", "DCON", "TCHA"], "DRILL_CARBIDE_DEEP", "8xD-30xD, internal coolant; needs a pilot hole."),
    ("DRILL_STEP_CHAMFER", "Solid carbide step / chamfer drill", "holemaking", "both", False, False, None, ["DC", "LU", "DCON"], "DRILL_CARBIDE", "Drills and chamfers (or counterbores) in one pass."),
    ("DRILL_EXCH_TIP_BODY", "Exchangeable-tip drill body", "holemaking", "both", False, True, None, ["DCN", "DCX", "LU", "DCON"], None, "Steel drill body carrying a replaceable carbide tip."),
    ("DRILL_EXCH_TIP", "Exchangeable drill tip", "holemaking", "both", True, False, None, ["DC", "SSC"], "DRILL_CARBIDE", "Replaceable carbide tip for exchangeable-tip drill bodies."),
    ("DRILL_INDEXABLE", "Indexable insert drill (U-drill)", "holemaking", "both", False, True, None, ["DC", "LU", "DCON"], "DRILL_INDEXABLE", "Ø16-60, 2-5xD, two inserts; lower hole quality (~IT12) but cheap per hole."),
    ("DRILL_INSERT", "Insert for indexable drill", "holemaking", "both", True, False, "ISO 1832", ["IC", "S", "RE"], "DRILL_INDEXABLE", "Insert for U-drills."),
    ("SPOT_DRILL", "NC spot drill", "holemaking", "both", False, False, None, ["DC", "SIG"], "SPOT_DRILL", "90° carbide spot drill: starts holes and pre-chamfers them."),
    ("CENTRE_DRILL", "Centre drill", "holemaking", "both", False, False, "DIN 333 form A", ["DC", "SIG"], "CENTRE_DRILL", "60° centre holes for tailstock support on lathes."),
    ("REAMER", "Machine reamer", "holemaking", "both", False, False, "DIN 212 / DIN 8093", ["DC", "LU", "TCHA"], "REAMER", "Finishes pre-drilled holes to H7 with good finish."),
    ("COUNTERSINK", "Countersink 90°", "holemaking", "both", False, False, "DIN 335 C", ["DC", "SIG"], "COUNTERSINK_HSS", "Countersinks for flat-head screws and edge breaks."),
    ("COUNTERBORE", "Counterbore with pilot", "holemaking", "milling", False, False, "DIN 373", ["DC", "pilot"], "COUNTERSINK_HSS", "Counterbores seats for socket-head cap screws."),
    ("BORING_HEAD", "Rotating boring head (milling)", "boring", "milling", False, True, None, ["DCN", "DCX", "DCON"], "BORING_HEAD", "Adjustable fine or twin-cutter rough boring head for VMC/HMC."),
    # threading
    ("TAP_SPIRAL_POINT", "Machine tap, spiral point (gun nose)", "threading", "both", False, False, "DIN 371 / DIN 376 / DIN 374", ["TDZ", "TP", "TCTR", "DCON"], "TAP_HSSE", "Pushes chips forward: THROUGH holes."),
    ("TAP_SPIRAL_FLUTE", "Machine tap, spiral flute", "threading", "both", False, False, "DIN 371 / DIN 376 / DIN 374", ["TDZ", "TP", "TCTR", "DCON"], "TAP_HSSE", "Lifts chips out: BLIND holes."),
    ("TAP_STRAIGHT_FLUTE", "Machine tap, straight flute", "threading", "both", False, False, "DIN 371 / DIN 376", ["TDZ", "TP", "TCTR", "DCON"], "TAP_HSSE", "For short-chipping materials (cast iron, brass)."),
    ("TAP_FORMING", "Thread-forming (roll) tap", "threading", "both", False, False, "DIN 2174", ["TDZ", "TP", "TCTR"], "TAP_FORMING", "No chips; ductile materials only; larger pre-drill (D - P/2)."),
    ("THREAD_MILL", "Solid carbide thread mill", "threading", "milling", False, False, None, ["DC", "TP", "LU"], "THREAD_MILL", "Helical interpolation; one tool covers all diameters with the same pitch; works in hardened steel."),
    ("THREAD_TURN_HOLDER_EXT", "External threading holder (laydown)", "threading", "turning", False, True, "ISO 6261 style", ["insert size"], None, "Holds laydown threading inserts for OD threads."),
    ("THREAD_TURN_BAR_INT", "Internal threading bar (laydown)", "threading", "turning", False, True, "ISO 6261 style", ["insert size", "DMIN"], None, "Holds laydown threading inserts for ID threads."),
    ("THREAD_INSERT", "Threading insert (laydown, full profile)", "threading", "turning", True, False, "ISO 6261 style", ["TP", "IC"], "THREAD_TURN", "Full-profile 60° ISO metric threading insert for one pitch."),
    # milling
    ("END_MILL_SQUARE", "Solid end mill, square", "milling", "milling", False, False, "DIN 6527 / DIN 844", ["DC", "APMX", "NOF", "DCON"], "ENDMILL", "Square-end mill for slots, pockets, contours, shoulders."),
    ("END_MILL_CORNER_RADIUS", "Solid end mill, corner radius", "milling", "milling", False, False, "DIN 6527", ["DC", "RE", "APMX", "NOF"], "ENDMILL", "Stronger corners; leaves a fillet."),
    ("END_MILL_BALL", "Solid end mill, ball nose", "milling", "milling", False, False, None, ["DC", "RE", "APMX"], "ENDMILL", "3D surfaces and fillets."),
    ("END_MILL_ROUGHING", "Solid roughing end mill (chipbreaker)", "milling", "milling", False, False, None, ["DC", "APMX", "NOF"], "ENDMILL", "Serrated edges for high metal removal."),
    ("END_MILL_PROFILE_SPECIAL", "Special profile end mill (barrel, conical ball)", "milling", "milling", False, False, None, ["DC", "RE", "APMX"], "ENDMILL", "5-axis profiling tools (barrel / circle-segment)."),
    ("CHAMFER_MILL", "Chamfer / spot mill 90°", "milling", "milling", False, False, None, ["DC", "SIG"], "CHAMFER_MILL", "Edge chamfers, deburring, spotting."),
    ("MILL_SHOULDER_CUTTER", "Indexable square-shoulder milling cutter", "milling", "milling", False, True, None, ["DC", "APMX", "DCON", "ZEFP"], None, "90° cutter body (end-mill or shell type) for shoulders, faces, slots."),
    ("FACE_MILL_CUTTER", "Indexable face milling cutter", "milling", "milling", False, True, None, ["DC", "APMX", "KAPR", "DCON"], None, "45°/65° face mill body for large flat faces."),
    ("MILL_PROFILE_CUTTER", "Indexable profile / high-feed cutter", "milling", "milling", False, True, None, ["DC", "APMX", "DCON"], None, "Round-insert, profile or high-feed cutter body."),
    ("MILL_INSERT", "Milling insert", "milling", "milling", True, False, "ISO 1832 / vendor", ["IC", "S", "RE", "APMX"], "MILL_INSERT", "Indexable insert for milling cutters."),
    # turning
    ("TURN_HOLDER_EXT", "External turning holder", "turning", "turning", False, True, "ISO 5608", ["H", "B", "KAPR", "insert interface"], None, "Shank tool holding a turning insert."),
    ("TURN_INSERT_NEG", "Turning insert, negative (double-sided)", "turning", "turning", True, False, "ISO 1832", ["IC", "S", "RE", "chipbreaker"], "TURN_INSERT", "0° clearance, up to 2x edges; roughing to finishing in rigid set-ups."),
    ("TURN_INSERT_POS", "Turning insert, positive (screw-clamped)", "turning", "turning", True, False, "ISO 1832", ["IC", "S", "RE", "chipbreaker"], "TURN_INSERT", "7° clearance; low forces, finishing, small bores, slender parts."),
    ("TURN_INSERT_CBN", "Turning insert, CBN tipped", "turning", "turning", True, False, "ISO 1832", ["IC", "RE"], "TURN_CBN", "Hard-part turning 45-65 HRC."),
    ("BORING_BAR", "Boring bar (internal turning)", "boring", "turning", False, True, "ISO 6261", ["DCON", "DMIN", "insert interface"], None, "Internal turning bar; min bore and overhang are key."),
    # grooving / parting
    ("GROOVE_PART_HOLDER", "Grooving / parting holder or blade", "grooving_parting", "turning", False, True, None, ["CW", "CDX"], None, "External grooving and parting off; CDX sets max cut depth."),
    ("GROOVE_HOLDER_INT", "Internal grooving bar", "grooving_parting", "turning", False, True, None, ["CW", "CDX", "DMIN"], None, "Internal grooves (circlip grooves, undercuts)."),
    ("GROOVE_PART_INSERT", "Grooving / parting insert", "grooving_parting", "turning", True, False, None, ["CW", "RE"], "GROOVE_PART", "Insert of a given cutting width."),
    # holding
    ("HOLDER_COLLET_CHUCK", "Collet chuck (ER)", "holding", "both", False, True, "DIN 6499 / ISO 15488", ["clamp range"], None, "Holds round-shank tools within the collet range."),
    ("HOLDER_SIDE_LOCK", "Side-lock (Weldon) holder", "holding", "milling", False, True, "DIN 1835 B", ["DCONWS"], None, "Rigid holder for flatted shanks (end mills, U-drills)."),
    ("HOLDER_SHELL_ARBOR", "Shell mill arbor", "holding", "milling", False, True, "DIN 6357", ["arbor dia"], None, "Mounts face / shell mills."),
    ("HOLDER_TAPPING", "Tapping chuck", "holding", "both", False, True, None, ["thread range"], None, "Float / synchro tapping chuck with tap collets."),
    ("HOLDER_LATHE_SLEEVE", "Lathe turret boring-bar holder / sleeve", "holding", "turning", False, True, None, ["bore dia"], None, "Holds boring bars, drills and threading bars in a lathe turret."),
    ("HOLDER_ADAPTOR", "Adaptor / modular holder (HSK, Capto, BIG-PLUS)", "holding", "both", False, True, None, ["DCONMS", "DCONWS"], None, "Modular adaptors from vendor catalogues."),
]
for t in TOOL_TYPES:
    TT.append((t[0], t[1], t[2], t[3], t[4], t[5], t[6], pg_array(t[7]), t[8], t[9]))
TOOL_TYPE_SET = {t[0] for t in TOOL_TYPES}

TOOLS = table("tools", ["tool_code", "tool_type", "name", "origin", "vendor", "vendor_ordering_code", "product_family", "generic_equivalent",
                        "standard_ref", "substrate_code", "coating", "grade_class", "dc_mm", "dc_max_mm", "lu_mm", "apmx_mm", "oal_mm", "dcon_mm", "nof",
                        "re_mm", "sig_deg", "kapr_deg", "depth_ratio_max", "hole_tol_capability", "thread_designation", "tp_mm", "thread_class",
                        "min_thread_d_mm", "hole_type", "insert_iso_code", "insert_interface", "chipbreaker_class", "cw_mm", "hand", "shank_h_mm",
                        "shank_b_mm", "min_bore_mm", "machine_interface", "clamp_min_mm", "clamp_max_mm", "coolant_through", "dimension_basis",
                        "params", "source_id", "source_page", "is_active"])
TOOL_COLS = TABLES["tools"][0]
SUIT = table("tool_material_suitability", ["tool_code", "iso_group", "rating"])
tool_index = {}
def add_tool(**kw):
    row = {c: None for c in TOOL_COLS}
    row.update(origin="generic_standard", source_id="DIN-TOOL-STANDARDS", is_active=True, params={})
    suit = kw.pop("suit", None)
    row.update(kw)
    assert row["tool_type"] in TOOL_TYPE_SET, row["tool_type"]
    assert row["tool_code"] not in tool_index, row["tool_code"]
    row["params"] = json.dumps(row["params"], sort_keys=True, ensure_ascii=False)
    tool_index[row["tool_code"]] = row
    TOOLS.append(tuple(row[c] for c in TOOL_COLS))
    if suit:
        for g, rating in suit.items():
            SUIT.append((row["tool_code"], g, {"F": "first_choice", "G": "good_choice", "X": "not_recommended"}[rating]))
    return row

def S(**kw): return kw   # suitability helper: S(P="F", M="G", ...)

# --- size series -----------------------------------------------------------------------------------
tap_drills = {cut_drill(k, v[0], v[1]) for k, v in THREAD_INFO.items() if v[0] <= 24}
ream_dias = [3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 25]
predrills = {ream_predrill(d) for d in ream_dias}
clearances = {r[2] for r in FASTENER}
half_mm = {x / 2 for x in range(2, 41)}                       # 1.0 .. 20.0 step 0.5
drill_sizes = sorted({round(x, 2) for x in half_mm | tap_drills | predrills | clearances if 1.0 <= x <= 20.0})

# DIN 338 jobber lengths (ISO 235-1): (d_over, d_upto, OAL l1, flute l2)
DIN338 = [(0.95, 1.06, 34, 12), (1.06, 1.18, 36, 14), (1.18, 1.32, 38, 16), (1.32, 1.50, 40, 18), (1.50, 1.70, 43, 20), (1.70, 1.90, 46, 22),
          (1.90, 2.12, 49, 24), (2.12, 2.36, 53, 27), (2.36, 2.65, 57, 30), (2.65, 3.00, 61, 33), (3.00, 3.35, 65, 36), (3.35, 3.75, 70, 39),
          (3.75, 4.25, 75, 43), (4.25, 4.75, 80, 47), (4.75, 5.30, 86, 52), (5.30, 6.00, 93, 57), (6.00, 6.70, 101, 63), (6.70, 7.50, 109, 69),
          (7.50, 8.50, 117, 75), (8.50, 9.50, 125, 81), (9.50, 10.60, 133, 87), (10.60, 11.80, 142, 94), (11.80, 13.20, 151, 101),
          (13.20, 14.00, 160, 108), (14.00, 15.00, 169, 114), (15.00, 16.00, 178, 120), (16.00, 17.00, 184, 125), (17.00, 18.00, 191, 130),
          (18.00, 19.00, 198, 135), (19.00, 20.00, 205, 140)]
def din338(d):
    for lo, hi, l1, l2 in DIN338:
        if lo < d <= hi: return l1, l2
    raise ValueError(d)
def din6535_shank(d):
    for lim, s in [(3, 3), (6, 6), (8, 8), (10, 10), (12, 12), (14, 14), (16, 16), (18, 18), (20, 20), (25, 25)]:
        if d <= lim: return s
    return 32

SUIT_HSS_DRILL = S(P="F", M="G", K="G", N="F", S="X", H="X")
SUIT_HM_DRILL = S(P="F", M="F", K="F", N="G", S="G", H="G")
for d in drill_sizes:
    l1, l2 = din338(d)
    add_tool(tool_code=f"DRL-HSSE-JOB-{fnum(d)}", tool_type="DRILL_HSS", name=f"HSS-E jobber drill Ø{d:g} DIN 338",
             standard_ref="DIN 338 / ISO 235-1", substrate_code="HSS-E", coating="TiN", dc_mm=d, lu_mm=l2, oal_mm=l1, dcon_mm=d,
             sig_deg=135, depth_ratio_max=round(l2 / d, 1), hole_tol_capability="H11", coolant_through=False,
             dimension_basis="standard_table", suit=SUIT_HSS_DRILL)
# DIN 345 Morse-taper-shank HSS drills above Ø20 (tap drills for M22-M30, clearance holes)
for d in sorted({20.5, 21.0, 22.0, 24.0, 25.0, 26.0, 26.5, 28.0, 30.0, 32.0}):
    mt = "MT2" if d <= 23.02 else "MT3"
    flute = 140 if d <= 23.02 else 155 if d <= 26.5 else 165
    add_tool(tool_code=f"DRL-HSS-MT-{fnum(d)}", tool_type="DRILL_HSS", name=f"HSS taper-shank drill Ø{d:g} DIN 345 ({mt})",
             standard_ref="DIN 345", substrate_code="HSS", dc_mm=d, lu_mm=flute, sig_deg=118, depth_ratio_max=round(flute / d, 1),
             hole_tol_capability="H11", coolant_through=False, machine_interface=mt, dimension_basis="nominal_rule",
             params={"shank": mt, "note": "flute length approximate"}, suit=SUIT_HSS_DRILL)
for d in [x for x in drill_sizes if x >= 3.0]:
    for ratio, din in [(3, "DIN 6537 K"), (5, "DIN 6537 L")]:
        add_tool(tool_code=f"DRL-HM-{ratio}XD-{fnum(d)}", tool_type="DRILL_SOLID_CARBIDE", name=f"Solid carbide drill Ø{d:g} {ratio}xD",
                 standard_ref=din, substrate_code="HM", coating="TiAlN", dc_mm=d, lu_mm=round(ratio * d, 1), dcon_mm=din6535_shank(d), sig_deg=140,
                 depth_ratio_max=ratio, hole_tol_capability="H9", coolant_through=(ratio == 5), dimension_basis="nominal_rule",
                 params={"note": "LU = nominal max drilling depth (ratio x D); OAL per manufacturer"}, suit=SUIT_HM_DRILL)
for d in [x for x in drill_sizes if 3.0 <= x <= 12.0]:
    add_tool(tool_code=f"DRL-HM-8XD-{fnum(d)}", tool_type="DRILL_DEEP_HOLE", name=f"Solid carbide deep-hole drill Ø{d:g} 8xD",
             substrate_code="HM", coating="TiAlN", dc_mm=d, lu_mm=round(8 * d, 1), dcon_mm=din6535_shank(d), sig_deg=140, depth_ratio_max=8,
             hole_tol_capability="H9", coolant_through=True, dimension_basis="nominal_rule", standard_ref=None, source_id="C2P-ASSUMPTION",
             params={"requires_pilot": True, "pilot_depth_xD": 2}, suit=S(P="F", M="F", K="F", N="G", S="G", H="X"))
for d in [3, 4, 6, 8, 10, 12, 16]:
    add_tool(tool_code=f"SPOT-HM-90-{fnum(d)}", tool_type="SPOT_DRILL", name=f"NC spot drill carbide Ø{d} 90°", substrate_code="HM",
             coating="TiAlN", dc_mm=d, dcon_mm=d, sig_deg=90, dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION",
             suit=S(P="F", M="F", K="F", N="F", S="G", H="G"))
for d1, d2, l in [(1.0, 3.15, 31.5), (1.6, 4.0, 35.5), (2.0, 5.0, 40), (2.5, 6.3, 45), (3.15, 8.0, 50), (4.0, 10.0, 56)]:
    add_tool(tool_code=f"CTR-HSS-A-{fnum(d1)}", tool_type="CENTRE_DRILL", name=f"Centre drill form A {d1:g}x{d2:g} DIN 333",
             standard_ref="DIN 333 A", substrate_code="HSS", dc_mm=d1, dcon_mm=d2, oal_mm=l, sig_deg=60, dimension_basis="standard_table",
             suit=S(P="F", M="G", K="F", N="F", S="X", H="X"))
# U-drills (indexable) and their SPMG inserts
UDRILL_INSERT = [(16, 19.99, "SPMG050204", "U-SP-05"), (20, 24.99, "SPMG060204", "U-SP-06"), (25, 31.99, "SPMG07T308", "U-SP-07"), (32, 41, "SPMG090408", "U-SP-09")]
def udrill_iface(d):
    for lo, hi, code, iface in UDRILL_INSERT:
        if lo <= d <= hi: return code, iface
for d in [16, 18, 20, 22, 25, 28, 30, 32, 35, 40]:
    for ratio in (2, 3):
        code, iface = udrill_iface(d)
        add_tool(tool_code=f"UDRL-{ratio}XD-{d:02d}", tool_type="DRILL_INDEXABLE", name=f"Indexable U-drill Ø{d} {ratio}xD ({code[:4]} inserts)",
                 substrate_code=None, dc_mm=d, lu_mm=ratio * d, dcon_mm=25 if d < 25 else 32, depth_ratio_max=ratio, hole_tol_capability="H12",
                 insert_interface=iface, coolant_through=True, dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION",
                 params={"inserts_per_tool": 2, "hole_tol_note": "typically 0/+0.3 mm"})
for lo, hi, code, iface in UDRILL_INSERT:
    for gc, suit in [("P25", S(P="F", K="G", M="G")), ("M30", S(M="F", P="G", S="G")), ("K20", S(K="F", P="G"))]:
        add_tool(tool_code=f"INS-{code}-{gc}", tool_type="DRILL_INSERT", name=f"U-drill insert {code} grade class {gc}", standard_ref="ISO 1832",
                 substrate_code="HM", coating="PVD/CVD", grade_class=gc, insert_iso_code=code, insert_interface=iface,
                 re_mm=int(code[-2:]) / 10, dimension_basis="standard_table", suit=suit)
# Reamers H7
for d in ream_dias:
    add_tool(tool_code=f"REAM-HSSE-H7-{fnum(d)}", tool_type="REAMER", name=f"Machine reamer HSS-E Ø{d} H7", standard_ref="DIN 212",
             substrate_code="HSS-E", dc_mm=d, dcon_mm=min(d, 16) if d < 20 else 16, hole_tol_capability="H7", nof=6 if d <= 10 else 8,
             lu_mm=round(max(10, 2.5 * d)), dimension_basis="nominal_rule", suit=S(P="F", M="G", K="F", N="F", S="X", H="X"))
    if d <= 20:
        add_tool(tool_code=f"REAM-HM-H7-{fnum(d)}", tool_type="REAMER", name=f"Solid carbide reamer Ø{d} H7", standard_ref="DIN 8093 (style)",
                 substrate_code="HM", coating="TiAlN", dc_mm=d, dcon_mm=din6535_shank(d), hole_tol_capability="H7", nof=6,
                 lu_mm=round(max(10, 3 * d)), coolant_through=d >= 6, dimension_basis="nominal_rule", suit=S(P="F", M="F", K="F", N="G", S="G", H="G"))
# Countersinks, chamfer mills, counterbores
for d, sh in [(6.3, 5), (8.3, 6), (10.4, 6), (12.4, 8), (16.5, 10), (20.5, 10), (25.0, 10)]:
    add_tool(tool_code=f"CSK-HSS-90-{fnum(d)}", tool_type="COUNTERSINK", name=f"Countersink 90° Ø{d:g} DIN 335 C", standard_ref="DIN 335 C",
             substrate_code="HSS", dc_mm=d, dcon_mm=sh, sig_deg=90, nof=3, dimension_basis="standard_table", suit=S(P="F", M="G", K="F", N="F"))
for d in [6, 8, 10, 12, 16]:
    add_tool(tool_code=f"CHM-HM-90-{fnum(d)}", tool_type="CHAMFER_MILL", name=f"Carbide chamfer mill Ø{d} 90°", substrate_code="HM",
             coating="TiAlN", dc_mm=d, dcon_mm=d, sig_deg=90, nof=4, dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION",
             suit=S(P="F", M="F", K="F", N="F", S="G", H="G"))
for thr, cl_f, cl_m, cl_c, cb, k, csk in FASTENER[:7]:
    add_tool(tool_code=f"CBORE-HSS-{thr}", tool_type="COUNTERBORE", name=f"Counterbore Ø{cb:g} with pilot Ø{cl_m:g} for {thr} SHCS",
             standard_ref="DIN 373", substrate_code="HSS", dc_mm=cb, dimension_basis="standard_table", thread_designation=thr,
             params={"pilot_mm": cl_m, "for_screw": f"ISO 4762 {thr}"}, suit=S(P="F", M="G", K="F", N="F"))
# Boring heads (milling)
add_tool(tool_code="BHEAD-FINE-08-50", tool_type="BORING_HEAD", name="Fine boring head Ø8-50 BT40 (0.002 mm adjust)", dc_mm=8, dc_max_mm=50,
         machine_interface="BT40", hole_tol_capability="H6", dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION", params={"adjust_mm": 0.002})
add_tool(tool_code="BHEAD-FINE-50-150", tool_type="BORING_HEAD", name="Fine boring head Ø50-150 BT40", dc_mm=50, dc_max_mm=150,
         machine_interface="BT40", hole_tol_capability="H6", dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION")
add_tool(tool_code="BHEAD-ROUGH-25-55", tool_type="BORING_HEAD", name="Twin-cutter rough boring head Ø25-55 BT40", dc_mm=25, dc_max_mm=55,
         machine_interface="BT40", hole_tol_capability="H10", dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION")
add_tool(tool_code="BHEAD-ROUGH-54-110", tool_type="BORING_HEAD", name="Twin-cutter rough boring head Ø54-110 BT40", dc_mm=54, dc_max_mm=110,
         machine_interface="BT40", hole_tol_capability="H10", dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION")

# --- taps ---------------------------------------------------------------------------------------------
TAP_DIMS = {"M3": (3.5, 56, "DIN 371"), "M4": (4.5, 63, "DIN 371"), "M5": (6.0, 70, "DIN 371"), "M6": (6.0, 80, "DIN 371"),
            "M8": (8.0, 90, "DIN 371"), "M10": (10.0, 100, "DIN 371"), "M12": (9.0, 110, "DIN 376"), "M14": (11.0, 110, "DIN 376"),
            "M16": (12.0, 110, "DIN 376"), "M20": (16.0, 140, "DIN 376"), "M24": (18.0, 160, "DIN 376")}
FINE_TAP_DIMS = {"M8x1": (6.0, 90), "M10x1": (7.0, 90), "M10x1.25": (7.0, 100), "M12x1.25": (9.0, 100), "M12x1.5": (9.0, 100),
                 "M14x1.5": (11.0, 100), "M16x1.5": (12.0, 100), "M20x1.5": (16.0, 125)}
tap_list = [(t, *TAP_DIMS[t], "standard_table") for t in TAP_DIMS] + [(t, s, l, "DIN 374", "nominal_rule") for t, (s, l) in FINE_TAP_DIMS.items()]
for thr, shank, oal, din, basis in tap_list:
    d, p, series = THREAD_INFO[thr]
    common = dict(substrate_code="HSS-E-PM", thread_designation=thr, tp_mm=p, dc_mm=d, thread_class="6H", dcon_mm=shank, oal_mm=oal,
                  nof=3, standard_ref=din, dimension_basis=basis)
    add_tool(tool_code=f"TAP-SP-{thr}", tool_type="TAP_SPIRAL_POINT", name=f"Spiral point tap {thr} 6H (through holes)", coating="TiN",
             hole_type="through", suit=S(P="F", M="G", N="G", K="X", S="X", H="X"), **common)
    add_tool(tool_code=f"TAP-SF-{thr}", tool_type="TAP_SPIRAL_FLUTE", name=f"Spiral flute tap {thr} 6H (blind holes)", coating="TiN",
             hole_type="blind", suit=S(P="F", M="G", N="F", K="X", S="X", H="X"), **common)
    if series == "coarse":
        add_tool(tool_code=f"TAP-ST-{thr}", tool_type="TAP_STRAIGHT_FLUTE", name=f"Straight flute tap {thr} 6H (cast iron / brass)",
                 coating="steam oxide", hole_type="both", suit=S(K="F", P="G", N="G", M="X", S="X", H="X"), **common)
        if d <= 16:
            add_tool(tool_code=f"TAP-FORM-{thr}", tool_type="TAP_FORMING", name=f"Thread-forming tap {thr} 6HX", coating="TiN",
                     hole_type="both", params={"pre_drill_mm": form_drill(d, p)}, suit=S(P="F", M="G", N="F", K="X", S="X", H="X"),
                     **{**common, "thread_class": "6HX", "nof": None})
# thread mills: one per pitch, covers threads >= min_thread_d with that pitch
for p, min_d, dc in [(0.5, 3, 2.4), (0.7, 4, 3.1), (0.8, 5, 3.9), (1.0, 6, 4.8), (1.25, 8, 6.2), (1.5, 10, 7.8), (1.75, 12, 9.4), (2.0, 14, 11.0), (2.5, 20, 14.0), (3.0, 24, 16.0)]:
    add_tool(tool_code=f"TMILL-HM-P{p:.2f}", tool_type="THREAD_MILL", name=f"Solid carbide thread mill pitch {p:g} (internal >= M{min_d})",
             substrate_code="HM", coating="TiAlN", dc_mm=dc, tp_mm=p, min_thread_d_mm=min_d, lu_mm=round(2 * min_d + 2, 1), dcon_mm=din6535_shank(dc),
             hole_type="both", nof=3 if dc < 6 else 4, dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION",
             suit=S(P="F", M="F", K="F", N="F", S="G", H="G"))

# --- end mills ----------------------------------------------------------------------------------------
EM_DIN6527 = {2: (6, 57, 7), 3: (6, 57, 8), 4: (6, 57, 11), 5: (6, 57, 13), 6: (6, 57, 13), 8: (8, 63, 19), 10: (10, 72, 22),
              12: (12, 83, 26), 16: (16, 92, 32), 20: (20, 104, 38), 25: (25, 121, 45)}
def em(code, ttype, name, d, nof, sub, coat, suit, re=None, rough=False):
    sh, oal, apmx = EM_DIN6527[d]
    add_tool(tool_code=code, tool_type=ttype, name=name, standard_ref="DIN 6527 K (style)" if sub.startswith("HM") else "DIN 844 K (style)",
             substrate_code=sub, coating=coat, dc_mm=d, apmx_mm=apmx, lu_mm=apmx, oal_mm=oal, dcon_mm=sh, nof=nof, re_mm=re,
             dimension_basis="nominal_rule", suit=suit)
for d in [2, 3, 4, 5, 6, 8, 10, 12, 16, 20]:
    em(f"EM-HM-2F-{fnum(d)}", "END_MILL_SQUARE", f"Carbide end mill 2-flute Ø{d}", d, 2, "HM", "TiAlN", S(N="F", P="G", M="G", K="G"))
for d in [4, 6, 8, 10, 12, 16, 20, 25]:
    em(f"EM-HM-3F-AL-{fnum(d)}", "END_MILL_SQUARE", f"Carbide end mill 3-flute for aluminium Ø{d} (polished)", d, 3, "HM-UNCOATED", "uncoated/ZrN", S(N="F", P="X", M="X", K="X", S="X", H="X"))
for d in [2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 25]:
    em(f"EM-HM-4F-{fnum(d)}", "END_MILL_SQUARE", f"Carbide end mill 4-flute Ø{d} (steel/stainless)", d, 4, "HM", "AlTiN", S(P="F", M="F", K="F", S="F", H="G", N="G"))
for d in [6, 8, 10, 12, 16, 20]:
    r = 0.5 if d <= 10 else 1.0
    em(f"EM-HM-4F-R{r:g}-{fnum(d)}", "END_MILL_CORNER_RADIUS", f"Carbide end mill 4-flute Ø{d} R{r:g}", d, 4, "HM", "AlTiN", S(P="F", M="F", K="F", S="F", H="F", N="G"), re=r)
for d in [2, 3, 4, 6, 8, 10, 12, 16]:
    em(f"EM-HM-BALL-{fnum(d)}", "END_MILL_BALL", f"Carbide ball nose end mill Ø{d} (R{d/2:g})", d, 2, "HM", "AlTiN", S(P="F", M="F", K="F", H="F", N="G", S="G"), re=d / 2)
for d in [6, 8, 10, 12, 16, 20, 25]:
    em(f"EM-HM-ROUGH-{fnum(d)}", "END_MILL_ROUGHING", f"Carbide roughing end mill 4-flute Ø{d}", d, 4, "HM", "AlTiN", S(P="F", M="F", K="F", S="G", N="G"))
for d in [4, 5, 6, 8, 10, 12, 16, 20, 25]:
    em(f"EM-HSSE-4F-{fnum(d)}", "END_MILL_SQUARE", f"HSS-Co end mill 4-flute Ø{d}", d, 4, "HSS-E", "TiN", S(P="F", K="G", N="G", M="G", S="X", H="X"))

# --- indexable milling -----------------------------------------------------------------------------------
for d, iface, apmx, sh, z, kind in [(16, "AP-11", 10, 16, 2, "end"), (20, "AP-11", 10, 20, 2, "end"), (25, "AP-11", 10, 25, 3, "end"), (32, "AP-11", 10, 32, 4, "end"),
                                    (40, "AP-16", 15, 16, 3, "shell"), (50, "AP-16", 15, 22, 4, "shell"), (63, "AP-16", 15, 22, 5, "shell"), (80, "AP-16", 15, 27, 6, "shell")]:
    add_tool(tool_code=f"SHM-{d:03d}-{iface}", tool_type="MILL_SHOULDER_CUTTER", name=f"Square shoulder cutter Ø{d} 90° ({'APMT1135' if iface=='AP-11' else 'APMT1604'}), {kind} type",
             dc_mm=d, apmx_mm=apmx, dcon_mm=sh, nof=z, kapr_deg=90, insert_interface=iface, coolant_through=True,
             dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION", params={"mount": "cylindrical shank" if kind == "end" else "shell arbor"})
for d, sh, z in [(50, 22, 4), (63, 22, 5), (80, 27, 6), (100, 32, 7), (125, 40, 8)]:
    add_tool(tool_code=f"FCM-{d:03d}-SE-12", tool_type="FACE_MILL_CUTTER", name=f"Face mill Ø{d} 45° (SEKT1204 inserts)", dc_mm=d, apmx_mm=6,
             dcon_mm=sh, nof=z, kapr_deg=45, insert_interface="SE-12", dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION",
             params={"mount": "shell arbor"})
MILL_INSERTS = [("APMT1135PDER", "AP-11", 0.8, [("P25", S(P="F", K="G")), ("M30", S(M="F", P="G", S="G")), ("K20", S(K="F", P="G"))]),
                ("APKT1135PDFR-AL", "AP-11", 0.8, [("N10", S(N="F"))]),
                ("APMT1604PDER", "AP-16", 0.8, [("P25", S(P="F", K="G")), ("M30", S(M="F", P="G", S="G")), ("K20", S(K="F", P="G"))]),
                ("APKT1604PDFR-AL", "AP-16", 0.8, [("N10", S(N="F"))]),
                ("SEKT1204AFTN", "SE-12", None, [("P25", S(P="F", K="G")), ("M30", S(M="F", P="G")), ("K20", S(K="F", P="G"))]),
                ("SEKT1204AFFN-AL", "SE-12", None, [("N10", S(N="F"))])]
for code, iface, re_, grades in MILL_INSERTS:
    for gc, suit in grades:
        sub = "HM-UNCOATED" if gc == "N10" else "HM"
        add_tool(tool_code=f"INS-{code}-{gc}", tool_type="MILL_INSERT", name=f"Milling insert {code} grade class {gc}", standard_ref="ISO 1832",
                 substrate_code=sub, coating=None if gc == "N10" else "PVD", grade_class=gc, insert_iso_code=code, insert_interface=iface, re_mm=re_,
                 dimension_basis="standard_table", suit=suit)

# --- turning ----------------------------------------------------------------------------------------------
def iso_interface(code):
    """CNMG120408 -> 'C-N-12' ; CCMT09T304 -> 'C-C-09' ; VBMT160404 -> 'V-B-16'"""
    return f"{code[0]}-{code[1]}-{code[4:6]}"
NEG_INSERTS = [("CNMG", "12", "04", ["04", "08", "12"]), ("DNMG", "15", "04", ["04", "08"]), ("DNMG", "15", "06", ["04", "08", "12"]),
               ("WNMG", "08", "04", ["04", "08"]), ("TNMG", "16", "04", ["04", "08"]), ("SNMG", "12", "04", ["08", "12"]), ("VNMG", "16", "04", ["04", "08"])]
POS_INSERTS = [("CCMT", "09", "T3", ["04", "08"]), ("CCMT", "12", "04", ["04", "08"]), ("DCMT", "11", "T3", ["04", "08"]), ("VCMT", "16", "04", ["04", "08"]), ("TCMT", "16", "T3", ["04", "08"])]
NONFERROUS = [("CCGT", "09", "T3", ["04"]), ("DCGT", "11", "T3", ["04"]), ("VCGT", "16", "04", ["04"])]
CB_FOR_RADIUS = {"04": "F", "08": "M", "12": "R"}
GRADE_SUIT = {"P25": ("HM", "CVD", S(P="F", K="G", M="X")), "M25": ("HM", "CVD/PVD", S(M="F", P="G", S="G")),
              "K15": ("HM", "CVD", S(K="F", P="G")), "S15": ("HM", "PVD", S(S="F", M="G")),
              "N10": ("HM-UNCOATED", None, S(N="F")), "P10-CERMET": ("CERMET", None, S(P="F", M="G", K="G")), "H10-CBN": ("CBN", None, S(H="F", K="G"))}
def insert_rows(series, ttype, grades_for):
    for shape, size, thick, radii in series:
        for rad in radii:
            code = f"{shape}{size}{thick}{rad}"
            cb = CB_FOR_RADIUS[rad]
            for gc in grades_for(shape, rad):
                sub, coat, suit = GRADE_SUIT[gc]
                add_tool(tool_code=f"INS-{code}-{cb}-{gc}", tool_type=ttype, name=f"Turning insert {code} chipbreaker {cb} grade class {gc}",
                         standard_ref="ISO 1832", substrate_code=sub, coating=coat, grade_class=gc, insert_iso_code=code,
                         insert_interface=iso_interface(code), chipbreaker_class=cb, re_mm=int(rad) / 10, dimension_basis="standard_table",
                         params={"ic_code": size, "thickness_code": thick}, suit=suit)
insert_rows(NEG_INSERTS, "TURN_INSERT_NEG", lambda shape, rad: ["P25", "M25", "K15"] + (["S15"] if shape in ("CNMG", "DNMG", "VNMG") and rad != "12" else []))
insert_rows(POS_INSERTS, "TURN_INSERT_POS", lambda shape, rad: ["P25", "M25", "K15"] + (["P10-CERMET"] if rad == "04" else []) + (["S15"] if shape in ("CCMT", "DCMT") else []))
insert_rows(NONFERROUS, "TURN_INSERT_POS", lambda shape, rad: ["N10"])
for code in ["CNGA120408", "DNGA150408", "VNGA160408"]:
    sub, coat, suit = GRADE_SUIT["H10-CBN"]
    add_tool(tool_code=f"INS-{code}-CBN", tool_type="TURN_INSERT_CBN", name=f"CBN-tipped insert {code} (hard turning)", standard_ref="ISO 1832",
             substrate_code=sub, grade_class="H10", insert_iso_code=code, insert_interface=iso_interface(code), chipbreaker_class="F",
             re_mm=0.8, dimension_basis="standard_table", suit=suit)
# external holders ISO 5608
HOLDERS = [("PCLN", "C-N-12", 95, "12", ["2525M", "2020K"]), ("PDJN", "D-N-15", 93, "15", ["2525M", "2020K"]), ("PWLN", "W-N-08", 95, "08", ["2525M", "2020K"]),
           ("PTGN", "T-N-16", 91, "16", ["2525M"]), ("PSBN", "S-N-12", 75, "12", ["2525M"]), ("PVJN", "V-N-16", 93, "16", ["2525M"]),
           ("SCLC", "C-C-09", 95, "09", ["2525M", "2020K"]), ("SDJC", "D-C-11", 93, "11", ["2525M", "2020K"]), ("SVJC", "V-C-16", 93, "16", ["2525M"])]
for prefix, iface, kapr, size, shanks in HOLDERS:
    for sh in shanks:
        for hand in ("R", "L"):
            if sh == "2020K" and hand == "L": continue
            code = f"{prefix}{hand}{sh}{size}"
            hb = int(sh[:2])
            add_tool(tool_code=f"TH-{code}", tool_type="TURN_HOLDER_EXT", name=f"External turning holder {code} ({kapr}°)", standard_ref="ISO 5608",
                     insert_interface=iface, kapr_deg=kapr, hand=hand, shank_h_mm=hb, shank_b_mm=hb, machine_interface=f"{hb}x{hb}",
                     dimension_basis="standard_table", params={"iso5608_code": code})
# also accept CNMG-style 12 holders for positive C-C-12 (CCMT1204) -> separate screw holder
add_tool(tool_code="TH-SCLCR2525M12", tool_type="TURN_HOLDER_EXT", name="External turning holder SCLCR2525M12 (95°)", standard_ref="ISO 5608",
         insert_interface="C-C-12", kapr_deg=95, hand="R", shank_h_mm=25, shank_b_mm=25, machine_interface="25x25", dimension_basis="standard_table")
add_tool(tool_code="TH-STGCR2525M16", tool_type="TURN_HOLDER_EXT", name="External turning holder STGCR2525M16 (91°)", standard_ref="ISO 5608",
         insert_interface="T-C-16", kapr_deg=91, hand="R", shank_h_mm=25, shank_b_mm=25, machine_interface="25x25", dimension_basis="standard_table")
# boring bars
for code, iface, bar, dmin, kapr in [("S16Q-SCLCR09", "C-C-09", 16, 20, 95), ("S20R-SCLCR09", "C-C-09", 20, 25, 95), ("S20R-SDUCR11", "D-C-11", 20, 25, 93),
                                     ("S25T-SDUCR11", "D-C-11", 25, 32, 93), ("S25T-SVUCR16", "V-C-16", 25, 32, 93), ("S32U-PCLNR12", "C-N-12", 32, 40, 95),
                                     ("S40V-PDUNR15", "D-N-15", 40, 50, 93), ("S12M-SCLCR06", "C-C-06", 12, 16, 95)]:
    add_tool(tool_code=f"BB-{code}", tool_type="BORING_BAR", name=f"Boring bar {code} (min bore Ø{dmin})", standard_ref="ISO 6261",
             insert_interface=iface, dcon_mm=bar, min_bore_mm=dmin, kapr_deg=kapr, hand="R", coolant_through=True,
             dimension_basis="nominal_rule", params={"max_overhang_steel_xD": 4})
for code in ["CCMT060204"]:
    for gc in ["P25", "M25"]:
        sub, coat, suit = GRADE_SUIT[gc]
        add_tool(tool_code=f"INS-{code}-F-{gc}", tool_type="TURN_INSERT_POS", name=f"Turning insert {code} chipbreaker F grade class {gc}",
                 standard_ref="ISO 1832", substrate_code=sub, coating=coat, grade_class=gc, insert_iso_code=code, insert_interface="C-C-06",
                 chipbreaker_class="F", re_mm=0.4, dimension_basis="standard_table", suit=suit)
# grooving / parting (MGMN style generic system)
for w in [2, 3, 4, 5]:
    add_tool(tool_code=f"GH-MGEHR2525-{w}", tool_type="GROOVE_PART_HOLDER", name=f"External grooving/parting holder MGEHR2525-{w}",
             insert_interface=f"MG-{w}", cw_mm=w, hand="R", shank_h_mm=25, shank_b_mm=25, machine_interface="25x25",
             dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION", params={"CDX_mm": 20, "max_partoff_dia_mm": 40})
    for gc, suit in [("P30", S(P="F", M="G", K="G", N="G")), ("M30", S(M="F", P="G", S="G"))]:
        add_tool(tool_code=f"INS-MGMN{w}00-{gc}", tool_type="GROOVE_PART_INSERT", name=f"Grooving/parting insert MGMN{w}00 width {w} grade class {gc}",
                 substrate_code="HM", coating="PVD", grade_class=gc, cw_mm=w, insert_interface=f"MG-{w}", re_mm=0.2 if w <= 3 else 0.4,
                 dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION", suit=suit)
for w in [3, 4]:
    add_tool(tool_code=f"GH-BLADE26-{w}", tool_type="GROOVE_PART_HOLDER", name=f"Parting blade 26 mm with holder, width {w} (deep parting)",
             insert_interface=f"MG-{w}", cw_mm=w, machine_interface="25x25", dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION",
             params={"CDX_mm": 32 if w == 3 else 40, "max_partoff_dia_mm": 64 if w == 3 else 80})
add_tool(tool_code="GH-MGIVR2520-3", tool_type="GROOVE_HOLDER_INT", name="Internal grooving bar MGIVR2520-3 (min bore Ø25)", insert_interface="MG-3",
         cw_mm=3, dcon_mm=25, min_bore_mm=25, dimension_basis="nominal_rule", source_id="C2P-ASSUMPTION", params={"CDX_mm": 4})
# threading (laydown)
for p in [1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0]:
    add_tool(tool_code=f"INS-16ER-{p:.2f}ISO", tool_type="THREAD_INSERT", name=f"External threading insert 16ER {p:g} ISO (full profile)",
             substrate_code="HM", coating="PVD", grade_class="P25/M25", tp_mm=p, insert_interface="THR-16-E", dimension_basis="standard_table",
             params={"profile": "ISO metric 60° full form"}, suit=S(P="F", M="F", K="F", N="G", S="G"))
for p in [1.0, 1.25, 1.5, 1.75, 2.0]:
    add_tool(tool_code=f"INS-11IR-{p:.2f}ISO", tool_type="THREAD_INSERT", name=f"Internal threading insert 11IR {p:g} ISO",
             substrate_code="HM", coating="PVD", grade_class="P25/M25", tp_mm=p, insert_interface="THR-11-I", dimension_basis="standard_table",
             suit=S(P="F", M="F", K="F", N="G", S="G"))
    add_tool(tool_code=f"INS-16IR-{p:.2f}ISO", tool_type="THREAD_INSERT", name=f"Internal threading insert 16IR {p:g} ISO",
             substrate_code="HM", coating="PVD", grade_class="P25/M25", tp_mm=p, insert_interface="THR-16-I", dimension_basis="standard_table",
             suit=S(P="F", M="F", K="F", N="G", S="G"))
add_tool(tool_code="THH-SER2525M16", tool_type="THREAD_TURN_HOLDER_EXT", name="External threading holder SER2525M16", insert_interface="THR-16-E",
         hand="R", shank_h_mm=25, shank_b_mm=25, machine_interface="25x25", dimension_basis="standard_table")
add_tool(tool_code="THB-SNR0016Q11", tool_type="THREAD_TURN_BAR_INT", name="Internal threading bar SNR0016Q11 (threads >= M16)", insert_interface="THR-11-I",
         dcon_mm=16, min_bore_mm=13, min_thread_d_mm=16, hand="R", dimension_basis="nominal_rule")
add_tool(tool_code="THB-SNR0025S16", tool_type="THREAD_TURN_BAR_INT", name="Internal threading bar SNR0025S16 (threads >= M30)", insert_interface="THR-16-I",
         dcon_mm=25, min_bore_mm=26, min_thread_d_mm=30, hand="R", dimension_basis="nominal_rule")
# holding tools
add_tool(tool_code="HLD-BT40-ER32", tool_type="HOLDER_COLLET_CHUCK", name="BT40 ER32 collet chuck (Ø2-20)", machine_interface="BT40", clamp_min_mm=2, clamp_max_mm=20, dimension_basis="standard_table")
add_tool(tool_code="HLD-BT40-ER16", tool_type="HOLDER_COLLET_CHUCK", name="BT40 ER16 collet chuck (Ø1-10)", machine_interface="BT40", clamp_min_mm=1, clamp_max_mm=10, dimension_basis="standard_table")
for d in [6, 8, 10, 12, 16, 20, 25, 32]:
    add_tool(tool_code=f"HLD-BT40-SL-{d:02d}", tool_type="HOLDER_SIDE_LOCK", name=f"BT40 side-lock holder Ø{d}", machine_interface="BT40", clamp_min_mm=d, clamp_max_mm=d, dimension_basis="standard_table")
for d in [16, 22, 27, 32, 40]:
    add_tool(tool_code=f"HLD-BT40-FMB{d}", tool_type="HOLDER_SHELL_ARBOR", name=f"BT40 shell mill arbor FMB{d}", machine_interface="BT40", clamp_min_mm=d, clamp_max_mm=d, dimension_basis="standard_table")
add_tool(tool_code="HLD-BT40-TAP-M3M12", tool_type="HOLDER_TAPPING", name="BT40 tapping chuck M3-M12", machine_interface="BT40", clamp_min_mm=3.5, clamp_max_mm=10, dimension_basis="nominal_rule", params={"thread_range": "M3-M12"})
add_tool(tool_code="HLD-BT40-TAP-M12M24", tool_type="HOLDER_TAPPING", name="BT40 tapping chuck M12-M24", machine_interface="BT40", clamp_min_mm=9, clamp_max_mm=18, dimension_basis="nominal_rule", params={"thread_range": "M12-M24"})
for d in [12, 16, 20, 25, 32]:
    add_tool(tool_code=f"HLD-LATHE-SLV40-{d:02d}", tool_type="HOLDER_LATHE_SLEEVE", name=f"Lathe turret boring holder Ø40 with sleeve Ø{d}", machine_interface="turret-40", clamp_min_mm=d, clamp_max_mm=d, dimension_basis="nominal_rule")
add_tool(tool_code="HLD-LATHE-ER32", tool_type="HOLDER_COLLET_CHUCK", name="Lathe turret ER32 holder (axial drilling/tapping, Ø2-20)", machine_interface="turret-40", clamp_min_mm=2, clamp_max_mm=20, dimension_basis="nominal_rule")

# =====================================================================
# D2. vendor tools from the Sandvik catalogue
# =====================================================================
generic_by_type_dc = defaultdict(list)
for code, row in tool_index.items():
    if row["dc_mm"] is not None: generic_by_type_dc[(row["tool_type"], float(row["dc_mm"]))].append(code)
generic_by_iso = defaultdict(list)
for code, row in tool_index.items():
    if row["insert_iso_code"]: generic_by_iso[row["insert_iso_code"]].append(code)

def fval(p, *keys):
    for k in keys:
        if k in p:
            try: return float(p[k]["v"].replace(",", "."))
            except ValueError: return None
    return None
def sval(p, *keys):
    for k in keys:
        if k in p: return p[k]["v"]
    return None

def classify(fam):
    f = fam.lower()
    rules = [
        ("deep hole drill", "DRILL_DEEP_HOLE"), ("step and chamfer drill", "DRILL_STEP_CHAMFER"), ("micro drill", "DRILL_SOLID_CARBIDE"),
        ("solid carbide drill", "DRILL_SOLID_CARBIDE"), ("de10, drill tip", "DRILL_EXCH_TIP"), ("exchangeable-tip drill", "DRILL_EXCH_TIP_BODY"),
        ("insert for drilling", "DRILL_INSERT"), ("coromant® u insert", "DRILL_INSERT"),
        ("cutting tap", "TAP_STRAIGHT_FLUTE"), ("orbital threading", "THREAD_MILL"),
        ("conical ball nose", "END_MILL_PROFILE_SPECIAL"), ("barrel", "END_MILL_PROFILE_SPECIAL"), ("edging", None),
        ("high feed side milling", "END_MILL_CORNER_RADIUS"), ("heavy duty milling", "END_MILL_CORNER_RADIUS"),
        ("coromill® dura", "END_MILL_SQUARE"), ("solid carbide head", None),
        ("insert for", None), ("inserts for", None), ("insert with", None),  # resolved below by section
        ("square shoulder milling cutter", "MILL_SHOULDER_CUTTER"), ("cutter for square shoulder", "MILL_SHOULDER_CUTTER"),
        ("tangential square shoulder", "MILL_SHOULDER_CUTTER"), ("long edge square shoulder", "MILL_SHOULDER_CUTTER"),
        ("face milling cutter", "FACE_MILL_CUTTER"), ("cutter for profile milling", "MILL_PROFILE_CUTTER"),
        ("internal boring bar", "BORING_BAR"), ("cutting unit for turning", "TURN_HOLDER_EXT"), ("cutting head for turning", "TURN_HOLDER_EXT"),
        ("rough boring", "BORING_HEAD"), ("fine boring", "BORING_HEAD"), ("tapping chuck", "HOLDER_TAPPING"),
        ("adaptor", "HOLDER_ADAPTOR"), ("adapter", "HOLDER_ADAPTOR"), ("tool body", "HOLDER_ADAPTOR"), ("cartridge", "HOLDER_ADAPTOR"),
        ("shrink fit", "HOLDER_ADAPTOR"), ("cylindrical shank", "HOLDER_ADAPTOR"),
    ]
    for key, t in rules:
        if key in f: return "INSERT" if key in ("insert for", "inserts for", "insert with") else t
    return None

vendor_stats = defaultdict(int)
skipped = defaultdict(int)
for line in (gzip.open(args.sandvik, "rt", encoding="utf-8") if args.sandvik.endswith(".gz") else open(args.sandvik, encoding="utf-8")):
    r = json.loads(line)
    if r["unit_system"] != "metric": continue
    fam = r["family"].replace("mate- rials", "materials").replace("​", "").strip()
    ttype = classify(fam)
    sec = r["section"].lower()
    if ttype == "INSERT":
        if "bar peeling" in fam.lower(): ttype = None
        elif "turning tools" in sec or "coroturn" in fam.lower():
            ttype = "TURN_INSERT_POS" if re.match(r"^[A-Z][BCEP]", r["ordering_code"]) else "TURN_INSERT_NEG"
        elif "parting" in sec or "corocut" in fam.lower(): ttype = "GROOVE_PART_INSERT"
        elif "milling" in sec or "coromill" in fam.lower(): ttype = "MILL_INSERT"
        else: ttype = None
    if not ttype:
        skipped[fam] += 1; continue
    p = r["params"]
    oc = r["ordering_code"]
    code = "SV-" + re.sub(r"\s+", "", oc)
    if code in tool_index:
        code = f"{code}-P{r['page_printed']}"
        if code in tool_index: skipped["duplicate"] += 1; continue
    dc = fval(p, "DC", "DC_1", "DCN")
    if dc is None and ttype.startswith("END_MILL"):
        m = re.search(r"-(\d{4})-", oc)
        if m: dc = int(m.group(1)) / 100
    lu = fval(p, "LU")
    row = dict(tool_code=code, tool_type=ttype, origin="vendor", vendor="Sandvik Coromant", vendor_ordering_code=oc, product_family=fam,
               name=f"{fam.split(',')[0]} {oc}", dimension_basis="vendor_catalog", source_id="SANDVIK-2026-02",
               source_page=f"printed p.{r['page_printed']} (pdf p.{r['page_pdf']})", substrate_code="HM",
               dc_mm=dc, dc_max_mm=fval(p, "DCX"), lu_mm=lu, apmx_mm=fval(p, "APMX"), oal_mm=fval(p, "OAL", "LF", "LF_1"), dcon_mm=fval(p, "DCONMS", "DCONWS"),
               re_mm=fval(p, "RE"), sig_deg=fval(p, "SIG"), kapr_deg=fval(p, "KAPR", "KAPR_1", "KRINS"), hole_tol_capability=sval(p, "TCHA"),
               cw_mm=fval(p, "CW"), coolant_through=("CP" in "".join(p.keys())) or None)
    nof = fval(p, "NOF", "ZEFP")
    row["nof"] = int(nof) if nof else None
    if dc and lu and ttype.startswith("DRILL"): row["depth_ratio_max"] = round(lu / dc, 2)
    if ttype.startswith("TAP"):
        tp = fval(p, "TP")
        m = re.search(r"-M(\d+(?:\.\d+)?)(?:X[\d.]+)?$", oc)        # e.g. T100-PM104DA-M8X10 -> M8, pitch from TP
        if not m or tp is None: skipped["tap non-metric (UNC/UNF)"] += 1; continue
        d = float(m.group(1)); tdz = f"M{d:g}"
        coarse = COARSE.get(int(d)) == tp if d.is_integer() else (d == 7 and tp == 1.0)
        row.update(thread_designation=tdz if coarse else f"{tdz}x{tp:g}", tp_mm=tp, dc_mm=d, thread_class=sval(p, "TCTR"), hole_type="both",
                   substrate_code="HSS-E-PM", params={"PHD_mm": fval(p, "PHD"), "BSG": sval(p, "BSG")})
    if ttype == "THREAD_MILL":
        tp = fval(p, "TP")
        m = re.search(r"-M(\d+)$", oc)
        row.update(tp_mm=tp, min_thread_d_mm=float(m.group(1)) if m else None, hole_type="both")
    if ttype in ("TURN_INSERT_NEG", "TURN_INSERT_POS"):
        m = re.match(r"^([A-Z]{4})\s*(\w\w)\s*(\w\w)\s*(\w\w)(?:-(\w+))?", oc)
        if m:
            iso = "".join(m.group(1, 2, 3, 4))
            cb_code = m.group(5) or ""
            cb = "F" if re.search(r"F|L", cb_code) else "R" if "R" in cb_code else "M"
            row.update(insert_iso_code=iso, insert_interface=iso_interface(iso), chipbreaker_class=cb)
            row["_pref_grade"] = {"P": "P25", "M": "M25", "K": "K15", "N": "N10", "S": "S15", "H": "H10"}.get(cb_code[:1], "P25")
    if ttype == "MILL_INSERT":
        ssc = sval(p, "SSC")
        fam_key = re.search(r"CoroMill® (\w+)", fam)
        if ssc and fam_key: row["insert_interface"] = f"SV-{fam_key.group(1)}-{ssc[:2]}"
    if ttype in ("MILL_SHOULDER_CUTTER", "FACE_MILL_CUTTER", "MILL_PROFILE_CUTTER"):
        fam_key = re.search(r"CoroMill® (\w+)", fam)
        m = re.search(r"-(\d{2})[A-Z]{1,2}$", oc)
        if fam_key and m: row["insert_interface"] = f"SV-{fam_key.group(1)}-{m.group(1)}"
        row["substrate_code"] = None
    if ttype == "DRILL_EXCH_TIP":
        row["insert_interface"] = f"DE10-{sval(p, 'SSC')}"
    if ttype == "DRILL_EXCH_TIP_BODY":
        m = re.search(r"DE10-D\d{4}-(\d{3})", oc)
        row.update(insert_interface=f"DE10-{m.group(1)}" if m else None, dc_mm=fval(p, "DCN"), substrate_code=None)
    if ttype.startswith("HOLDER") or ttype in ("BORING_HEAD", "TURN_HOLDER_EXT", "BORING_BAR"):
        row["substrate_code"] = None
        if ttype == "BORING_HEAD": row.update(dc_mm=fval(p, "DCN"), dc_max_mm=fval(p, "DCX"))
        fl = fam.lower()
        row["machine_interface"] = "HSK" if "hsk" in fl else "Coromant Capto" if "capto" in fl else "BIG-PLUS CAT-V" if "cat-v" in fl else None
    grades = sorted({g["grade"] for g in r["grades"].values() if g.get("grade")})
    keep = {k: v["v"] for k, v in p.items()}
    if grades: keep["catalogue_grades"] = grades
    if r.get("row_labels"): keep["catalogue_labels"] = r["row_labels"]
    row["params"] = {**keep, **row.get("params", {})} if isinstance(row.get("params"), dict) else keep
    # generic equivalent
    eq = None
    if row.get("insert_iso_code"):
        pref = row.pop("_pref_grade", "P25")
        cands = [c for c in generic_by_iso.get(row["insert_iso_code"], []) if tool_index[c]["chipbreaker_class"] == row.get("chipbreaker_class")] or generic_by_iso.get(row["insert_iso_code"], [])
        cands = sorted(cands, key=lambda c: (tool_index[c]["grade_class"] or "").startswith(pref[:1]) is False)
        eq = cands[0] if cands else None
    elif ttype.startswith("TAP") and row.get("thread_designation"):
        eq = f"TAP-ST-{row['thread_designation']}" if f"TAP-ST-{row['thread_designation']}" in tool_index else None
    elif ttype == "THREAD_MILL" and row.get("tp_mm"):
        c = f"TMILL-HM-P{row['tp_mm']:.2f}"; eq = c if c in tool_index else None
    elif dc is not None:
        lookup_type = {"DRILL_STEP_CHAMFER": "DRILL_SOLID_CARBIDE", "END_MILL_PROFILE_SPECIAL": "END_MILL_BALL"}.get(ttype, ttype)
        cands = generic_by_type_dc.get((lookup_type, round(dc, 2)), [])
        if lookup_type == "DRILL_SOLID_CARBIDE" and row.get("depth_ratio_max"):
            cands = sorted(cands, key=lambda c: abs(float(tool_index[c]["depth_ratio_max"]) - row["depth_ratio_max"]))
        eq = cands[0] if cands else None
    row.pop("_pref_grade", None)
    row["generic_equivalent"] = eq
    row["suit"] = {g: ("F" if v == "first_choice" else "G") for g, v in r["suitability"].items()}
    add_tool(**row)
    vendor_stats[ttype] += 1

# =====================================================================
# E. process knowledge
# =====================================================================
FT = table("feature_types", ["feature_type", "name", "domain", "required_attributes", "optional_attributes", "description"])
FEATURES = [
    ("HOLE", "Plain hole", "both", ["diameter"], ["depth", "through", "it_grade", "ra", "position_tol"], "Drilled / reamed / bored round hole (not threaded). On a lathe use AXIAL_HOLE or ID_BORE."),
    ("THREADED_HOLE", "Tapped / threaded hole", "both", ["thread_designation"], ["depth", "through", "thread_class"], "Internal metric thread made by tapping or thread milling."),
    ("COUNTERBORED_HOLE", "Counterbored hole", "prismatic", ["thread_designation"], ["cbore_diameter", "cbore_depth", "hole_diameter", "hole_depth", "through"], "Clearance hole + flat-bottom seat for a socket-head cap screw."),
    ("COUNTERSUNK_HOLE", "Countersunk hole", "prismatic", ["diameter", "csk_diameter"], ["csk_angle"], "Hole with conical seat for flat-head screws."),
    ("CHAMFER_EDGE", "Edge chamfer / edge break", "both", ["size"], ["angle"], "Chamfer on an outside edge."),
    ("PLANAR_FACE", "Flat face", "prismatic", ["length", "width"], ["ra", "flatness"], "Machined flat surface (top face, datum face)."),
    ("POCKET", "Pocket (closed)", "prismatic", ["length", "width", "depth"], ["corner_radius", "ra", "floor_ra"], "Closed cavity milled from the top."),
    ("SLOT", "Slot / keyway", "prismatic", ["width", "depth", "length"], ["it_grade", "open"], "Straight slot or keyway."),
    ("STEP_SHOULDER", "Step / shoulder", "prismatic", ["depth", "width"], ["ra"], "Open step with a 90° wall."),
    ("PROFILE_2D", "Outside 2D profile", "prismatic", ["depth"], ["ra", "corner_radius"], "Periphery contour of a plate-type part."),
    ("SURFACE_3D", "3D freeform surface", "prismatic", [], ["ra", "min_concave_radius"], "Sculptured surface (moulds, blends)."),
    ("TURNED_FACE", "Turned face", "rotational", ["diameter"], ["ra"], "Facing on a lathe."),
    ("OD_CYLINDER", "External cylinder", "rotational", ["diameter", "length"], ["it_grade", "ra"], "Turned external diameter."),
    ("OD_PROFILE", "External profile (taper / radius / contour)", "rotational", ["max_diameter"], ["ra", "min_concave_radius"], "Contoured external turned surface."),
    ("ID_BORE", "Internal bore (turned)", "rotational", ["diameter", "depth"], ["it_grade", "ra", "through"], "Bore made by drilling and/or internal turning."),
    ("AXIAL_HOLE", "Axial hole on lathe", "rotational", ["diameter", "depth"], ["it_grade", "through"], "Hole on the spindle axis made with a stationary drill."),
    ("GROOVE_OD", "External groove / undercut", "rotational", ["width", "depth", "diameter"], ["ra"], "Circlip groove, O-ring groove, thread relief."),
    ("GROOVE_ID", "Internal groove", "rotational", ["width", "depth", "diameter"], [], "Internal circlip / O-ring groove."),
    ("THREAD_OD", "External thread (turned)", "rotational", ["thread_designation", "length"], ["thread_class"], "Single-point turned external thread."),
    ("THREAD_ID", "Internal thread on lathe", "rotational", ["thread_designation", "depth"], ["thread_class"], "Internal thread on the axis: tapped (small) or single-point (large)."),
    ("PART_OFF", "Part-off", "rotational", ["diameter"], [], "Cutting the finished part off the bar."),
]
for f in FEATURES: FT.append((f[0], f[1], f[2], pg_array(f[3]), pg_array(f[4]), f[5]))

OT = table("operation_types", ["operation", "name", "machine_kind", "outsourced_by_default", "description"])
OPS = [
    ("SPOT_DRILL", "Spot drilling", "both", False, "Locate and pre-chamfer a hole."),
    ("CENTRE_DRILL", "Centre drilling", "both", False, "60° centre for tailstock or drill start on lathe."),
    ("DRILL", "Drilling (machining centre)", "milling", False, "Twist / carbide drilling up to 5xD."),
    ("DRILL_DEEP", "Deep-hole drilling", "both", False, ">5xD with pilot hole, internal coolant, pecking as needed."),
    ("DRILL_INDEXABLE", "Indexable drilling", "both", False, "U-drill, Ø16 and up."),
    ("DRILL_LATHE", "Axial drilling on lathe", "turning", False, "Stationary drill in the turret, workpiece rotating."),
    ("GUN_DRILL", "Gun drilling", "external", True, ">12xD deep holes: special machine, usually outsourced."),
    ("REAM", "Reaming", "both", False, "Finish a pre-drilled hole to H7."),
    ("BORE_ROUGH", "Rough boring (milling)", "milling", False, "Twin-cutter boring head or helical interpolation."),
    ("BORE_FINISH", "Fine boring (milling)", "milling", False, "Single-point fine boring head, IT6-7."),
    ("HELICAL_INTERPOLATE", "Helical / circular interpolation", "milling", False, "End mill makes a hole larger than itself."),
    ("TAP", "Tapping (cutting tap)", "both", False, "Rigid or floating tapping."),
    ("TAP_FORM", "Thread forming", "both", False, "Forming tap; no chips; ductile material only."),
    ("THREAD_MILL", "Thread milling", "milling", False, "Helical thread milling."),
    ("COUNTERSINK", "Countersinking", "both", False, "Conical seat or hole chamfer."),
    ("CHAMFER_EDGE", "Edge chamfering / deburring", "both", False, "Chamfer outside edges with a chamfer mill, or on a lathe with a turning insert."),
    ("COUNTERBORE", "Counterboring", "milling", False, "Flat-bottom seat for screw heads."),
    ("FACE_MILL", "Face milling", "milling", False, "Large flat faces."),
    ("SHOULDER_MILL", "Shoulder milling", "milling", False, "90° steps and walls."),
    ("SLOT_MILL", "Slot milling", "milling", False, "Full-width slotting."),
    ("SLOT_FINISH", "Slot wall finishing", "milling", False, "Finish slot walls to tolerance with a smaller tool."),
    ("POCKET_ROUGH", "Pocket / adaptive roughing", "milling", False, "Bulk removal inside a pocket."),
    ("POCKET_FINISH", "Pocket finishing", "milling", False, "Finish walls and floor."),
    ("CONTOUR_ROUGH", "Contour roughing", "milling", False, "Rough outside profiles."),
    ("CONTOUR_FINISH", "Contour finishing", "milling", False, "Finish outside / inside profiles."),
    ("SURFACE_3D_FINISH", "3D surface finishing", "milling", False, "Ball-nose finishing of freeform surfaces."),
    ("TURN_FACE", "Facing", "turning", False, "Face the end of the part."),
    ("TURN_OD_ROUGH", "OD rough turning", "turning", False, "Bulk removal on outside diameters."),
    ("TURN_OD_FINISH", "OD finish turning", "turning", False, "Final outside diameter / profile."),
    ("TURN_ID_ROUGH", "ID rough boring (turning)", "turning", False, "Bulk removal inside bores."),
    ("TURN_ID_FINISH", "ID finish boring (turning)", "turning", False, "Final bore size."),
    ("GROOVE_OD", "External grooving", "turning", False, "Grooves, undercuts."),
    ("GROOVE_ID", "Internal grooving", "turning", False, "Internal grooves."),
    ("PART_OFF", "Parting off", "turning", False, "Cut part from bar."),
    ("THREAD_TURN_OD", "External thread turning", "turning", False, "Single-point external threading."),
    ("THREAD_TURN_ID", "Internal thread turning", "turning", False, "Single-point internal threading."),
    ("GRIND_CYL", "Cylindrical grinding", "external", True, "IT5-6 / Ra <= 0.4 on diameters: usually outsourced in a CNC job shop."),
    ("GRIND_SURFACE", "Surface grinding", "external", True, "Flatness < 0.01 mm / Ra <= 0.4 on faces."),
    ("HONE", "Honing", "external", True, "IT4-5 bores / Ra <= 0.2."),
    ("MANUAL_REVIEW", "Manual process-engineer review", "external", False, "No rule matched: a person must decide."),
]
OT.extend(OPS)
OPS_SET = {o[0] for o in OPS}
OTT = table("operation_tool_types", ["operation", "tool_type", "preference", "note"])
OP_TOOLS = {
    "SPOT_DRILL": [("SPOT_DRILL", None), ("CHAMFER_MILL", "chamfer mill can spot if centre-cutting tip")],
    "CENTRE_DRILL": [("CENTRE_DRILL", None), ("SPOT_DRILL", None)],
    "DRILL": [("DRILL_SOLID_CARBIDE", None), ("DRILL_HSS", "cheaper, ~IT11, needs spot drill"), ("DRILL_EXCH_TIP", "body + tip"), ("DRILL_STEP_CHAMFER", "when a chamfer is required in the same pass")],
    "DRILL_DEEP": [("DRILL_DEEP_HOLE", "needs pilot hole 1.5-2xD")],
    "DRILL_INDEXABLE": [("DRILL_INDEXABLE", "with DRILL_INSERT matched by insert_interface")],
    "DRILL_LATHE": [("DRILL_SOLID_CARBIDE", None), ("DRILL_HSS", None), ("DRILL_INDEXABLE", "U-drills can also bore-turn on a lathe")],
    "REAM": [("REAMER", None)],
    "BORE_ROUGH": [("BORING_HEAD", "twin-cutter head"), ("END_MILL_SQUARE", "helical interpolation")],
    "BORE_FINISH": [("BORING_HEAD", "fine boring head")],
    "HELICAL_INTERPOLATE": [("END_MILL_SQUARE", None), ("END_MILL_ROUGHING", None), ("MILL_SHOULDER_CUTTER", "large holes")],
    "TAP": [("TAP_SPIRAL_FLUTE", "blind holes"), ("TAP_SPIRAL_POINT", "through holes"), ("TAP_STRAIGHT_FLUTE", "cast iron / brass")],
    "TAP_FORM": [("TAP_FORMING", None)],
    "THREAD_MILL": [("THREAD_MILL", None)],
    "COUNTERSINK": [("COUNTERSINK", None), ("CHAMFER_MILL", None), ("SPOT_DRILL", "small chamfers")],
    "CHAMFER_EDGE": [("CHAMFER_MILL", None), ("TURN_INSERT_POS", "on a lathe"), ("TURN_INSERT_NEG", "on a lathe"), ("COUNTERSINK", None)],
    "COUNTERBORE": [("COUNTERBORE", "exact-size piloted tool"), ("END_MILL_SQUARE", "plunge or helical; dc <= counterbore dia")],
    "FACE_MILL": [("FACE_MILL_CUTTER", None), ("MILL_SHOULDER_CUTTER", None), ("END_MILL_SQUARE", "small faces")],
    "SHOULDER_MILL": [("MILL_SHOULDER_CUTTER", None), ("END_MILL_SQUARE", None), ("END_MILL_CORNER_RADIUS", None)],
    "SLOT_MILL": [("END_MILL_SQUARE", None), ("END_MILL_ROUGHING", None)],
    "SLOT_FINISH": [("END_MILL_SQUARE", None)],
    "POCKET_ROUGH": [("END_MILL_ROUGHING", None), ("END_MILL_SQUARE", None), ("END_MILL_CORNER_RADIUS", None)],
    "POCKET_FINISH": [("END_MILL_SQUARE", None), ("END_MILL_CORNER_RADIUS", None)],
    "CONTOUR_ROUGH": [("END_MILL_ROUGHING", None), ("MILL_SHOULDER_CUTTER", None), ("END_MILL_SQUARE", None)],
    "CONTOUR_FINISH": [("END_MILL_SQUARE", None), ("END_MILL_CORNER_RADIUS", None)],
    "SURFACE_3D_FINISH": [("END_MILL_BALL", None), ("END_MILL_PROFILE_SPECIAL", "5-axis")],
    "TURN_FACE": [("TURN_INSERT_NEG", "with TURN_HOLDER_EXT"), ("TURN_INSERT_POS", "with TURN_HOLDER_EXT")],
    "TURN_OD_ROUGH": [("TURN_INSERT_NEG", "with TURN_HOLDER_EXT"), ("TURN_INSERT_POS", "with TURN_HOLDER_EXT")],
    "TURN_OD_FINISH": [("TURN_INSERT_POS", "with TURN_HOLDER_EXT"), ("TURN_INSERT_NEG", "with TURN_HOLDER_EXT"), ("TURN_INSERT_CBN", "hardened parts")],
    "TURN_ID_ROUGH": [("TURN_INSERT_POS", "with BORING_BAR"), ("TURN_INSERT_NEG", "with BORING_BAR (large bores)")],
    "TURN_ID_FINISH": [("TURN_INSERT_POS", "with BORING_BAR"), ("TURN_INSERT_CBN", "hardened parts")],
    "GROOVE_OD": [("GROOVE_PART_INSERT", "with GROOVE_PART_HOLDER")],
    "GROOVE_ID": [("GROOVE_PART_INSERT", "with GROOVE_HOLDER_INT")],
    "PART_OFF": [("GROOVE_PART_INSERT", "with GROOVE_PART_HOLDER")],
    "THREAD_TURN_OD": [("THREAD_INSERT", "with THREAD_TURN_HOLDER_EXT")],
    "THREAD_TURN_ID": [("THREAD_INSERT", "with THREAD_TURN_BAR_INT")],
}
for op, lst in OP_TOOLS.items():
    for i, (t, note) in enumerate(lst, start=1): OTT.append((op, t, i, note))

PC = table("process_capability", ["operation", "it_best", "it_typical", "ra_best_um", "ra_typical_um", "note", "source_id"])
PC.extend([
    ("DRILL", 9, 11, 1.6, 3.2, "Modern solid-carbide drills hold H9 (Sandvik TCHA); HSS twist drills ~IT11-12", "MH-IT-GRADES"),
    ("DRILL_DEEP", 9, 10, 1.6, 3.2, "Carbide deep-hole drills: H9-JS9 per Sandvik catalogue", "SANDVIK-2026-02"),
    ("DRILL_INDEXABLE", 11, 12, 3.2, 6.3, "U-drill hole typically 0/+0.3 mm", "C2P-ASSUMPTION"),
    ("DRILL_LATHE", 9, 11, 1.6, 3.2, None, "MH-IT-GRADES"),
    ("REAM", 6, 7, 0.4, 0.8, "Machinery's Handbook range IT6-10; machine reamers are sized for H7", "MH-IT-GRADES"),
    ("BORE_ROUGH", 9, 11, 1.6, 3.2, None, "MH-IT-GRADES"),
    ("BORE_FINISH", 6, 7, 0.4, 0.8, "Fine / diamond boring IT5-7", "MH-IT-GRADES"),
    ("HELICAL_INTERPOLATE", 8, 9, 1.6, 3.2, None, "C2P-ASSUMPTION"),
    ("COUNTERBORE", 9, 11, 1.6, 3.2, None, "C2P-ASSUMPTION"),
    ("FACE_MILL", 7, 9, 0.8, 3.2, "Wiper inserts reach Ra ~0.8", "MH-IT-GRADES"),
    ("SHOULDER_MILL", 8, 10, 1.6, 3.2, None, "MH-IT-GRADES"),
    ("SLOT_MILL", 8, 10, 1.6, 3.2, None, "MH-IT-GRADES"),
    ("SLOT_FINISH", 7, 8, 0.8, 1.6, None, "C2P-ASSUMPTION"),
    ("POCKET_ROUGH", 10, 12, 3.2, 6.3, None, "MH-IT-GRADES"),
    ("POCKET_FINISH", 7, 8, 0.8, 1.6, None, "C2P-ASSUMPTION"),
    ("CONTOUR_ROUGH", 10, 12, 3.2, 6.3, None, "MH-IT-GRADES"),
    ("CONTOUR_FINISH", 7, 8, 0.8, 1.6, None, "C2P-ASSUMPTION"),
    ("SURFACE_3D_FINISH", 8, 9, 0.4, 1.6, None, "C2P-ASSUMPTION"),
    ("TURN_FACE", 7, 9, 0.8, 3.2, None, "SPRINGER-MACHINING-2025"),
    ("TURN_OD_ROUGH", 11, 12, 6.3, 12.5, "Rough turning IT12-14, Ra 6.3-25", "SPRINGER-MACHINING-2025"),
    ("TURN_OD_FINISH", 6, 7, 0.4, 1.6, "Fine turning IT6-7, Ra 0.2-1.6", "SPRINGER-MACHINING-2025"),
    ("TURN_ID_ROUGH", 11, 12, 6.3, 12.5, None, "SPRINGER-MACHINING-2025"),
    ("TURN_ID_FINISH", 7, 8, 0.8, 1.6, "Boring bars deflect: one grade worse than OD", "SPRINGER-MACHINING-2025"),
    ("GROOVE_OD", 8, 10, 1.6, 3.2, None, "C2P-ASSUMPTION"),
    ("GROOVE_ID", 9, 11, 1.6, 3.2, None, "C2P-ASSUMPTION"),
    ("GRIND_CYL", 5, 6, 0.1, 0.4, None, "MH-IT-GRADES"),
    ("GRIND_SURFACE", 5, 7, 0.2, 0.8, None, "MH-IT-GRADES"),
    ("HONE", 4, 5, 0.05, 0.2, None, "MH-IT-GRADES"),
])

RULES = table("feature_operation_rules", ["rule_id", "feature_type", "priority", "conditions", "description", "source_id"])
ROPS = table("rule_operations", ["rule_id", "seq", "operation", "preferred_tool_type", "size_rule", "size_param", "optional", "note"])
def rule(rid, feat, prio, cond, desc, ops):
    RULES.append((rid, feat, prio, json.dumps(cond, sort_keys=True), desc, "C2P-RULES"))
    for i, o in enumerate(ops, start=1):
        op, tt, size, *rest = o
        param = rest[0] if len(rest) > 0 else None
        opt = rest[1] if len(rest) > 1 else False
        note = rest[2] if len(rest) > 2 else None
        assert op in OPS_SET, op
        assert tt is None or tt in TOOL_TYPE_SET, tt
        ROPS.append((rid, i, op, tt, size, param, opt, note))
SPOT = ("SPOT_DRILL", "SPOT_DRILL", "SPOT_FOR_D", None, True, "Skip when a solid carbide drill is used")
# ---- HOLE ----
rule("HOLE-010", "HOLE", 10, {"it_max": 5}, "IT5 or tighter: beyond CNC capability, finish by honing/grinding",
     [SPOT, ("DRILL", None, "BORE_PREDRILL", 0.3), ("BORE_FINISH", "BORING_HEAD", "D", None, False, "Leave 0.02-0.05 mm for honing"), ("HONE", None, "D", None, False, "Outsourced")])
rule("HOLE-015", "HOLE", 15, {"ra_max": 0.39}, "Ra below 0.4 µm: ream/bore then hone",
     [SPOT, ("DRILL", None, "REAM_PREDRILL"), ("REAM", "REAMER", "D"), ("HONE", None, "D", None, False, "Outsourced")])
rule("HOLE-020", "HOLE", 20, {"it_min": 6, "it_max": 8, "dia_max": 25, "depth_ratio_max": 5}, "Precision hole up to Ø25 (H7/H8): drill + ream",
     [SPOT, ("DRILL", None, "REAM_PREDRILL"), ("REAM", "REAMER", "D")])
rule("HOLE-022", "HOLE", 22, {"it_min": 6, "it_max": 8, "dia_max": 25, "depth_ratio_min": 5.01}, "Deep precision hole: pilot, deep drill, ream",
     [SPOT, ("DRILL", "DRILL_SOLID_CARBIDE", "REAM_PREDRILL", None, False, "Pilot 1.5-2xD deep"), ("DRILL_DEEP", "DRILL_DEEP_HOLE", "REAM_PREDRILL"), ("REAM", "REAMER", "D", None, False, "Long-reach reamer may be needed")])
rule("HOLE-025", "HOLE", 25, {"it_min": 6, "it_max": 8, "dia_min": 25.01, "dia_max": 40}, "Precision hole Ø25-40: U-drill, then fine bore",
     [("DRILL_INDEXABLE", "DRILL_INDEXABLE", "BORE_PREDRILL", 1.0), ("BORE_FINISH", "BORING_HEAD", "D")])
rule("HOLE-030", "HOLE", 30, {"it_min": 6, "it_max": 8, "dia_min": 40.01}, "Precision hole >Ø40: interpolate / rough bore, then fine bore",
     [("HELICAL_INTERPOLATE", "END_MILL_SQUARE", "BORE_PREDRILL", 0.5, False, "Or BORE_ROUGH with twin-cutter head"), ("BORE_FINISH", "BORING_HEAD", "D")])
rule("HOLE-035", "HOLE", 35, {"ra_max": 1.6, "dia_max": 25}, "Fine finish hole (Ra <= 1.6) up to Ø25: drill + ream",
     [SPOT, ("DRILL", None, "REAM_PREDRILL"), ("REAM", "REAMER", "D")])
rule("HOLE-037", "HOLE", 37, {"ra_max": 1.6, "dia_min": 25.01}, "Fine finish hole above Ø25: pre-drill/interpolate + fine bore",
     [("DRILL_INDEXABLE", "DRILL_INDEXABLE", "BORE_PREDRILL", 1.0, False, "Use HELICAL_INTERPOLATE above Ø40"), ("BORE_FINISH", "BORING_HEAD", "D")])
rule("HOLE-040", "HOLE", 40, {"depth_ratio_min": 12.01}, "Very deep hole (>12xD): gun drilling, normally outsourced",
     [("GUN_DRILL", None, "D", None, False, "Flag for outsourcing / review")])
rule("HOLE-045", "HOLE", 45, {"depth_ratio_min": 5.01, "dia_max": 20}, "Deep hole 5-12xD: pilot + carbide deep-hole drill",
     [SPOT, ("DRILL", "DRILL_SOLID_CARBIDE", "D", None, False, "Pilot hole 1.5-2xD deep, same diameter"), ("DRILL_DEEP", "DRILL_DEEP_HOLE", "D")])
rule("HOLE-050", "HOLE", 50, {"it_min": 9, "it_max": 10, "dia_max": 20}, "IT9-10 hole up to Ø20: solid carbide drill (holds H9)",
     [SPOT, ("DRILL", "DRILL_SOLID_CARBIDE", "D")])
rule("HOLE-055", "HOLE", 55, {"it_min": 9, "it_max": 10, "dia_min": 20.01}, "IT9-10 hole above Ø20: U-drill/interpolate then finish by interpolation",
     [("DRILL_INDEXABLE", "DRILL_INDEXABLE", "BORE_PREDRILL", 1.0, True, "Skip above Ø40, interpolate from solid"), ("HELICAL_INTERPOLATE", "END_MILL_SQUARE", "D")])
rule("HOLE-060", "HOLE", 60, {"it_min": 11, "dia_max": 20}, "General hole up to Ø20 (IT11 and looser): drill",
     [SPOT, ("DRILL", None, "D", None, False, "HSS or carbide; choose by material suitability and stock")])
rule("HOLE-065", "HOLE", 65, {"it_min": 11, "dia_min": 20.01, "dia_max": 40}, "General hole Ø20-40: U-drill",
     [("DRILL_INDEXABLE", "DRILL_INDEXABLE", "D")])
rule("HOLE-070", "HOLE", 70, {"it_min": 11, "dia_min": 40.01}, "General hole above Ø40: helical interpolation",
     [("HELICAL_INTERPOLATE", "END_MILL_SQUARE", "D")])
rule("HOLE-999", "HOLE", 999, {}, "No rule matched", [("MANUAL_REVIEW", None, "ANY")])
# ---- THREADED_HOLE ----
CSK = ("COUNTERSINK", "COUNTERSINK", "D", None, True, "90° chamfer to thread major diameter; can be done by spot drill")
rule("THR-010", "THREADED_HOLE", 10, {"iso_groups": ["H"]}, "Thread in hardened material: thread milling (taps break)",
     [SPOT, ("DRILL", "DRILL_SOLID_CARBIDE", "D_MINUS_P"), CSK, ("THREAD_MILL", "THREAD_MILL", "PITCH")])
rule("THR-015", "THREADED_HOLE", 15, {"iso_groups": ["S"]}, "Thread in titanium / superalloy: thread milling preferred",
     [SPOT, ("DRILL", "DRILL_SOLID_CARBIDE", "D_MINUS_P"), CSK, ("THREAD_MILL", "THREAD_MILL", "PITCH")])
rule("THR-020", "THREADED_HOLE", 20, {"dia_min": 25}, "Large thread (> M24): bore to minor diameter, thread mill",
     [("DRILL_INDEXABLE", "DRILL_INDEXABLE", "D_MINUS_P", None, False, "Or HELICAL_INTERPOLATE to minor dia"), CSK, ("THREAD_MILL", "THREAD_MILL", "PITCH")])
rule("THR-030", "THREADED_HOLE", 30, {"iso_groups": ["K"]}, "Thread in cast iron: straight-flute tap",
     [SPOT, ("DRILL", None, "D_MINUS_P"), CSK, ("TAP", "TAP_STRAIGHT_FLUTE", "D")])
rule("THR-040", "THREADED_HOLE", 40, {"through": True}, "Through tapped hole: spiral-point tap",
     [SPOT, ("DRILL", None, "D_MINUS_P"), CSK, ("TAP", "TAP_SPIRAL_POINT", "D")])
rule("THR-050", "THREADED_HOLE", 50, {"through": False}, "Blind tapped hole: spiral-flute tap",
     [SPOT, ("DRILL", None, "D_MINUS_P", None, False, "Drill depth >= thread depth + 3 x pitch (+ drill point)"), CSK, ("TAP", "TAP_SPIRAL_FLUTE", "D")])
rule("THR-060", "THREADED_HOLE", 60, {}, "Tapped hole, through/blind unknown: spiral-flute tap works for both",
     [SPOT, ("DRILL", None, "D_MINUS_P"), CSK, ("TAP", "TAP_SPIRAL_FLUTE", "D")])
# ---- others ----
rule("CB-010", "COUNTERBORED_HOLE", 10, {}, "Counterbored screw hole: clearance drill + counterbore",
     [SPOT, ("DRILL", None, "CLEARANCE_MEDIUM"), ("COUNTERBORE", "COUNTERBORE", "CBORE_DIA", None, False, "Alternative: end mill <= cbore dia, helical")])
rule("CS-010", "COUNTERSUNK_HOLE", 10, {}, "Countersunk hole: drill + countersink",
     [SPOT, ("DRILL", None, "D"), ("COUNTERSINK", "COUNTERSINK", "CSK_DIA")])
rule("CH-010", "CHAMFER_EDGE", 10, {}, "Edge chamfer: chamfer mill", [("CHAMFER_EDGE", "CHAMFER_MILL", "ANY")])
rule("PF-005", "PLANAR_FACE", 5, {"flatness_max": 0.01}, "Flatness < 0.01 mm: mill, then surface grind",
     [("FACE_MILL", "FACE_MILL_CUTTER", "ANY"), ("GRIND_SURFACE", None, "ANY", None, False, "Outsourced")])
rule("PF-010", "PLANAR_FACE", 10, {"ra_max": 0.39}, "Ra < 0.4 on a face: mill, then surface grind",
     [("FACE_MILL", "FACE_MILL_CUTTER", "ANY"), ("GRIND_SURFACE", None, "ANY", None, False, "Outsourced")])
rule("PF-020", "PLANAR_FACE", 20, {"ra_max": 1.6}, "Fine face (Ra <= 1.6): rough + finish face mill",
     [("FACE_MILL", "FACE_MILL_CUTTER", "ANY", None, False, "Rough"), ("FACE_MILL", "FACE_MILL_CUTTER", "ANY", None, False, "Finish pass 0.3-0.5 mm, wiper insert if available")])
rule("PF-030", "PLANAR_FACE", 30, {}, "General face", [("FACE_MILL", "FACE_MILL_CUTTER", "ANY", None, False, "Cutter dia ~1.3-1.6 x face width")])
rule("PK-010", "POCKET", 10, {"ra_max": 1.6}, "Pocket with finish requirement",
     [("POCKET_ROUGH", "END_MILL_ROUGHING", "CORNER_RADIUS_LIMIT"), ("POCKET_FINISH", "END_MILL_SQUARE", "CORNER_RADIUS_LIMIT")])
rule("PK-020", "POCKET", 20, {}, "General pocket",
     [("POCKET_ROUGH", None, "CORNER_RADIUS_LIMIT"), ("POCKET_FINISH", "END_MILL_SQUARE", "CORNER_RADIUS_LIMIT", None, True)])
rule("SL-010", "SLOT", 10, {"it_max": 9}, "Toleranced slot / keyway (IT9 or better): rough undersize, finish walls",
     [("SLOT_MILL", "END_MILL_SQUARE", "WIDTH_FRACTION", 0.75), ("SLOT_FINISH", "END_MILL_SQUARE", "WIDTH_FRACTION", 0.75)])
rule("SL-020", "SLOT", 20, {}, "General slot: end mill equal to slot width", [("SLOT_MILL", "END_MILL_SQUARE", "D", None, False, "D = slot width")])
rule("SS-010", "STEP_SHOULDER", 10, {"ra_max": 1.6}, "Step with fine wall finish",
     [("SHOULDER_MILL", "MILL_SHOULDER_CUTTER", "ANY"), ("CONTOUR_FINISH", "END_MILL_SQUARE", "ANY")])
rule("SS-020", "STEP_SHOULDER", 20, {}, "General step", [("SHOULDER_MILL", None, "ANY")])
rule("PR-010", "PROFILE_2D", 10, {"ra_max": 1.6}, "Profile with fine finish", [("CONTOUR_ROUGH", None, "CORNER_RADIUS_LIMIT"), ("CONTOUR_FINISH", "END_MILL_SQUARE", "CORNER_RADIUS_LIMIT")])
rule("PR-020", "PROFILE_2D", 20, {}, "General profile", [("CONTOUR_ROUGH", None, "CORNER_RADIUS_LIMIT"), ("CONTOUR_FINISH", "END_MILL_SQUARE", "CORNER_RADIUS_LIMIT", None, True)])
rule("S3-010", "SURFACE_3D", 10, {}, "Freeform surface: rough, then ball-nose finish",
     [("POCKET_ROUGH", None, "ANY"), ("SURFACE_3D_FINISH", "END_MILL_BALL", "CONCAVE_RADIUS_LIMIT")])
rule("TF-010", "TURNED_FACE", 10, {"ra_max": 0.39}, "Face Ra < 0.4: turn then grind", [("TURN_FACE", None, "ANY"), ("GRIND_SURFACE", None, "ANY", None, False, "Outsourced")])
rule("TF-020", "TURNED_FACE", 20, {}, "Facing", [("TURN_FACE", None, "ANY")])
rule("OD-010", "OD_CYLINDER", 10, {"it_max": 5}, "IT5 or tighter diameter: turn, then cylindrical grind",
     [("TURN_OD_ROUGH", "TURN_INSERT_NEG", "ANY"), ("TURN_OD_FINISH", None, "D", None, False, "Leave 0.2-0.3 mm on dia for grinding"), ("GRIND_CYL", None, "D", None, False, "Outsourced")])
rule("OD-015", "OD_CYLINDER", 15, {"ra_max": 0.39}, "Ra < 0.4 on a diameter: turn, then grind",
     [("TURN_OD_ROUGH", "TURN_INSERT_NEG", "ANY"), ("TURN_OD_FINISH", None, "D"), ("GRIND_CYL", None, "D", None, False, "Outsourced")])
rule("OD-018", "OD_CYLINDER", 18, {"iso_groups": ["H"]}, "Hardened part: hard turning with CBN (rough before heat treatment)",
     [("TURN_OD_FINISH", "TURN_INSERT_CBN", "D", None, False, "Rough-machine before heat treatment")])
rule("OD-020", "OD_CYLINDER", 20, {"it_max": 8}, "Toleranced diameter (IT6-8): rough + finish turning",
     [("TURN_OD_ROUGH", "TURN_INSERT_NEG", "ANY"), ("TURN_OD_FINISH", "TURN_INSERT_POS", "D", None, False, "Small nose radius / wiper, ap 0.2-0.5")])
rule("OD-025", "OD_CYLINDER", 25, {"ra_max": 1.6}, "Fine-finish diameter: rough + finish turning",
     [("TURN_OD_ROUGH", "TURN_INSERT_NEG", "ANY"), ("TURN_OD_FINISH", "TURN_INSERT_POS", "D")])
rule("OD-030", "OD_CYLINDER", 30, {}, "General diameter", [("TURN_OD_ROUGH", "TURN_INSERT_NEG", "ANY"), ("TURN_OD_FINISH", None, "D", None, True, "Skip if roughing already meets IT/Ra")])
rule("OP-010", "OD_PROFILE", 10, {}, "Contoured OD: rough + finish with 35°/55° insert",
     [("TURN_OD_ROUGH", "TURN_INSERT_NEG", "ANY"), ("TURN_OD_FINISH", "TURN_INSERT_POS", "NOSE_RADIUS_LIMIT", None, False, "V (35°) or D (55°) shape for undercuts")])
rule("ID-005", "ID_BORE", 5, {"dia_max": 12.99, "it_max": 8}, "Small precision bore (<Ø13): drill + ream on lathe",
     [("CENTRE_DRILL", "SPOT_DRILL", "ANY", None, True), ("DRILL_LATHE", None, "REAM_PREDRILL"), ("REAM", "REAMER", "D")])
rule("ID-010", "ID_BORE", 10, {"dia_max": 12.99}, "Small bore (<Ø13): drill only (too small for boring bars)",
     [("CENTRE_DRILL", "SPOT_DRILL", "ANY", None, True), ("DRILL_LATHE", None, "D")])
rule("ID-020", "ID_BORE", 20, {"it_max": 5}, "IT5 bore: drill, bore, hone", [("DRILL_LATHE", None, "BORE_PREDRILL", 1.0), ("TURN_ID_ROUGH", None, "ANY"), ("TURN_ID_FINISH", None, "D"), ("HONE", None, "D", None, False, "Outsourced")])
rule("ID-030", "ID_BORE", 30, {"it_max": 8}, "Precision bore (IT6-8): drill, rough bore, finish bore",
     [("DRILL_LATHE", None, "BORE_PREDRILL", 1.0, False, "Skip if the stock is a tube"), ("TURN_ID_ROUGH", None, "ANY", None, True), ("TURN_ID_FINISH", "TURN_INSERT_POS", "D")])
rule("ID-035", "ID_BORE", 35, {"ra_max": 1.6}, "Fine-finish bore", [("DRILL_LATHE", None, "BORE_PREDRILL", 1.0), ("TURN_ID_FINISH", "TURN_INSERT_POS", "D")])
rule("ID-040", "ID_BORE", 40, {}, "General bore", [("DRILL_LATHE", None, "BORE_PREDRILL", 1.0, False, "Skip if the stock is a tube"), ("TURN_ID_ROUGH", None, "ANY"), ("TURN_ID_FINISH", None, "D", None, True)])
rule("AH-010", "AXIAL_HOLE", 10, {"it_max": 8, "dia_max": 25}, "Precision axial hole: drill + ream", [("CENTRE_DRILL", "SPOT_DRILL", "ANY", None, True), ("DRILL_LATHE", None, "REAM_PREDRILL"), ("REAM", "REAMER", "D")])
rule("AH-020", "AXIAL_HOLE", 20, {"dia_min": 25.01}, "Large axial hole: U-drill", [("DRILL_LATHE", "DRILL_INDEXABLE", "D")])
rule("AH-030", "AXIAL_HOLE", 30, {}, "Axial hole: (centre) + drill", [("CENTRE_DRILL", "SPOT_DRILL", "ANY", None, True), ("DRILL_LATHE", None, "D")])
rule("GO-010", "GROOVE_OD", 10, {}, "External groove", [("GROOVE_OD", "GROOVE_PART_INSERT", "WIDTH_LE")])
rule("GI-010", "GROOVE_ID", 10, {}, "Internal groove", [("GROOVE_ID", "GROOVE_PART_INSERT", "WIDTH_LE")])
rule("TO-010", "THREAD_OD", 10, {}, "External thread: turn major dia, (undercut), single-point thread",
     [("TURN_OD_FINISH", None, "D", None, False, "Turn to major dia minus 0.1-0.2 mm"), ("GROOVE_OD", "GROOVE_PART_INSERT", "WIDTH_LE", None, True, "Thread relief / undercut"), ("THREAD_TURN_OD", "THREAD_INSERT", "PITCH")])
rule("TI-010", "THREAD_ID", 10, {"dia_max": 24}, "Internal thread <= M24 on lathe: drill + tap on axis",
     [("CENTRE_DRILL", "SPOT_DRILL", "ANY", None, True), ("DRILL_LATHE", None, "D_MINUS_P"), ("TAP", "TAP_SPIRAL_FLUTE", "D")])
rule("TI-020", "THREAD_ID", 20, {}, "Internal thread > M24: bore to minor dia, single-point thread",
     [("DRILL_LATHE", None, "BORE_PREDRILL", 1.0), ("TURN_ID_FINISH", "TURN_INSERT_POS", "D_MINUS_P"), ("THREAD_TURN_ID", "THREAD_INSERT", "PITCH")])
rule("PO-010", "PART_OFF", 10, {}, "Part off", [("PART_OFF", "GROOVE_PART_INSERT", "PARTOFF_WIDTH")])

# =====================================================================
# F. cutting data
# =====================================================================
MCC = table("material_cutting_classes", ["cutting_class", "iso_group", "vdi_groups", "description"])
CLASSES = OrderedDict([
    ("P_LOW", ("P", [1, 2], "Low/medium-carbon steel, annealed (<= 200 HB)")),
    ("P_MED", ("P", [3, 4, 6, 7], "Medium-carbon Q&T and low-alloy steel (200-280 HB)")),
    ("P_HIGH", ("P", [5, 8, 9, 10, 11], "High-strength alloy and tool steel (280-350 HB)")),
    ("P_SS", ("P", [12, 13], "Ferritic / martensitic / PH stainless")),
    ("M_AUST", ("M", [14], "Austenitic and duplex stainless")),
    ("K_GREY", ("K", [15, 16], "Grey cast iron")),
    ("K_DUCT", ("K", [17, 18, 19, 20], "Ductile and malleable cast iron")),
    ("N_AL", ("N", [21, 22, 23, 24, 25], "Aluminium alloys")),
    ("N_CU", ("N", [26, 27, 28], "Copper, brass, bronze")),
    ("N_PLASTIC", ("N", [29, 30], "Plastics and composites")),
    ("S_HRSA", ("S", [31, 32, 33, 34, 35], "Fe/Ni/Co heat-resistant superalloys")),
    ("S_TI", ("S", [36, 37], "Titanium and titanium alloys")),
    ("H_LOW", ("H", [38, 40, 41], "Hardened steel ~45-55 HRC, chilled / hardened cast iron")),
    ("H_HIGH", ("H", [39], "Hardened steel ~55-65 HRC")),
])
for k, (iso, groups, d) in CLASSES.items(): MCC.append((k, iso, pg_array(groups), d))

CD = table("cutting_data", ["cutting_data_id", "tool_family", "substrate_code", "cutting_class", "application", "dia_over_mm", "dia_upto_mm",
                            "vc_min", "vc_max", "feed_kind", "feed_min", "feed_max", "ap_min_mm", "ap_max_mm", "ae_note", "confidence", "source_id", "note"])
cd_n = [0]
def cd(family, sub, cls, app, dlo, dhi, vmin, vmax, fk, fmin, fmax, apmin=None, apmax=None, ae=None, conf="engineering_estimate", src="C2P-ASSUMPTION", note=None):
    cd_n[0] += 1
    CD.append((f"CD-{cd_n[0]:04d}", family, sub, cls, app, dlo, dhi, r2(vmin, 1), r2(vmax, 1), fk, r2(fmin, 3), r2(fmax, 3), apmin, apmax, ae, conf, src, note))

DRILL_BANDS = [(0, 5), (5, 8), (8, 12), (12, 16), (16, 20.01)]
DRILL_HM = {
    "P_LOW": ((80, 120), [(0.10, 0.18), (0.15, 0.25), (0.20, 0.30), (0.20, 0.35), (0.25, 0.40)]),
    "P_MED": ((70, 100), [(0.10, 0.18), (0.14, 0.24), (0.18, 0.30), (0.20, 0.34), (0.24, 0.40)]),
    "P_HIGH": ((50, 70), [(0.08, 0.15), (0.12, 0.20), (0.15, 0.25), (0.18, 0.30), (0.20, 0.35)]),
    "P_SS": ((50, 70), [(0.06, 0.12), (0.08, 0.15), (0.10, 0.20), (0.12, 0.24), (0.15, 0.28)]),
    "M_AUST": ((35, 60), [(0.04, 0.10), (0.06, 0.12), (0.08, 0.15), (0.10, 0.18), (0.10, 0.20)]),
    "K_GREY": ((85, 105), [(0.15, 0.25), (0.20, 0.32), (0.25, 0.40), (0.30, 0.48), (0.35, 0.55)]),
    "K_DUCT": ((70, 90), [(0.12, 0.20), (0.16, 0.28), (0.20, 0.35), (0.25, 0.40), (0.30, 0.45)]),
    "N_AL": ((100, 250), [(0.10, 0.25), (0.15, 0.30), (0.20, 0.40), (0.25, 0.45), (0.30, 0.55)]),
    "N_CU": ((70, 150), [(0.08, 0.18), (0.10, 0.22), (0.15, 0.30), (0.18, 0.35), (0.20, 0.40)]),
    "N_PLASTIC": ((50, 150), [(0.05, 0.15), (0.08, 0.20), (0.10, 0.25), (0.12, 0.30), (0.15, 0.35)]),
    "S_HRSA": ((15, 35), [(0.02, 0.07), (0.04, 0.09), (0.05, 0.12), (0.06, 0.15), (0.08, 0.18)]),
    "S_TI": ((30, 55), [(0.05, 0.10), (0.06, 0.12), (0.08, 0.15), (0.10, 0.16), (0.12, 0.18)]),
    "H_LOW": ((25, 45), [(0.02, 0.05), (0.03, 0.06), (0.04, 0.08), (0.05, 0.10), (0.05, 0.10)]),
    "H_HIGH": ((15, 30), [(0.01, 0.03), (0.02, 0.04), (0.03, 0.06), (0.03, 0.06), (0.04, 0.08)]),
}
for cls, ((vmin, vmax), feeds) in DRILL_HM.items():
    for (lo, hi), (fmin, fmax) in zip(DRILL_BANDS, feeds):
        cd("DRILL_CARBIDE", "HM", cls, "general", lo, hi, vmin, vmax, "fn_mm_rev", fmin, fmax, conf="cross_checked_range", src="ISCAR-DRILL-DATA",
           note="Internal coolant. External coolant: -10 % vc. Start mid-range.")
        if cls not in ("H_HIGH",):
            cd("DRILL_CARBIDE_DEEP", "HM", cls, "general", lo, hi, vmin * 0.8, vmax * 0.8, "fn_mm_rev", fmin * 0.8, fmax * 0.8,
               note="Derived from DRILL_CARBIDE (-20 % vc and fn); pilot hole required")
DRILL_HSS_V = {"P_LOW": (25, 35), "P_MED": (18, 25), "P_HIGH": (10, 15), "P_SS": (10, 15), "M_AUST": (8, 12), "K_GREY": (20, 30), "K_DUCT": (15, 25),
               "N_AL": (50, 100), "N_CU": (35, 60), "N_PLASTIC": (20, 40)}
HSS_FEED = [(0, 5, 0.05, 0.10), (5, 10, 0.10, 0.18), (10, 15, 0.15, 0.25), (15, 20.01, 0.20, 0.30)]
HSS_FEED_FACTOR = {"P_LOW": 1.0, "P_MED": 0.9, "P_HIGH": 0.7, "P_SS": 0.7, "M_AUST": 0.6, "K_GREY": 1.2, "K_DUCT": 1.0, "N_AL": 1.2, "N_CU": 1.0, "N_PLASTIC": 1.0}
for cls, (vmin, vmax) in DRILL_HSS_V.items():
    for lo, hi, fmin, fmax in HSS_FEED:
        k = HSS_FEED_FACTOR[cls]
        cd("DRILL_HSS", "HSS-E", cls, "general", lo, hi, vmin, vmax, "fn_mm_rev", fmin * k, fmax * k, note="External coolant; peck beyond 3xD")
for cls, ((vmin, vmax), _) in DRILL_HM.items():
    cd("SPOT_DRILL", "HM", cls, "general", 0, 9999, vmin * 0.8, vmax * 0.8, "fn_mm_rev", 0.04 if cls[0] != "H" else 0.02, 0.10 if cls[0] != "H" else 0.05, note="Derived from DRILL_CARBIDE")
for cls, (vmin, vmax) in {"P_LOW": (15, 25), "P_MED": (12, 20), "P_SS": (8, 12), "M_AUST": (6, 10), "K_GREY": (15, 25), "K_DUCT": (12, 20), "N_AL": (30, 60), "N_CU": (20, 40)}.items():
    cd("CENTRE_DRILL", "HSS", cls, "general", 0, 9999, vmin, vmax, "fn_mm_rev", 0.03, 0.08)
UDRILL = {"P_LOW": ((180, 260), (0.06, 0.14), (0.08, 0.16)), "P_MED": ((150, 220), (0.06, 0.12), (0.08, 0.14)), "P_HIGH": ((110, 160), (0.05, 0.10), (0.06, 0.12)),
          "P_SS": ((120, 180), (0.05, 0.10), (0.06, 0.12)), "M_AUST": ((100, 160), (0.05, 0.10), (0.06, 0.12)), "K_GREY": ((120, 200), (0.06, 0.14), (0.08, 0.18)),
          "K_DUCT": ((110, 170), (0.06, 0.12), (0.08, 0.16)), "N_AL": ((200, 400), (0.06, 0.15), (0.08, 0.18)), "N_CU": ((150, 250), (0.06, 0.12), (0.08, 0.15)),
          "S_HRSA": ((25, 45), (0.03, 0.06), (0.04, 0.08)), "S_TI": ((40, 60), (0.04, 0.08), (0.05, 0.10))}
for cls, ((vmin, vmax), f1, f2) in UDRILL.items():
    cd("DRILL_INDEXABLE", "HM", cls, "general", 0, 25, vmin, vmax, "fn_mm_rev", *f1)
    cd("DRILL_INDEXABLE", "HM", cls, "general", 25, 9999, vmin, vmax, "fn_mm_rev", *f2)
REAM_BANDS = [(0, 6, 0.10, 0.20), (6, 12, 0.15, 0.30), (12, 9999, 0.20, 0.45)]
REAM_HSS = {"P_LOW": (8, 15), "P_MED": (6, 12), "P_HIGH": (4, 8), "P_SS": (4, 8), "M_AUST": (3, 6), "K_GREY": (8, 15), "K_DUCT": (6, 12), "N_AL": (15, 30), "N_CU": (10, 20)}
REAM_HM = {"P_LOW": (60, 120), "P_MED": (50, 100), "P_HIGH": (40, 70), "P_SS": (30, 60), "M_AUST": (20, 40), "K_GREY": (60, 100), "K_DUCT": (50, 90),
           "N_AL": (100, 250), "N_CU": (60, 120), "S_HRSA": (10, 20), "S_TI": (20, 35), "H_LOW": (15, 30)}
FEEDK = lambda cls: 0.8 if cls.startswith(("M", "S", "H")) else 1.2 if cls.startswith("N_AL") else 1.0
for sub, tbl in (("HSS-E", REAM_HSS), ("HM", REAM_HM)):
    for cls, (vmin, vmax) in tbl.items():
        for lo, hi, fmin, fmax in REAM_BANDS:
            cd("REAMER", sub, cls, "general", lo, hi, vmin, vmax, "fn_mm_rev", fmin * FEEDK(cls), fmax * FEEDK(cls))
TAP_V = {"P_LOW": (12, 20), "P_MED": (8, 15), "P_HIGH": (5, 10), "P_SS": (5, 10), "M_AUST": (4, 8), "K_GREY": (10, 20), "K_DUCT": (8, 15), "N_AL": (15, 30), "N_CU": (10, 20), "S_TI": (3, 6), "S_HRSA": (2, 4)}
for cls, (vmin, vmax) in TAP_V.items():
    cd("TAP_HSSE", "HSS-E-PM", cls, "general", 0, 9999, vmin, vmax, "pitch", None, None, note="Feed per rev = thread pitch (rigid tapping)")
for cls, (vmin, vmax) in {"P_LOW": (15, 25), "P_MED": (10, 20), "P_SS": (6, 12), "M_AUST": (6, 12), "N_AL": (20, 40), "N_CU": (15, 30)}.items():
    cd("TAP_FORMING", "HSS-E-PM", cls, "general", 0, 9999, vmin, vmax, "pitch", None, None, note="Use oil / emulsion >= 8 %; pre-drill D - P/2")
TMILL = {"P_LOW": (100, 140), "P_MED": (80, 120), "P_HIGH": (60, 90), "P_SS": (60, 90), "M_AUST": (50, 80), "K_GREY": (80, 120), "K_DUCT": (70, 110),
         "N_AL": (150, 300), "N_CU": (100, 200), "S_HRSA": (15, 30), "S_TI": (30, 50), "H_LOW": (40, 70), "H_HIGH": (25, 45)}
for cls, (vmin, vmax) in TMILL.items():
    k = 0.5 if cls.startswith(("H", "S")) else 1.0
    cd("THREAD_MILL", "HM", cls, "general", 0, 6, vmin, vmax, "fz_mm_tooth", 0.02 * k, 0.05 * k)
    cd("THREAD_MILL", "HM", cls, "general", 6, 9999, vmin, vmax, "fz_mm_tooth", 0.04 * k, 0.08 * k)
EM_V = {"P_LOW": (150, 200), "P_MED": (120, 170), "P_HIGH": (80, 120), "P_SS": (100, 130), "M_AUST": (80, 110), "K_GREY": (100, 150), "K_DUCT": (90, 130),
        "N_AL": (300, 600), "N_CU": (150, 250), "N_PLASTIC": (150, 300), "S_HRSA": (25, 40), "S_TI": (40, 60), "H_LOW": (60, 100), "H_HIGH": (40, 70)}
EM_FZ = {"P": [(0.015, 0.03), (0.03, 0.05), (0.05, 0.08), (0.07, 0.11)], "M": [(0.012, 0.025), (0.025, 0.045), (0.04, 0.07), (0.06, 0.10)],
         "K": [(0.015, 0.03), (0.03, 0.05), (0.04, 0.07), (0.06, 0.10)], "N": [(0.02, 0.04), (0.04, 0.07), (0.06, 0.10), (0.08, 0.14)],
         "S": [(0.01, 0.02), (0.02, 0.035), (0.03, 0.05), (0.04, 0.06)], "H": [(0.008, 0.015), (0.015, 0.03), (0.02, 0.04), (0.03, 0.05)]}
EM_BANDS = [(0, 6), (6, 10), (10, 16), (16, 9999)]
for cls, (vmin, vmax) in EM_V.items():
    iso = CLASSES[cls][0]
    for (lo, hi), (fmin, fmax) in zip(EM_BANDS, EM_FZ[iso]):
        cd("ENDMILL", "HM", cls, "side", lo, hi, vmin, vmax, "fz_mm_tooth", fmin, fmax, ae="ae <= 0.3 x D, ap <= 1.5 x D", conf="cross_checked_range", src="HAAS-ENDMILL-DATA")
        cd("ENDMILL", "HM", cls, "slot", lo, hi, vmin * 0.55, vmax * 0.55, "fz_mm_tooth", fmin * 0.75, fmax * 0.75, ae="ae = 1 x D, ap <= 0.5-1 x D", conf="cross_checked_range", src="HAAS-ENDMILL-DATA")
        cd("CHAMFER_MILL", "HM", cls, "general", lo, hi, vmin * 0.8, vmax * 0.8, "fz_mm_tooth", fmin * 0.8, fmax * 0.8, note="Derived from ENDMILL side")
EM_HSS_V = {"P_LOW": (25, 35), "P_MED": (18, 25), "P_HIGH": (10, 15), "P_SS": (12, 18), "M_AUST": (10, 15), "K_GREY": (18, 25), "K_DUCT": (15, 22), "N_AL": (80, 150), "N_CU": (40, 70)}
for cls, (vmin, vmax) in EM_HSS_V.items():
    iso = CLASSES[cls][0]
    for (lo, hi), (fmin, fmax) in zip(EM_BANDS, EM_FZ[iso]):
        cd("ENDMILL", "HSS-E", cls, "side", lo, hi, vmin, vmax, "fz_mm_tooth", fmin * 0.6, fmax * 0.6, ae="ae <= 0.3 x D")
        cd("ENDMILL", "HSS-E", cls, "slot", lo, hi, vmin * 0.7, vmax * 0.7, "fz_mm_tooth", fmin * 0.45, fmax * 0.45, ae="ae = 1 x D")
FACE_V = {"P_LOW": (200, 300), "P_MED": (180, 250), "P_HIGH": (140, 200), "P_SS": (180, 230), "M_AUST": (150, 220), "K_GREY": (180, 280), "K_DUCT": (150, 220),
          "N_AL": (400, 1000), "N_CU": (200, 350), "S_HRSA": (30, 60), "S_TI": (40, 70), "H_LOW": (80, 150)}
FACE_FZ = {"P": (0.10, 0.25), "M": (0.10, 0.20), "K": (0.15, 0.30), "N": (0.08, 0.20), "S": (0.08, 0.15), "H": (0.05, 0.12)}
for cls, (vmin, vmax) in FACE_V.items():
    fmin, fmax = FACE_FZ[CLASSES[cls][0]]
    cd("MILL_INSERT", "HM", cls, "rough", 0, 9999, vmin, vmax, "fz_mm_tooth", fmin, fmax, 2, 5, "Face milling ae 60-80 % of cutter dia")
    cd("MILL_INSERT", "HM", cls, "finish", 0, 9999, vmin * 1.1, vmax * 1.1, "fz_mm_tooth", fmin * 0.6, fmax * 0.6, 0.3, 1.0, "Finish pass; wiper insert for Ra <= 0.8")
    cd("MILL_INSERT", "HM", cls, "side", 0, 9999, vmin * 0.9, vmax * 0.9, "fz_mm_tooth", fmin * 0.7, fmax * 0.7, 1, 10, "Square-shoulder milling")
TURN_V = {"P_LOW": (250, 350), "P_MED": (180, 260), "P_HIGH": (130, 190), "P_SS": (180, 220), "M_AUST": (140, 200), "K_GREY": (250, 400), "K_DUCT": (180, 260),
          "N_AL": (400, 800), "N_CU": (200, 300), "N_PLASTIC": (100, 250), "S_HRSA": (30, 60), "S_TI": (45, 70)}
TURN_APP = {"finish": (1.15, (0.05, 0.15), (0.2, 1.5)), "medium": (1.0, (0.15, 0.35), (1.0, 4.0)), "rough": (0.85, (0.30, 0.60), (3.0, 8.0))}
TURN_FEEDK = {"P": 1.0, "M": 0.8, "K": 1.1, "N": 1.0, "S": 0.7}
for cls, (vmin, vmax) in TURN_V.items():
    k = TURN_FEEDK[CLASSES[cls][0]]
    for app, (vk, (fmin, fmax), (apmin, apmax)) in TURN_APP.items():
        if cls.startswith("S") and app == "rough": apmax = 4.0
        cd("TURN_INSERT", "HM", cls, app, 0, 9999, vmin * vk, vmax * vk, "fn_mm_rev", fmin * k, fmax * k, apmin, apmax, conf="cross_checked_range", src="HAAS-TURNING-DATA")
        cd("BORING_BAR", "HM", cls, app, 0, 9999, vmin * vk * 0.85, vmax * vk * 0.85, "fn_mm_rev", fmin * k * 0.7, fmax * k * 0.7, apmin, min(apmax, 3.0), note="Derived from TURN_INSERT; keep overhang <= 4xD (steel bar)")
for cls, (vmin, vmax) in {"H_LOW": (80, 170), "H_HIGH": (70, 140)}.items():
    cd("TURN_CBN", "CBN", cls, "finish", 0, 9999, vmin, vmax, "fn_mm_rev", 0.05, 0.20, 0.05, 0.30, conf="cross_checked_range", src="HAAS-TURNING-DATA")
GP_V = {"P_LOW": (100, 180), "P_MED": (80, 150), "P_HIGH": (60, 110), "P_SS": (70, 120), "M_AUST": (60, 110), "K_GREY": (80, 150), "K_DUCT": (70, 130),
        "N_AL": (150, 400), "N_CU": (100, 200), "S_HRSA": (20, 40), "S_TI": (30, 50)}
GP_F = {"P": (0.05, 0.15), "M": (0.04, 0.10), "K": (0.06, 0.15), "N": (0.05, 0.20), "S": (0.03, 0.08)}
for cls, (vmin, vmax) in GP_V.items():
    cd("GROOVE_PART", "HM", cls, "general", 0, 9999, vmin, vmax, "fn_mm_rev", *GP_F[CLASSES[cls][0]], note="Reduce feed 50 % for the last 2 mm before part-off")
TT_V = {"P_LOW": (100, 160), "P_MED": (80, 130), "P_HIGH": (60, 100), "P_SS": (70, 110), "M_AUST": (60, 100), "K_GREY": (80, 130), "K_DUCT": (70, 110),
        "N_AL": (150, 300), "N_CU": (100, 200), "S_HRSA": (20, 35), "S_TI": (30, 50), "H_LOW": (40, 70)}
for cls, (vmin, vmax) in TT_V.items():
    cd("THREAD_TURN", "HM", cls, "general", 0, 9999, vmin, vmax, "pitch", None, None, note="Feed = pitch. Passes: ~5-8 for P<=1.5, 8-12 for P 2-2.5, 10-16 for P 3")
for cls, (vmin, vmax) in {"P_LOW": (15, 25), "P_MED": (10, 18), "P_SS": (8, 12), "M_AUST": (6, 10), "K_GREY": (12, 20), "K_DUCT": (10, 18), "N_AL": (30, 60), "N_CU": (20, 40)}.items():
    cd("COUNTERSINK_HSS", "HSS", cls, "general", 0, 9999, vmin, vmax, "fn_mm_rev", 0.05, 0.15)
BH_V = {"P_LOW": (120, 200), "P_MED": (100, 160), "P_HIGH": (80, 120), "P_SS": (80, 130), "M_AUST": (70, 120), "K_GREY": (100, 180), "K_DUCT": (90, 150),
        "N_AL": (200, 500), "N_CU": (120, 250), "S_HRSA": (20, 50), "S_TI": (30, 60), "H_LOW": (60, 100)}
for cls, (vmin, vmax) in BH_V.items():
    cd("BORING_HEAD", "HM", cls, "finish", 0, 9999, vmin, vmax, "fn_mm_rev", 0.05, 0.12, 0.05, 0.3, note="Fine boring, single edge")
    cd("BORING_HEAD", "HM", cls, "rough", 0, 9999, vmin * 0.85, vmax * 0.85, "fn_mm_rev", 0.15, 0.30, 1.0, 4.0, note="Twin-cutter: fn split over 2 edges")
# U-drill inserts and drill tips use the families of their bodies
# (DRILL_INSERT -> DRILL_INDEXABLE, DRILL_EXCH_TIP -> DRILL_CARBIDE) - see tool_types.cutting_family

# =====================================================================
# G. machines and the demo shop
# =====================================================================
MT = table("machine_types", ["machine_type", "name", "machine_kind", "description"])
MT.extend([
    ("VMC_3AX", "Vertical machining centre, 3-axis", "milling", "The standard job-shop VMC (BT40)."),
    ("VMC_4AX", "Vertical machining centre with 4th axis", "milling", "VMC with rotary table for multi-face work."),
    ("VMC_5AX", "5-axis machining centre", "milling", "Simultaneous 5-axis; needed for undercut / freeform work."),
    ("HMC_4AX", "Horizontal machining centre", "milling", "Pallet-changing HMC for production prismatic parts."),
    ("CNC_LATHE_2AX", "CNC turning centre, 2-axis", "turning", "X/Z lathe with turret."),
    ("TURN_MILL", "Turn-mill centre (live tooling / Y-axis)", "both", "Lathe with driven tools; cross holes, flats on shafts."),
    ("DRILL_TAP_CENTER", "Drill-tap centre (BT30)", "milling", "Fast, light machining centre for holes and light milling."),
])
MTO = table("machine_type_operations", ["machine_type", "operation"])
op_kind = {o[0]: o[2] for o in OPS}
for mt, kind in [("VMC_3AX", "milling"), ("VMC_4AX", "milling"), ("VMC_5AX", "milling"), ("HMC_4AX", "milling"), ("CNC_LATHE_2AX", "turning"), ("TURN_MILL", "both")]:
    for op, k in op_kind.items():
        if k == "external": continue
        if kind == "both" or k == kind or k == "both":
            if kind == "turning" and op in ("SPOT_DRILL",):  # spot drilling on lathes is done as centre drilling
                continue
            MTO.append((mt, op))
for op in ["SPOT_DRILL", "DRILL", "DRILL_DEEP", "REAM", "TAP", "TAP_FORM", "THREAD_MILL", "COUNTERSINK", "CHAMFER_EDGE", "COUNTERBORE",
           "HELICAL_INTERPOLATE", "POCKET_FINISH", "CONTOUR_FINISH", "SLOT_MILL", "SLOT_FINISH"]:
    MTO.append(("DRILL_TAP_CENTER", op))
MACH_COLS = ["machine_code", "machine_type", "make", "model", "is_generic_profile", "controller", "axes", "spindle_interface", "max_rpm",
             "spindle_power_kw", "x_travel_mm", "y_travel_mm", "z_travel_mm", "table_l_mm", "table_w_mm", "max_table_load_kg", "atc_capacity",
             "max_tool_dia_mm", "max_tool_len_mm", "through_spindle_coolant", "chuck_size_mm", "max_turning_dia_mm", "max_turning_len_mm",
             "bar_capacity_mm", "turret_stations", "tool_shank_mm", "max_boring_bar_mm", "live_tooling", "positioning_accuracy_mm", "source_id", "note"]
MACH = table("machines", MACH_COLS[:2] + ["origin"] + MACH_COLS[2:])
def machine(*row):
    assert len(row) == len(MACH_COLS), (row[0], len(row))
    MACH.append(row[:2] + ("catalogue",) + row[2:])
for row in [
    ("LMW-JV40", "VMC_3AX", "LMW", "JV 40", False, "Fanuc / Siemens", 3, "BT40", 8000, None, 500, 400, 450, None, None, None, 20, None, None, None,
     None, None, None, None, None, None, None, None, None, "LMW-PUBLIC-SPECS", "Spindle power and table size not in the public listing"),
    ("VMC-850-TYPICAL", "VMC_3AX", None, "Typical 850-class BT40 VMC", True, "Fanuc", 3, "BT40", 10000, 11, 800, 500, 550, 1000, 500, 600, 24, 80, 300, True,
     None, None, None, None, None, None, None, None, 0.010, "GENERIC-VMC-SPEC", "Profile built from public tender and dealer specs; max tool dia 80 with full magazine (120 with neighbours empty); TSC 20 bar"),
    ("LMW-SMARTXPRS", "CNC_LATHE_2AX", "LMW", "SMART XPRS", False, "Fanuc", 2, "Flat Ø140", 6000, 7.5, 95, None, 375, None, None, None, None, None, None, None,
     169, 170, 330, 40, 8, "25x25", 25, False, None, "LMW-PUBLIC-SPECS", "Max boring bar Ø25 assumed (not in listing)"),
    ("LMW-LL25T-L7", "CNC_LATHE_2AX", "LMW", "LL25T L7", False, "Fanuc / Siemens", 2, "A2-6", 3500, 15, 185, None, None, None, None, None, None, None, None, None,
     254, 320, 670, 65, 8, "25x25", 40, False, None, "LMW-PUBLIC-SPECS", "77 mm spindle bore; bar capacity 65 and max boring bar Ø40 assumed; spindle rpm not in listing (3500 assumed)"),
    # generic profiles so every machine type can be selected in Module 3 (user edits the numbers to match their machine)
    ("GENERIC-VMC-4AX", "VMC_4AX", None, "Typical BT40 VMC with 4th-axis rotary table", True, "Fanuc", 4, "BT40", 10000, 11, 800, 500, 550, 1000, 500, 500, 24, 80, 300, True,
     None, None, None, None, None, None, None, None, None, "C2P-ASSUMPTION", "Typical values - edit to match the real machine"),
    ("GENERIC-VMC-5AX", "VMC_5AX", None, "Typical 5-axis trunnion machining centre", True, "Fanuc / Heidenhain", 5, "BT40", 12000, 15, 650, 520, 475, None, None, 300, 30, 80, 250, True,
     None, None, None, None, None, None, None, None, None, "C2P-ASSUMPTION", "Typical values - edit to match the real machine"),
    ("GENERIC-HMC-500", "HMC_4AX", None, "Typical 500 mm pallet horizontal machining centre", True, "Fanuc", 4, "BT40", 10000, 15, 700, 650, 700, 500, 500, 500, 40, 100, 350, True,
     None, None, None, None, None, None, None, None, None, "C2P-ASSUMPTION", "Typical values - edit to match the real machine"),
    ("GENERIC-TURNMILL", "TURN_MILL", None, "Typical turn-mill centre with live tooling and Y-axis", True, "Fanuc", 4, "A2-6", 4000, 15, 200, 80, 500, None, None, None, None, None, None, None,
     210, 300, 500, 52, 12, "25x25", 32, True, None, "C2P-ASSUMPTION", "Typical values - edit to match the real machine"),
    ("GENERIC-DTC-BT30", "DRILL_TAP_CENTER", None, "Typical BT30 drill-tap centre", True, "Fanuc", 3, "BT30", 20000, 7.5, 500, 400, 300, 650, 400, 200, 21, 60, 200, True,
     None, None, None, None, None, None, None, None, None, "C2P-ASSUMPTION", "Typical values - edit to match the real machine"),
]:
    machine(*row)
SRC.append(("USER-ENTERED", "Entered by a C2P user in Module 3 (shop setup)", "C2P user", None, "c2p_assumption", None, "User-entered machines; not verified by C2P"))

SHOPS = table("shops", ["shop_code", "name", "city", "is_sample", "is_default"])
SHOPS.append(("DEV-SHARED", "Shared development shop (everyone sees this until user profiles exist)", "Bengaluru", False, True))
SHOPS.append(("DEMO-BLR-01", "Demo Precision Works (sample data, used by tests)", "Bengaluru", True, False))

# ---- starter kit: one realistic small job shop; also copied into the demo shop ---------------------
KIT_TOOLS = OrderedDict()     # tool_code -> (qty, location)
def kit(code, qty, loc):
    assert code in tool_index, code
    KIT_TOOLS[code] = (qty, loc)
for d in drill_sizes:
    kit(f"DRL-HSSE-JOB-{fnum(d)}", 5 if d <= 13 else 2, "Crib A-01 drill index")
for d in [3.3, 4.2, 5.0, 5.5, 6.0, 6.6, 6.8, 8.0, 8.5, 9.0, 10.0, 10.2, 11.0, 12.0]:
    kit(f"DRL-HM-5XD-{fnum(d)}", 2, "Crib A-02 carbide drills")
for d in [3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0]:
    kit(f"DRL-HM-3XD-{fnum(d)}", 2, "Crib A-02 carbide drills")
for d in [5.0, 6.8, 8.5]: kit(f"DRL-HM-8XD-{fnum(d)}", 1, "Crib A-02 carbide drills")
for d in [6, 10, 12]: kit(f"SPOT-HM-90-{fnum(d)}", 2, "Crib A-03")
for d in [2.0, 2.5, 3.15]: kit(f"CTR-HSS-A-{fnum(d)}", 3, "Lathe cabinet L-1")
for t in ["M3", "M4", "M5", "M6", "M8", "M10", "M12"]:
    kit(f"TAP-SP-{t}", 3, "Crib B-01 taps"); kit(f"TAP-SF-{t}", 3, "Crib B-01 taps")
kit("TAP-SF-M16", 2, "Crib B-01 taps"); kit("TAP-SF-M10x1.25", 2, "Crib B-01 taps")
for t in ["M6", "M8", "M10"]: kit(f"TAP-ST-{t}", 2, "Crib B-01 taps")
for t in ["M6", "M8"]: kit(f"TAP-FORM-{t}", 2, "Crib B-01 taps")
for d in [4, 5, 6, 8, 10, 12]: kit(f"REAM-HSSE-H7-{fnum(d)}", 1, "Crib B-02 reamers")
for d in [6, 8, 10]: kit(f"REAM-HM-H7-{fnum(d)}", 1, "Crib B-02 reamers")
for d in [10.4, 16.5, 20.5]: kit(f"CSK-HSS-90-{fnum(d)}", 1, "Crib B-03")
kit("CHM-HM-90-10.00", 2, "Crib B-03")
for t in ["M5", "M6", "M8"]: kit(f"CBORE-HSS-{t}", 1, "Crib B-03")
for d in [3, 4, 6, 8, 10, 12, 16, 20]: kit(f"EM-HM-4F-{fnum(d)}", 2 if d <= 12 else 1, "Crib C-01 end mills")
for d in [4, 6, 8, 10]: kit(f"EM-HM-2F-{fnum(d)}", 2, "Crib C-01 end mills")
for d in [6, 10, 12]: kit(f"EM-HM-3F-AL-{fnum(d)}", 1, "Crib C-01 end mills")
kit("EM-HM-4F-R0.5-10.00", 1, "Crib C-01 end mills"); kit("EM-HM-4F-R1-12.00", 1, "Crib C-01 end mills")
for d in [4, 6, 8]: kit(f"EM-HM-BALL-{fnum(d)}", 1, "Crib C-01 end mills")
for d in [10, 16]: kit(f"EM-HM-ROUGH-{fnum(d)}", 1, "Crib C-01 end mills")
for d in [6, 8, 10, 12, 16, 20]: kit(f"EM-HSSE-4F-{fnum(d)}", 2, "Crib C-02 HSS")
kit("SHM-020-AP-11", 1, "Crib C-03 indexable"); kit("SHM-050-AP-16", 1, "Crib C-03 indexable")
kit("FCM-063-SE-12", 1, "Crib C-03 indexable"); kit("FCM-080-SE-12", 1, "Crib C-03 indexable")
for code, q in [("INS-APMT1135PDER-P25", 20), ("INS-APMT1135PDER-M30", 10), ("INS-APKT1135PDFR-AL-N10", 10), ("INS-APMT1604PDER-P25", 20),
                ("INS-SEKT1204AFTN-P25", 20), ("INS-SEKT1204AFTN-K20", 10)]:
    kit(code, q, "Insert cabinet I-01")
kit("BHEAD-FINE-08-50", 1, "Crib D-01"); kit("BHEAD-ROUGH-25-55", 1, "Crib D-01")
kit("HLD-BT40-ER32", 4, "Holder rack H-01"); kit("HLD-BT40-ER16", 2, "Holder rack H-01")
for d in [6, 8, 10, 12, 16, 20, 25]: kit(f"HLD-BT40-SL-{d:02d}", 1, "Holder rack H-01")
for d in [16, 22, 27]: kit(f"HLD-BT40-FMB{d}", 1, "Holder rack H-01")
kit("HLD-BT40-TAP-M3M12", 2, "Holder rack H-01")
for c in ["TH-PCLNR2525M12", "TH-PCLNL2525M12", "TH-PDJNR2525M15", "TH-PWLNR2525M08", "TH-SVJCR2525M16", "TH-SDJCR2525M11", "TH-SCLCR2525M09"]:
    kit(c, 1, "Lathe cabinet L-2")
for c in ["BB-S16Q-SCLCR09", "BB-S20R-SDUCR11", "BB-S25T-SDUCR11"]: kit(c, 1, "Lathe cabinet L-2")
for c in ["GH-MGEHR2525-2", "GH-MGEHR2525-3", "THH-SER2525M16", "THB-SNR0016Q11", "HLD-LATHE-ER32"]: kit(c, 1, "Lathe cabinet L-2")
for d in [16, 20, 25]: kit(f"HLD-LATHE-SLV40-{d:02d}", 1, "Lathe cabinet L-2")
for code, q in [("INS-CNMG120408-M-P25", 30), ("INS-CNMG120404-F-P25", 20), ("INS-CNMG120412-R-P25", 10), ("INS-CNMG120408-M-M25", 10),
                ("INS-CNMG120408-M-K15", 10), ("INS-DNMG150404-F-P25", 20), ("INS-DNMG150408-M-P25", 20), ("INS-WNMG080408-M-P25", 20),
                ("INS-VCMT160404-F-P25", 10), ("INS-DCMT11T304-F-P25", 10), ("INS-DCMT11T304-F-P10-CERMET", 10), ("INS-CCMT09T304-F-P25", 20),
                ("INS-DCGT11T304-F-N10", 10), ("INS-MGMN300-P30", 20), ("INS-MGMN200-P30", 10), ("INS-16ER-1.50ISO", 10),
                ("INS-16ER-1.25ISO", 5), ("INS-16ER-2.00ISO", 5), ("INS-11IR-1.50ISO", 5)]:
    kit(code, q, "Insert cabinet I-02")
KIT_MACHINES = [("VMC-850-TYPICAL", 1), ("LMW-JV40", 1), ("LMW-SMARTXPRS", 1), ("LMW-LL25T-L7", 1)]

KITS = table("starter_kits", ["kit_code", "name", "description", "source_id"])
KITS.append(("TYPICAL-JOB-SHOP", "Typical small CNC job shop (milling + turning)",
             f"2 VMCs + 2 CNC lathes and {len(KIT_TOOLS)} common tools: HSS & carbide drills, taps M3-M16, H7 reamers Ø4-12, end mills, "
             "face/shoulder cutters, turning, grooving and threading tooling. Apply it, then remove what you don't have.", "C2P-ASSUMPTION"))
KT = table("starter_kit_tools", ["kit_code", "tool_code", "qty"])
for code, (q, loc) in KIT_TOOLS.items(): KT.append(("TYPICAL-JOB-SHOP", code, q))
KM = table("starter_kit_machines", ["kit_code", "machine_code", "qty"])
for m, q in KIT_MACHINES: KM.append(("TYPICAL-JOB-SHOP", m, q))

# ---- demo shop (sample data for tests): the kit, with a few things busy so Step 2 can be demonstrated ---
SHM = table("shop_machines", ["shop_code", "machine_code", "qty_owned", "qty_available", "unavailable_reason", "note", "availability_updated_by"])
BUSY_MACHINES = {"LMW-JV40": ("running_job", "Running a 3-day batch")}
for m, q in KIT_MACHINES:
    r = BUSY_MACHINES.get(m)
    SHM.append(("DEMO-BLR-01", m, q, 0 if r else q, r[0] if r else None, r[1] if r else None, "seed"))
INV = table("shop_tool_inventory", ["shop_code", "tool_code", "qty_owned", "qty_available", "unavailable_reason", "location", "note", "availability_updated_by"])
BUSY_TOOLS = {"TAP-SF-M8": (2, "in_use"), "EM-HM-4F-10.00": (0, "in_use"), "REAM-HSSE-H7-08.00": (0, "worn"), "INS-CNMG120408-M-P25": (24, "in_use")}
for code, (q, loc) in KIT_TOOLS.items():
    avail, reason = BUSY_TOOLS.get(code, (q, None))
    INV.append(("DEMO-BLR-01", code, q, avail, reason, loc, None, "seed"))
# two vendor tools owned, to show vendor rows can be inventory too
for vc in sorted(c for c in tool_index if c.startswith("SV-462.1-0680") or c.startswith("SV-462.1-0850"))[:2]:
    INV.append(("DEMO-BLR-01", vc, 1, 1, None, "Crib A-02 carbide drills", None, "seed"))

# =====================================================================
# write
# =====================================================================
def to_cell(v):
    if v is None: return ""
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, float): return f"{v:.6g}" if abs(v) < 1e6 else str(v)
    return str(v)
LOAD_ORDER = list(TABLES.keys())
for name, (cols, rows) in TABLES.items():
    with open(os.path.join(args.out, f"{LOAD_ORDER.index(name)+1:02d}_{name}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for r in rows: w.writerow([to_cell(v) for v in r])
summary = {name: len(rows) for name, (cols, rows) in TABLES.items()}
summary["_vendor_rows_by_type"] = dict(sorted(vendor_stats.items()))
summary["_vendor_skipped_families"] = dict(sorted(skipped.items()))
summary["_alias_conflicts_skipped"] = alias_conflicts
with open(os.path.join(args.out, "_summary.json"), "w") as f: json.dump(summary, f, indent=2, ensure_ascii=False)
print(json.dumps({k: v for k, v in summary.items() if not k.startswith("_vendor_skipped")}, indent=1, ensure_ascii=False))
