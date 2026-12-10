"""Release metadata: version, MCP registry manifest, and the tag workflow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_version_readme_and_server_json() -> None:
    import tomllib

    from dungmark.version import __version__

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == "0.3.0"
    assert __version__ == "0.3.0"
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert server["name"] == "io.github.dakisxxx-oss/dungmark"
    assert server["version"] == "0.3.0"
    assert len(server["description"]) <= 100
    package = server["packages"][0]
    assert package["registryType"] == "pypi"
    assert package["identifier"] == "dungmark"
    assert package["version"] == "0.3.0"
    assert package["transport"]["type"] == "stdio"
    assert package["packageArguments"][0]["value"] == "mcp"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "mcp-name: io.github.dakisxxx-oss/dungmark" in readme
    workflow = (ROOT / ".github/workflows/package.yml").read_text(encoding="utf-8")
    assert "twine check" in workflow
    assert "twine upload" not in workflow
    assert "pypi.org" not in workflow
    publish = (ROOT / ".github/workflows/publish-pypi.yml").read_text(encoding="utf-8")
    assert "id-token: write" in publish
    assert "pypa/gh-action-pypi-publish@release/v1" in publish
    assert "skip-existing: true" in publish
    assert "mcp-publisher login github-oidc" in publish
    assert "mcp-publisher publish" in publish
    assert "secrets." not in publish
    tests = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
    assert '"3.13"' in tests


def test_server_json_matches_registry_schema() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    import urllib.request

    schema_url = "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json"
    try:
        with urllib.request.urlopen(schema_url, timeout=30) as response:
            schema = json.load(response)
    except OSError as exc:
        pytest.skip(f"registry schema unavailable: {exc}")
    instance = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    jsonschema.validate(instance, schema)
