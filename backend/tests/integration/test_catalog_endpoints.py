"""Module 3, Phase A: /api/v1/catalog against the real seeded tooling database."""

import pytest

URL = "/api/v1/catalog"


def error(resp, status, code):
    assert resp.status_code == status, resp.text
    body = resp.json()["error"]
    assert body["code"] == code
    return body["details"]


# ── tool categories ──────────────────────────────────────────────────────────
def test_tool_categories_cover_every_type_and_tool(tooling_client):
    categories = tooling_client.get(f"{URL}/tool-categories").json()
    types = [t for c in categories for t in c["tool_types"]]
    assert len(types) == 46
    assert sum(t["count_generic"] for t in types) == 641
    assert sum(t["count_vendor"] for t in types) == 4772
    labels = {c["category"]: c["label"] for c in categories}
    assert labels["holemaking"] == "Hole making"
    assert all(c["tool_types"] for c in categories)          # no empty categories


# ── tool search ──────────────────────────────────────────────────────────────
def test_search_m8_finds_the_m8_taps(tooling_client):           # acceptance criterion 2
    body = tooling_client.get(f"{URL}/tools", params={"q": "m8"}).json()   # case-insensitive
    codes = {i["tool_code"] for i in body["items"]}
    assert {"TAP-SF-M8", "TAP-SP-M8", "TAP-FORM-M8"} <= codes
    tap = next(i for i in body["items"] if i["tool_code"] == "TAP-SF-M8")
    assert tap == {
        "tool_code": "TAP-SF-M8", "name": "Spiral flute tap M8 6H (blind holes)",
        "tool_type": "TAP_SPIRAL_FLUTE", "category": "threading", "origin": "generic_standard",
        "vendor": None, "dc_mm": 8.0, "thread_designation": "M8", "insert_iso_code": None,
        "insert_interface": None, "substrate_code": "HSS-E-PM", "suitability": tap["suitability"],
        "owned_qty": 0}
    assert tap["suitability"]["P"] == "first_choice"


def test_sandvik_hidden_by_default_and_found_by_ordering_code(tooling_client):
    generic = tooling_client.get(f"{URL}/tools", params={"page_size": 1}).json()
    everything = tooling_client.get(f"{URL}/tools", params={"origin": "all", "page_size": 1}).json()
    assert (generic["total"], everything["total"]) == (641, 5413)
    vendor = tooling_client.get(f"{URL}/tools", params={"origin": "vendor", "q": "462.1-0680"}).json()
    assert vendor["total"] >= 1
    assert all(i["origin"] == "vendor" and i["vendor"] for i in vendor["items"])


def test_filters_combine(tooling_client):
    body = tooling_client.get(f"{URL}/tools", params={
        "category": "holemaking", "dc_min": 9.9, "dc_max": 10.1, "iso_group": "S",
        "page_size": 200}).json()
    assert body["total"] == len(body["items"]) > 0
    for item in body["items"]:
        assert item["category"] == "holemaking" and 9.9 <= item["dc_mm"] <= 10.1
        assert item["suitability"]["S"] in ("first_choice", "good_choice")
    taps = tooling_client.get(f"{URL}/tools", params={"thread": "m10", "tool_type": "TAP_SPIRAL_POINT"}).json()
    assert [i["thread_designation"] for i in taps["items"]] == ["M10"]


def test_pagination(tooling_client):
    first = tooling_client.get(f"{URL}/tools", params={"page_size": 200}).json()
    last = tooling_client.get(f"{URL}/tools", params={"page_size": 200, "page": 4}).json()
    assert (first["page"], first["page_size"], len(first["items"])) == (1, 200, 200)
    assert len(last["items"]) == 641 - 600
    assert not {i["tool_code"] for i in first["items"]} & {i["tool_code"] for i in last["items"]}


def test_owned_qty_comes_from_the_requested_shop(tooling_client):
    demo = tooling_client.get(f"{URL}/tools", params={"shop_code": "DEMO-BLR-01", "q": "TAP-SF-M8"}).json()
    default = tooling_client.get(f"{URL}/tools", params={"q": "TAP-SF-M8"}).json()   # DEV-SHARED
    assert next(i for i in demo["items"] if i["tool_code"] == "TAP-SF-M8")["owned_qty"] > 0
    assert next(i for i in default["items"] if i["tool_code"] == "TAP-SF-M8")["owned_qty"] == 0


@pytest.mark.parametrize("params, loc", [
    ({"page_size": 201}, "page_size"), ({"page": 0}, "page"), ({"origin": "both"}, "origin"),
    ({"iso_group": "Z"}, "iso_group"), ({"dc_min": -1}, "dc_min"),
])
def test_search_rejects_bad_query_parameters(tooling_client, params, loc):
    details = error(tooling_client.get(f"{URL}/tools", params=params), 422, "VALIDATION_ERROR")
    assert details["errors"][0]["loc"] == ["query", loc]


def test_search_unknown_shop_404(tooling_client):
    details = error(tooling_client.get(f"{URL}/tools", params={"shop_code": "NOPE"}), 404, "SHOP_NOT_FOUND")
    assert details == {"shop_code": "NOPE"}


def test_search_treats_like_wildcards_literally(tooling_client):
    assert tooling_client.get(f"{URL}/tools", params={"q": "%"}).json()["total"] == 0


# ── tool detail ──────────────────────────────────────────────────────────────
def test_insert_detail_lists_its_holders(tooling_client):            # acceptance criterion 2
    body = tooling_client.get(f"{URL}/tools/INS-CNMG120408-M-P25").json()
    assert body["insert_interface"] == "C-N-12" and body["is_insert"] is True
    partners = [p["tool_code"] for p in body["compatible_partners"]]
    assert "TH-PCLNR2525M12" in partners
    assert {"TURN_OD_ROUGH", "TURN_FACE"} <= {o["operation"] for o in body["operations"]}
    assert body["suitability"]["P"] == "first_choice"
    assert body["source"]["source_id"] and body["source"]["title"]


def test_holder_detail_lists_its_inserts(tooling_client):
    body = tooling_client.get(f"{URL}/tools/TH-PCLNR2525M12").json()
    partners = [p["tool_code"] for p in body["compatible_partners"]]
    assert "INS-CNMG120408-M-P25" in partners and len(partners) <= 50


def test_tool_codes_may_contain_a_slash(tooling_client):            # e.g. inch taps
    for path in ("SV-T500-XM20AA-UNC1/4", "SV-T500-XM20AA-UNC1%2F4"):
        assert tooling_client.get(f"{URL}/tools/{path}").json()["tool_code"] == "SV-T500-XM20AA-UNC1/4"


def test_tool_not_found(tooling_client):
    assert error(tooling_client.get(f"{URL}/tools/NOPE"), 404, "TOOL_NOT_FOUND") == {"tool_code": "NOPE"}


# ── machines ─────────────────────────────────────────────────────────────────
def test_machine_types_with_operations(tooling_client):
    types = {t["machine_type"]: t for t in tooling_client.get(f"{URL}/machine-types").json()}
    assert len(types) == 7
    lathe_ops = {o["operation"] for o in types["CNC_LATHE_2AX"]["operations"]}
    assert "TURN_OD_ROUGH" in lathe_ops and types["CNC_LATHE_2AX"]["machine_kind"] == "turning"


def test_machines_and_filter(tooling_client):
    every = tooling_client.get(f"{URL}/machines").json()
    assert len(every) == 9 and all(m["origin"] == "catalogue" for m in every)
    lathes = tooling_client.get(f"{URL}/machines", params={"machine_type": "CNC_LATHE_2AX"}).json()
    assert {m["machine_code"] for m in lathes} == {"LMW-SMARTXPRS", "LMW-LL25T-L7"}
    assert tooling_client.get(f"{URL}/machines", params={"machine_type": "NOPE"}).json() == []


# ── starter kits ─────────────────────────────────────────────────────────────
def test_starter_kits(tooling_client):
    assert tooling_client.get(f"{URL}/starter-kits").json() == [{
        "kit_code": "TYPICAL-JOB-SHOP", "name": "Typical small CNC job shop (milling + turning)",
        "description": tooling_client.get(f"{URL}/starter-kits").json()[0]["description"],
        "tool_count": 214, "machine_count": 4}]
    kit = tooling_client.get(f"{URL}/starter-kits/TYPICAL-JOB-SHOP").json()
    assert len(kit["tools"]) == 214 and len(kit["machines"]) == 4
    assert {m["machine_type"] for m in kit["machines"]} == {"VMC_3AX", "CNC_LATHE_2AX"}


def test_starter_kit_not_found(tooling_client):
    assert error(tooling_client.get(f"{URL}/starter-kits/NOPE"), 404, "KIT_NOT_FOUND") == {"kit_code": "NOPE"}
