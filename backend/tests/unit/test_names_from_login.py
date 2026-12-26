"""The name recorded with a change comes from the login, never from the request."""

from app.main import app


def test_no_endpoint_takes_a_by_name_from_the_browser():
    spec = app.openapi()
    schemas = spec["components"]["schemas"]

    def fields(node, seen):
        if isinstance(node, dict):
            ref = node.get("$ref", "").rsplit("/", 1)[-1]
            if ref and ref not in seen:
                seen.add(ref)
                yield from fields(schemas[ref], seen)
            yield from node.get("properties", {})
            for value in node.values():
                yield from fields(value, seen)
        elif isinstance(node, list):
            for value in node:
                yield from fields(value, seen)

    found = []
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            names = [p["name"] for p in operation.get("parameters", [])]
            names += fields(operation.get("requestBody", {}), set())
            found += [f"{method} {path}: {n}" for n in names if n.endswith("_by")]
    assert found == []
