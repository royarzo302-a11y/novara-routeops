import pytest
from app.geo.models import Point
from app.geo.providers import GeoProviderError, OpenRouteServiceProvider
from app.geo.service import GeoSettings
from app.main import create_app
from app.optimization.travel import Location
from fastapi.testclient import TestClient

AUTH = {"Authorization": "Bearer local-test-token"}
GEOMETRY = "/v4/geo/routes/geometry"
ROUTE = {
    "points": [
        {"latitude": -33.4378, "longitude": -70.6506},
        {"latitude": -33.4260, "longitude": -70.6100},
    ]
}


def ors():
    return OpenRouteServiceProvider("test-key", "ors-fixture")


class FixtureGeometryRoad:
    name = "fixture_geometry"
    version = "fixture"
    profile = "driving-car"
    cache_scope = "fixture"
    mode = "static_road"
    external = True

    def matrix(self, locations, *, departure_at=None):
        raise AssertionError("not used")

    def geometry(self, points):
        return [Point(latitude=p.latitude, longitude=p.longitude) for p in points]


def client(road):
    settings = GeoSettings(token="local-test-token", road=road)
    return TestClient(create_app("sqlite:///:memory:", geo_settings=settings), headers=AUTH)


def test_ors_matrix_posts_lon_lat_and_rounds_up(monkeypatch):
    provider = ors()
    points = [Location(-33.4, -70.6), Location(-33.42, -70.63), Location(-33.43, -70.65)]

    def respond(path, body):
        assert path == "/openrouteservice/v2/matrix/driving-car"
        assert body["locations"][0] == [-70.6, -33.4]
        assert body["metrics"] == ["duration", "distance"] and body["units"] == "m"
        return {
            "durations": [[0, 60.1, None], [95, 0, None], [None, None, 0]],
            "distances": [[0, 900.5, None], [1200, 0, None], [None, None, 0]],
            "metadata": {"engine": {"version": "9.0.0"}},
        }

    monkeypatch.setattr(provider.http, "post", respond)
    matrix = provider.matrix(points)
    assert matrix.seconds[0] == [0, 61, None] and matrix.meters[0][1] == 901
    assert not matrix.simulation and matrix.data_version == "9.0.0"


def test_ors_matrix_rejects_incomplete_response(monkeypatch):
    provider = ors()
    monkeypatch.setattr(provider.http, "post", lambda *_: {"durations": [[0]]})
    with pytest.raises(GeoProviderError, match="incompleta"):
        provider.matrix([Location(-33.4, -70.6)] * 2)


def test_ors_matrix_refuses_requests_over_the_free_limit(monkeypatch):
    provider = ors()
    monkeypatch.setattr(provider.http, "post", lambda *_: pytest.fail("no debe llamar"))
    with pytest.raises(GeoProviderError, match="límite"):
        provider.matrix([Location(-33.4, -70.6)] * 60)


def test_ors_matrix_rejects_departure_time():
    with pytest.raises(GeoProviderError, match="hora de salida"):
        ors().matrix([Location(-33.4, -70.6)] * 2, departure_at=object())


def test_ors_geometry_reads_geojson_coordinate_order(monkeypatch):
    provider = ors()

    def respond(path, body):
        assert path == "/openrouteservice/v2/directions/driving-car/geojson"
        assert body["coordinates"] == [[-70.6, -33.4], [-70.61, -33.41]]
        coordinates = [[-70.6, -33.4], [-70.605, -33.405], [-70.61, -33.41]]
        return {"features": [{"geometry": {"coordinates": coordinates}}]}

    monkeypatch.setattr(provider.http, "post", respond)
    line = provider.geometry([Location(-33.4, -70.6), Location(-33.41, -70.61)])
    assert len(line) == 3 and line[1].latitude == -33.405 and line[1].longitude == -70.605


def test_ors_geometry_rejects_missing_route(monkeypatch):
    provider = ors()
    monkeypatch.setattr(provider.http, "post", lambda *_: {"features": []})
    with pytest.raises(GeoProviderError, match="Geometría"):
        provider.geometry([Location(-33.4, -70.6)] * 2)


@pytest.mark.parametrize(
    ("key", "origin"),
    [("", "https://api.heigit.org"), ("k", "http://api.heigit.org")],
)
def test_ors_requires_key_and_https(key, origin):
    with pytest.raises(ValueError):
        OpenRouteServiceProvider(key, "v", origin=origin)


def test_env_enables_ors_only_with_explicit_external_consent(monkeypatch):
    monkeypatch.setenv("NOVARA_GEO_TOKEN", "token")
    monkeypatch.setenv("NOVARA_ORS_API_KEY", "key")
    monkeypatch.delenv("NOVARA_GEO_EXTERNAL_AUTHORIZED", raising=False)
    assert GeoSettings.from_env().road is None
    monkeypatch.setenv("NOVARA_GEO_EXTERNAL_AUTHORIZED", "1")
    road = GeoSettings.from_env().road
    assert road.name == "openrouteservice" and road.external


def test_env_refuses_ors_without_token(monkeypatch):
    monkeypatch.delenv("NOVARA_GEO_TOKEN", raising=False)
    monkeypatch.setenv("NOVARA_ORS_API_KEY", "key")
    monkeypatch.setenv("NOVARA_GEO_EXTERNAL_AUTHORIZED", "1")
    with pytest.raises(ValueError, match="token"):
        GeoSettings.from_env()


def test_env_refuses_two_road_providers(monkeypatch):
    monkeypatch.setenv("NOVARA_GEO_TOKEN", "token")
    monkeypatch.setenv("NOVARA_GEO_LOCAL_AUTHORIZED", "1")
    monkeypatch.setenv("NOVARA_OSRM_URL", "http://127.0.0.1:5000")
    monkeypatch.setenv("NOVARA_GEO_MAP_VERSION", "v")
    monkeypatch.setenv("NOVARA_ORS_API_KEY", "key")
    monkeypatch.setenv("NOVARA_GEO_EXTERNAL_AUTHORIZED", "1")
    with pytest.raises(ValueError, match="un solo proveedor"):
        GeoSettings.from_env()


def test_geometry_endpoint_returns_road_line():
    with client(FixtureGeometryRoad()) as api:
        response = api.post(GEOMETRY, json=ROUTE)
        assert response.status_code == 200
        assert response.json()["provider"] == "fixture_geometry"
        assert len(response.json()["points"]) == 2
        session = api.get("/v4/geo/session").json()
        assert session["route_geometry_available"] and session["external_provider"]


def test_geometry_endpoint_requires_token():
    with client(FixtureGeometryRoad()) as api:
        assert api.post(GEOMETRY, json=ROUTE, headers={"Authorization": ""}).status_code == 401


def test_geometry_endpoint_without_provider_is_unavailable():
    with client(None) as api:
        assert api.post(GEOMETRY, json=ROUTE).status_code == 503


def test_geometry_endpoint_rejects_points_outside_coverage():
    outside = {"points": [{"latitude": -20.0, "longitude": -70.0}] * 2}
    with client(FixtureGeometryRoad()) as api:
        assert api.post(GEOMETRY, json=outside).status_code == 422


def test_geometry_endpoint_reports_provider_failure():
    class Failing(FixtureGeometryRoad):
        def geometry(self, points):
            raise GeoProviderError("caído")

    with client(Failing()) as api:
        assert api.post(GEOMETRY, json=ROUTE).status_code == 502
