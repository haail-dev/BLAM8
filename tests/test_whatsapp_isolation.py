"""Verify what the main BLAM8 application exposes after the pilot is merged."""
from fastapi.testclient import TestClient

from app import product_inventory, product_maintenance
from app.main import app
from app.whatsapp_pilot import PATH


def test_main_discloses_pilot_without_registering_webhook_or_signup():
    routes = {getattr(route, "path", "") for route in app.routes}
    assert PATH not in routes
    assert not any("whatsapp" in route.lower() for route in routes)
    response = TestClient(app).get("/privacy")
    assert response.status_code == 200
    assert 'href="#whatsapp"' in response.text
    assert response.text.count('id="whatsapp"') == 1
    assert "Only an invited tester" in response.text


def test_pilot_sources_have_internal_evidence_only():
    sources = {path.relative_to(product_maintenance.ROOT).as_posix()
               for path in (product_maintenance.ROOT / "src/app").glob("whatsapp*.py")}
    assert sources and sources <= set(product_maintenance.OPERATOR_SOURCES)
    for entry in product_inventory.entries():
        assert not sources.intersection(entry["implementation"])
