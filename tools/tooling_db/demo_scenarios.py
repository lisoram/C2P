"""
Runs a set of realistic drawing features through resolve_feature.Resolver and prints a compact report.
Doubles as a regression test: --check fails if any scenario's statuses differ from the expected ones.

    python scripts/demo_scenarios.py --dsn ... [--check]
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import psycopg
from resolve_feature import Resolver

SCENARIOS = [
    # (title, material, hrc, feature, expected rule)
    ("H7 dowel hole Ø10x20 through, EN8 block", "EN8", None, {"type": "HOLE", "diameter": 10, "depth": 20, "through": True, "it_grade": 7}, "HOLE-020"),
    ("H7 hole Ø16 in EN8 (reamer not stocked)", "EN8", None, {"type": "HOLE", "diameter": 16, "depth": 30, "through": True, "it_grade": 7}, "HOLE-020"),
    ("Clearance hole Ø9 general tolerance, 6061", "6061", None, {"type": "HOLE", "diameter": 9, "depth": 15, "through": True}, "HOLE-060"),
    ("Deep hole Ø6.8 x 50 (7.4xD) in C45", "C45", None, {"type": "HOLE", "diameter": 6.8, "depth": 50, "through": False}, "HOLE-045"),
    ("Ø32 H7 bearing bore in SG 500/7", "SG 500/7", None, {"type": "HOLE", "diameter": 32, "depth": 25, "through": True, "it_grade": 7}, "HOLE-025"),
    ("Ø20 bore, IT5 (needs honing)", "EN19", None, {"type": "HOLE", "diameter": 20, "depth": 30, "it_grade": 5}, "HOLE-010"),
    ("M8 blind tapped hole in EN8", "EN8", None, {"type": "THREADED_HOLE", "thread": "M8", "depth": 16, "through": False}, "THR-050"),
    ("M6 through tapped hole in SS304", "SS304", None, {"type": "THREADED_HOLE", "thread": "M6", "depth": 10, "through": True}, "THR-040"),
    ("M10 tapped hole in grey cast iron FG260", "FG260", None, {"type": "THREADED_HOLE", "thread": "M10", "depth": 20, "through": False}, "THR-030"),
    ("M20 through thread in EN8 (tap not stocked)", "EN8", None, {"type": "THREADED_HOLE", "thread": "M20", "depth": 25, "through": True}, "THR-040"),
    ("M8 thread in EN24 hardened to 50 HRC", "EN24", 50, {"type": "THREADED_HOLE", "thread": "M8", "depth": 16, "through": False}, "THR-010"),
    ("M6 counterbored SHCS hole in 6082", "HE30", None, {"type": "COUNTERBORED_HOLE", "thread": "M6"}, "CB-010"),
    ("Top face Ra 0.8 in EN8", "EN8", None, {"type": "PLANAR_FACE", "length": 100, "width": 60, "ra": 0.8}, "PF-020"),
    ("Pocket R5 corners in 6061", "6061", None, {"type": "POCKET", "length": 80, "width": 40, "depth": 15, "corner_radius": 5}, "PK-020"),
    ("10 N9 keyway in EN8 shaft", "EN8", None, {"type": "SLOT", "width": 10, "depth": 5, "length": 40, "it_grade": 9}, "SL-010"),
    ("Shaft OD Ø40 h6 Ra 0.8, EN19", "EN19", None, {"type": "OD_CYLINDER", "diameter": 40, "length": 60, "it_grade": 6, "ra": 0.8}, "OD-020"),
    ("Shaft OD Ø25 IT5 (grind) EN19", "EN19", None, {"type": "OD_CYLINDER", "diameter": 25, "length": 30, "it_grade": 5}, "OD-010"),
    ("Hard-turned OD Ø30 on EN31 at 60 HRC", "EN31", 60, {"type": "OD_CYLINDER", "diameter": 30, "length": 20, "it_grade": 7}, "OD-018"),
    ("Circlip groove 1.6 wide on Ø25, EN8", "EN8", None, {"type": "GROOVE_OD", "width": 1.6, "depth": 1.2, "diameter": 25}, "GO-010"),
    ("External thread M20x1.5 on EN8 shaft", "EN8", None, {"type": "THREAD_OD", "thread": "M20x1.5", "length": 25}, "TO-010"),
    ("Bore Ø30 H7 x 40 in EN8 (lathe)", "EN8", None, {"type": "ID_BORE", "diameter": 30, "depth": 40, "it_grade": 7}, "ID-030"),
    ("Part-off Ø40 bar, EN8", "EN8", None, {"type": "PART_OFF", "diameter": 40}, "PO-010"),
    ("Ti-6Al-4V M6 thread", "Ti6Al4V", None, {"type": "THREADED_HOLE", "thread": "M6", "depth": 12, "through": False}, "THR-015"),
    ("Very deep hole Ø5 x 80 (16xD)", "EN8", None, {"type": "HOLE", "diameter": 5, "depth": 80}, "HOLE-040"),
]

ap = argparse.ArgumentParser(); ap.add_argument("--dsn", required=True); ap.add_argument("--check", action="store_true"); a = ap.parse_args()
bad = 0
with psycopg.connect(a.dsn) as conn:
    R = Resolver(conn, "DEMO-BLR-01")
    for title, mat, hrc, feat, exp_rule in SCENARIOS:
        r = R.resolve(feat, mat, hrc)
        rid = r.get("rule", {}).get("rule_id") if r.get("rule") else None
        flag = "" if rid == exp_rule else f"   <-- expected {exp_rule}"
        bad += bool(flag)
        print(f"\n## {title}\n   material {r['material']['material_code']} (ISO {r['material']['iso_group']}, VDI {r['material']['vdi_group']})  rule {rid}: {r['rule']['description']}{flag}")
        for s in r["steps"]:
            size = f"{s['size_mm']:g} mm" if isinstance(s.get("size_mm"), (int, float)) else "-"
            tool = s.get("tool_code", "")
            partner = f" + {s['partner']['tool_code']}{'' if s['partner']['in_stock'] else ' (not stocked)'}" if s.get("partner") else ""
            opt = " (optional)" if s["optional"] else ""
            print(f"   {s['seq']}. {s['operation']:<20s} {size:>9s}  {s['status']:<20s} {tool}{partner}{opt}")
print(f"\n{len(SCENARIOS) - bad}/{len(SCENARIOS)} scenarios picked the expected rule")
if a.check and bad: sys.exit(1)
