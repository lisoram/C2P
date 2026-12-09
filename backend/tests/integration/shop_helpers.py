"""Shared constants and helpers for the Module 3 /shops tests."""

from urllib.parse import quote

URL = "/api/v1/shops"
INSERT = "INS-CNMG120408-M-P25"  # turning insert, interface C-N-12
HOLDER = "TH-PCLNR2525M12"  # external turning holder, interface C-N-12
LATHE = "LMW-SMARTXPRS"  # CNC_LATHE_2AX (turning)
VMC = "VMC-850-TYPICAL"  # VMC_3AX (milling)
DRILL = "DRL-HSSE-JOB-01.00"
KIT = "TYPICAL-JOB-SHOP"


def error(resp, status, code):
    assert resp.status_code == status, resp.text
    body = resp.json()["error"]
    assert body["code"] == code, body
    return body["details"]


def events(client, shop, **params):
    resp = client.get(f"{URL}/{shop}/events", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def put_tool(client, shop, code, qty, **body):
    return client.put(f"{URL}/{shop}/tools/{quote(code, safe='')}", json={"qty_owned": qty, **body})
