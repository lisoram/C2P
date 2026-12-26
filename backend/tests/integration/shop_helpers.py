"""Shared constants and helpers for the Module 3 /shops tests."""

from tests.logins import act_as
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


def put_tool(client, shop, code, qty, by=None, **body):
    if by:
        act_as(by)
    return client.put(f"{URL}/{shop}/tools/{quote(code, safe='')}", json={"qty_owned": qty, **body})


# ── every Module 3 response seen by `tooling_client` (for the criterion 9 audit) ─
ROUTE_LOG: list[tuple[str, str, int, object]] = []  # method, path, status, JSON body or None


def record_response(response) -> None:
    path = response.request.url.path
    if not path.startswith(("/api/v1/shops", "/api/v1/catalog")):
        return
    response.read()
    try:
        body = response.json() if response.content else None
    except ValueError:
        body = response.text
    ROUTE_LOG.append((response.request.method, path, response.status_code, body))
