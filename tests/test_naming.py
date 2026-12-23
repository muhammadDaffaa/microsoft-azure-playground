"""Product naming is exactly "Azure Playground" (Alex, 23 Dec 2026).

Link previews read <title>/og:title/twitter:title, so those must never drift
back to "Azure Lab — AZ-700" or "Microsoft Azure Playground".
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "static" / "index.html").read_text()


def _meta(attr, name):
    m = re.search(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)">', HTML)
    assert m, f"missing meta {name}"
    return m.group(1)


def test_title_and_preview_metadata_are_azure_playground():
    assert re.search(r"<title>([^<]*)</title>", HTML).group(1) == "Azure Playground"
    assert _meta("name", "application-name") == "Azure Playground"
    assert _meta("property", "og:site_name") == "Azure Playground"
    assert _meta("property", "og:title") == "Azure Playground"
    assert _meta("name", "twitter:title") == "Azure Playground"


def test_no_stale_product_names_in_index():
    assert "Azure Lab" not in HTML
    assert "AZ-700" not in HTML
    assert "Microsoft Azure Playground" not in HTML
    # Disclaimer stays.
    assert "not Microsoft" in HTML


def test_readme_and_api_titles():
    assert (ROOT / "README.md").read_text().splitlines()[0] == "# Azure Playground"
    assert 'title="Azure Playground"' in (ROOT / "app" / "main.py").read_text()
    assert 'title="Azure Playground"' in (ROOT / "app" / "mcp_api.py").read_text()
