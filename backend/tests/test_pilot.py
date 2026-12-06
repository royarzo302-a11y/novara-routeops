from io import BytesIO

import pytest
from app import pilot
from app.geo import pelias
from app.geo.models import AddressCheck
from app.geo.providers import GeoProviderError, check_address
from app.pilot import create_pilot_app
from fastapi.testclient import TestClient
from openpyxl import Workbook

KEY = "fixture-pilot-access-key-with-32-chars"
HEADERS = {"Authorization": f"Bearer {KEY}"}
FOUND = "Calle Ficticia 101"
MISSING = "Pasaje Inexistente 202"


def feature(layer, locality, lat=-33.44, lon=-70.65):
    return {
        "geometry": {"coordinates": [lon, lat]},
        "properties": {"layer": layer, "locality": locality, "country_a": "CHL"},
    }


def fake_search(self, text, layers=None):
    if layers:  # commune centre lookup: a same-named town far away, then the commune
        name = text.split(",")[0]
        return [
            feature("locality", name, -35.1, -71.3),
            feature("localadmin", name, -33.40, -70.70),
        ]
    if text.startswith(FOUND.casefold()):
        return [feature("address", "Santiago")]
    if text.startswith("caída"):
        raise GeoProviderError("caído")
    return [feature("street", "Otra Comuna")]


@pytest.fixture
def pilot_env(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVARA_GEO_TOKEN", KEY)
    monkeypatch.setenv("NOVARA_ORS_API_KEY", "fixture-ors-key")
    monkeypatch.setenv("NOVARA_GEO_EXTERNAL_AUTHORIZED", "1")
    monkeypatch.setenv("NOVARA_GEO_AUTO_LOCATE", "1")
    monkeypatch.setattr(pelias.PeliasProvider, "search", fake_search)
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html>SPA</html>")
    return web, f"sqlite:///{tmp_path / 'pilot.db'}"


def roster(*addresses):
    book = Workbook()
    sheet = book.active
    sheet.append(
        ["Fecha de presentación", "Hora de ingreso", "Código", "Nombre", "Dirección"]
        + ["Comuna", "Teléfono", "Depósito asignado"]
    )
    for index, address in enumerate(addresses, start=1):
        sheet.append(
            ["2026-11-20", "05:30", f"P-{index}", f"Persona {index}", address]
            + ["Santiago Centro", "970000001", "Lo Blanco"]
        )
    output = BytesIO()
    book.save(output)
    return {"file": ("gran-america.xlsx", output.getvalue())}


def test_pelias_matches_only_precise_results_in_the_same_commune():
    features = [
        feature("address", "Santiago"),
        feature("locality", "Santiago"),
        feature("street", "Maipú"),
        {"geometry": {}},
    ]
    candidates = pelias.to_candidates(
        features, pelias.commune_name("Santiago Centro"), pelias.PICKUP_LAYERS
    )
    assert [c.context_match for c in candidates] == [True, False, False]


def test_pelias_query_carries_only_address_and_commune(monkeypatch):
    monkeypatch.setattr(pelias, "MIN_INTERVAL_SECONDS", 0)
    provider = pelias.PeliasProvider("fixture-key", "v1")
    sent = []
    monkeypatch.setattr(
        provider.http,
        "get",
        lambda path, params: sent.append(params) or {"features": [feature("address", "Pudahuel")]},
    )
    check = check_address("San Pablo 9530", "Pudahuel", "Santiago")
    assert isinstance(check, AddressCheck)
    assert provider.candidates(check)[0].context_match
    assert sent[0]["text"] == "san pablo 9530, Pudahuel, Santiago, Chile"
    monkeypatch.setattr(provider.http, "get", lambda path, params: {"oops": 1})
    with pytest.raises(GeoProviderError):
        provider.candidates(check)


def test_pilot_refuses_to_start_without_a_strong_key_or_providers(pilot_env, monkeypatch):
    web, url = pilot_env
    monkeypatch.setenv("NOVARA_GEO_TOKEN", "short")
    with pytest.raises(RuntimeError, match="NOVARA_GEO_TOKEN"):
        create_pilot_app(web, url)
    monkeypatch.setenv("NOVARA_GEO_TOKEN", KEY)
    monkeypatch.setenv("NOVARA_GEO_EXTERNAL_AUTHORIZED", "0")
    with pytest.raises(RuntimeError, match="NOVARA_ORS_API_KEY"):
        create_pilot_app(web, url)


def test_pilot_guards_every_api_route_and_seeds_the_operation(pilot_env, monkeypatch):
    web, url = pilot_env
    monkeypatch.setattr(pilot, "MAX_BODY", 1024)
    with TestClient(create_pilot_app(web, url), base_url="https://pilot.test") as api:
        assert api.get("/health").json() == {"status": "ok"}
        assert api.get("/api/health").status_code == 200
        page = api.get("/")
        assert page.text == "<html>SPA</html>"
        assert (
            "connect-src 'self' https://tiles.stadiamaps.com"
            in page.headers["content-security-policy"]
        )
        assert api.get("/importar").status_code == 404
        for path in ["/api/vehicles", "/api/depots", "/api/v2/terminals", "/api/docs"]:
            assert api.get(path).status_code == 401
            assert api.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert [v["identifier"] for v in api.get("/api/vehicles", headers=HEADERS).json()] == [
            "Van 01",
            "Van 02",
            "Van 03",
        ]
        assert api.get("/api/depots", headers=HEADERS).json()[0]["name"] == "Base Los Sauces"
        preparation = api.get("/api/v5/operator/preparation", headers=HEADERS).json()
        assert preparation["depot_id"] == "base-los-sauces"
        assert preparation["rules"]["search_seconds"] == 20
        terminals = api.get("/api/v2/terminals", headers=HEADERS).json()
        assert {t["name"] for t in terminals} == {"Los Sauces", "Lo Blanco"}
        big = api.post("/api/v2/ingestions", headers=HEADERS, content=b"x" * 2048)
        assert big.status_code == 413
    # A restart keeps the operator's data and does not seed twice.
    with TestClient(create_pilot_app(web, url)) as api:
        assert len(api.get("/api/vehicles", headers=HEADERS).json()) == 3


def test_pilot_locates_every_pickup_by_address_or_commune(pilot_env):
    web, url = pilot_env
    with TestClient(create_pilot_app(web, url), base_url="https://pilot.test") as api:
        upload = api.post(
            "/api/v5/operator/ingestions/automatic",
            headers=HEADERS,
            files=roster(FOUND, MISSING, "Caída Total 303"),
        )
        assert upload.status_code == 201
        rides = upload.json()["requests"]
        assert all(r["terminal_id"] == "terminal-lo_blanco" for r in rides)
        assert api.get("/api/v4/geo/session", headers=HEADERS).json()["auto_locate"] is True
        ids = [r["id"] for r in rides]
        reviews = api.post("/api/v5/operator/locations/prepare", headers=HEADERS, json=ids).json()
        found, missing, down = (reviews[i] for i in ids)
        assert found["status"] == "approved"
        assert found["approval_reason"] == "Ubicación automática por dirección"
        assert found["approved_point"] == {"latitude": -33.44, "longitude": -70.65}
        assert missing["status"] == "approved"
        assert missing["approval_reason"] == "Ubicación aproximada: centro de la comuna"
        assert missing["approved_point"] == {"latitude": -33.4, "longitude": -70.7}
        assert down["status"] != "approved"


def test_pilot_imports_the_operators_working_copy_without_route_duplicates(pilot_env):
    web, url = pilot_env
    book = Workbook()
    header = ["N", "Fecha", "Hora inicio", "Código", "Nombres", "Dirección", "Comuna"]
    header += ["Teléfono", "Hora de recogida"]
    person = [1, "2026-11-20", "05:30", "P-1", "Persona Uno", FOUND, "Santiago Centro"]
    person += ["970000001", "04:50"]
    for index, title in enumerate(["ACERCAMIENTO", "RUTA 1 ACERCA", "ACERCA2"]):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = title
        sheet.append(header)
        sheet.append(person)
    output = BytesIO()
    book.save(output)
    files = {"file": ("ACERCAMIENTO y ALEJAMIENTO EL SAUCE.xlsx", output.getvalue())}
    with TestClient(create_pilot_app(web, url), base_url="https://pilot.test") as api:
        upload = api.post("/api/v5/operator/ingestions/automatic", headers=HEADERS, files=files)
        assert upload.status_code == 201
        [ride] = upload.json()["requests"]
        assert ride["customer_id"] == "gran_america"
        assert ride["terminal_id"] == "terminal-gran_america"
        assert ride["validation_status"] == "valid"
