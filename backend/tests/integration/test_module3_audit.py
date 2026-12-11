"""Acceptance criterion 9, checked on the whole test run: every Module 3 endpoint is
called by at least one integration test, and every error answer any of them gave is
the standard envelope {"error": {"code", "message", "details"}}.

Ordered last by the module3_audit marker (tests/integration/conftest.py); skipped when
only part of the Module 3 tests ran (-k, a single file), since it then can't judge.
"""

import re

import pytest

from tests.integration.shop_helpers import ROUTE_LOG

MODULE3_TEST_FILES = {
    "test_catalog_endpoints.py",
    "test_shop_endpoints.py",
    "test_shop_availability.py",
    "test_shop_concurrency.py",
    "test_shop_rules_db.py",
}


def _routes() -> list[tuple[str, str, re.Pattern]]:
    from app.main import app

    routes = []
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith(("/api/v1/shops", "/api/v1/catalog")):
            continue
        # tool codes may contain "/" (the :path converter); other parameters may not
        pattern = re.sub(r"\{tool_code\}", r".+", path)
        pattern = re.sub(r"\{[^}]+\}", r"[^/]+", pattern)
        for method in operations:
            routes.append((method.upper(), path, re.compile(f"^{pattern}$")))
    # literal segments win over parameters: /tools/bulk before /tools/{tool_code}
    return sorted(routes, key=lambda r: r[1].count("{"))


def _is_envelope(body) -> bool:
    if not isinstance(body, dict) or set(body) != {"error"}:
        return False
    error = body["error"]
    return (
        isinstance(error, dict)
        and isinstance(error.get("code"), str)
        and isinstance(error.get("message"), str)
        and isinstance(error.get("details"), dict)
    )


# lists without parameters that can be wrong: the only way they fail is a server fault
NO_ERROR_POSSIBLE = [
    "GET /api/v1/catalog/machine-types",
    "GET /api/v1/catalog/machines",  # an unknown machine_type is an empty list
    "GET /api/v1/catalog/starter-kits",
    "GET /api/v1/catalog/tool-categories",
    "GET /api/v1/shops",
]


@pytest.mark.module3_audit
def test_criterion_9_every_endpoint_is_tested_and_every_error_is_an_envelope(request):
    ran = {item.path.name for item in request.session.items}
    if not MODULE3_TEST_FILES <= ran:
        pytest.skip("judges the full Module 3 test run only")

    routes = _routes()
    assert len(routes) == 23
    calls: dict[tuple[str, str], list[int]] = {(m, p): [] for m, p, _ in routes}
    bad_errors = []
    for method, path, status, body in ROUTE_LOG:
        route = next((p for m, p, rx in routes if m == method and rx.match(path)), None)
        if route is not None:
            calls[(method, route)].append(status)
        if 400 <= status < 500 and not _is_envelope(body):
            bad_errors.append((method, path, status, body))

    untested = [f"{m} {p}" for (m, p), statuses in calls.items() if not statuses]
    assert untested == [], "endpoints no integration test calls"
    assert bad_errors == [], "4xx answers outside the standard envelope"
    assert all(any(s < 300 for s in st) for st in calls.values()), (
        "every endpoint succeeds at least once"
    )
    no_error_case = sorted(
        f"{m} {p}" for (m, p), st in calls.items() if not any(s >= 400 for s in st)
    )
    print("\nendpoints without a tested error:", no_error_case)
    assert no_error_case == NO_ERROR_POSSIBLE


@pytest.mark.module3_audit
@pytest.mark.xfail(
    strict=True,
    reason="unhandled server errors (deadlock, database fault) answer with Starlette's plain-text "
    "'Internal Server Error', not the envelope; fix pending a decision (main.py, Module 0)",
)
def test_criterion_9_server_errors_also_use_the_envelope(request):
    ran = {item.path.name for item in request.session.items}
    if not MODULE3_TEST_FILES <= ran:
        pytest.skip("judges the full Module 3 test run only")
    server_errors = [(m, p, s, b) for m, p, s, b in ROUTE_LOG if s >= 500]
    assert server_errors, "the run provokes server errors on purpose (R10, concurrency tests)"
    assert [e for e in server_errors if not _is_envelope(e[3])] == []
