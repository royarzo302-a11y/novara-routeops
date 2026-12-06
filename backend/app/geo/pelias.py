"""HeiGIT Pelias geocoder. Only the address, commune and city leave the machine."""

from threading import Lock
from time import monotonic, sleep
from uuid import uuid4

from app.geo.models import AddressCheck, Candidate
from app.geo.providers import ORS_ORIGIN, ExternalHttp, GeoProviderError
from app.ingestion.excel import normalize

SEARCH_PATH = "/pelias/v1/search"
# The free plan allows 100 geocoding requests per minute; stay just under it.
MIN_INTERVAL_SECONDS = 0.65
CANDIDATE_LIMIT = 5
# Layers precise enough to pick someone up; locality hits are only a commune centroid.
PICKUP_LAYERS = frozenset({"address", "venue", "street"})
COMMUNE_LAYERS = frozenset({"localadmin", "locality", "borough"})
COMMUNE_LAYER_ORDER = {"localadmin": 0, "locality": 1, "borough": 2}
CONTEXT_FIELDS = ("locality", "localadmin", "county", "borough", "neighbourhood")
# Rosters write the historic centre as "Santiago Centro"; OpenStreetMap names it "Santiago".
COMMUNE_ALIASES = {"santiago centro": "santiago"}
SANTIAGO_FOCUS = {"focus.point.lat": -33.45, "focus.point.lon": -70.66}


def commune_name(value: str) -> str:
    name = normalize(value)
    return COMMUNE_ALIASES.get(name, name)


class PeliasProvider:
    name = "heigit_pelias"

    def __init__(self, api_key: str, version: str, origin: str = ORS_ORIGIN):
        self.http = ExternalHttp(origin, api_key)
        self.cache_scope = self.http.origin
        self.version = version
        self.lock = Lock()
        self.last_call = 0.0

    def search(self, text: str, layers: frozenset[str] | None = None) -> list[dict]:
        params = {"text": text, "boundary.country": "CL", "size": CANDIDATE_LIMIT, **SANTIAGO_FOCUS}
        if layers:
            params["layers"] = ",".join(sorted(layers))
        with self.lock:
            wait = self.last_call + MIN_INTERVAL_SECONDS - monotonic()
            if wait > 0:
                sleep(wait)
            try:
                data = self.http.get(SEARCH_PATH, params)
            finally:
                self.last_call = monotonic()
        features = data.get("features") if isinstance(data, dict) else None
        if not isinstance(features, list):
            raise GeoProviderError("Respuesta de búsqueda inválida")
        return features

    def candidates(self, address: AddressCheck) -> list[Candidate]:
        features = self.search(
            f"{address.normalized_address}, {address.commune}, {address.city}, Chile"
        )
        return to_candidates(features, commune_name(address.commune), PICKUP_LAYERS)

    def commune_centres(self, address: AddressCheck) -> list[Candidate]:
        """Fallback points when the street address is not found: the commune's centre.

        Pelias reads "<commune>, Santiago" as the city of Santiago, so the city is left out
        and the administrative commune (localadmin) is preferred over same-named towns.
        """
        features = self.search(f"{address.commune}, Chile", COMMUNE_LAYERS)
        ranked = sorted(features, key=lambda f: COMMUNE_LAYER_ORDER.get(layer_of(f), 99))
        matches = to_candidates(ranked, commune_name(address.commune), COMMUNE_LAYERS)
        return [candidate for candidate in matches if candidate.context_match]


def layer_of(feature: dict) -> str:
    props = feature.get("properties") if isinstance(feature, dict) else None
    return str(props.get("layer")) if isinstance(props, dict) else ""


def to_candidates(features: list[dict], commune: str, layers: frozenset[str]) -> list[Candidate]:
    result = []
    for feature in features[:CANDIDATE_LIMIT]:
        try:
            longitude, latitude = feature["geometry"]["coordinates"][:2]
            props = feature.get("properties") or {}
            context = {commune_name(str(props.get(field) or "")) for field in CONTEXT_FIELDS}
            match = (
                props.get("country_a") in {None, "CHL"}
                and props.get("layer") in layers
                and commune in context
            )
            result.append(
                Candidate(
                    id=str(uuid4()),
                    latitude=float(latitude),
                    longitude=float(longitude),
                    context_match=match,
                )
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return result
