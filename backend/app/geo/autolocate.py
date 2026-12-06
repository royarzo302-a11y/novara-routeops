"""Pilot convenience: approve each pickup without a manual review step.

The street address wins when the geocoder finds it in the right commune; otherwise the
pickup falls back to the commune centre, so a day can still be planned. Every approval
records which of the two it was.
"""

from datetime import UTC, datetime

from app.geo.models import Approval, Point
from app.geo.providers import GeoProviderError
from app.geo.service import approve, location_review, lookup, request_address
from app.models.entities import GeocodeCacheRow

CITY = "Santiago"
ADDRESS_REASON = "Ubicación automática por dirección"
COMMUNE_REASON = "Ubicación aproximada: centro de la comuna"


def auto_locate(db, settings, ride):
    review = location_review(db, settings, ride, CITY)
    check = request_address(ride, CITY)
    if review.status == "approved" or check is None or not settings.geocoder:
        return review
    try:
        if not check.issues:
            review = lookup(db, settings, ride, CITY)
            match = next((c for c in review.candidates if c.context_match), None)
            if match:
                return approve(
                    db, settings, ride, Approval(candidate_id=match.id, reason=ADDRESS_REASON)
                )
        point = commune_centre(db, settings, check)
    except GeoProviderError:
        # The provider is down or rate limited: leave the pickup pending so it can be retried.
        return review
    if point is None or not settings.in_bounds(point):
        return review
    return approve(db, settings, ride, Approval(point=point, reason=COMMUNE_REASON))


def commune_centre(db, settings, check):
    provider = settings.geocoder
    if not hasattr(provider, "commune_centres"):
        return None
    key = settings.key(
        "commune-v2",
        check.normalized_commune,
        check.normalized_city,
        provider.name,
        provider.version,
    )
    cached = db.get(GeocodeCacheRow, key)
    if cached is None:
        inside = (c for c in provider.commune_centres(check) if settings.in_bounds(c))
        candidate = next(inside, None)
        point = (
            {"latitude": candidate.latitude, "longitude": candidate.longitude}
            if candidate
            else None
        )
        payload = {"point": point, "updated_at": datetime.now(UTC).isoformat()}
        db.add(GeocodeCacheRow(id=key, payload=payload))
        db.commit()
    else:
        point = cached.payload.get("point")
    return Point.model_validate(point) if point else None
