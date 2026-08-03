import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyproj import Transformer

PointId = int | str

# NAD83 / New York-Long Island (ftUS) — the state-plane projection several
# NYC DOT open-data datasets report coordinates in (feet, not lat/lon), e.g.
# the parking-regulation-signs dataset's sign_x_coord/sign_y_coord fields.
NY_STATE_PLANE_EPSG = 2263
WGS84_EPSG = 4326


@dataclass(frozen=True)
class GeoPoint:
    id: PointId
    lat: float
    lon: float


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest(
    point: GeoPoint, candidates: Sequence[GeoPoint], max_km: float | None = None
) -> GeoPoint | None:
    """The closest candidate to `point`, or None if `candidates` is empty or
    every candidate falls outside `max_km`."""
    best: GeoPoint | None = None
    best_km = math.inf
    for candidate in candidates:
        km = haversine_km(point.lat, point.lon, candidate.lat, candidate.lon)
        if km < best_km:
            best, best_km = candidate, km
    if best is None:
        return None
    if max_km is not None and best_km > max_km:
        return None
    return best


def assign_to_nearest(
    points: Sequence[GeoPoint], candidates: Sequence[GeoPoint], max_km: float = 1.5
) -> dict[PointId, PointId | None]:
    """Bucket each of `points` (e.g. complaint/tree/meter locations) to the
    nearest of `candidates` (e.g. neighborhood centroids) within `max_km`.

    Neighborhoods currently only have a centroid point, not a polygon
    boundary, so this is a documented nearest-centroid approximation — it
    will be systematically imprecise for large or irregularly-shaped
    neighborhoods. Good enough for a rough factor score, not for anything
    requiring precise containment.
    """
    result: dict[PointId, PointId | None] = {}
    for point in points:
        closest = nearest(point, candidates, max_km)
        result[point.id] = closest.id if closest else None
    return result


@lru_cache(maxsize=1)
def _state_plane_transformer() -> "Transformer":
    # Requires the `localdata` dependency group (pyproj) — lazily imported so
    # the rest of this module stays usable without it.
    from pyproj import Transformer

    return Transformer.from_crs(NY_STATE_PLANE_EPSG, WGS84_EPSG, always_xy=True)


def state_plane_to_wgs84(x_ft: float, y_ft: float) -> tuple[float, float]:
    """Convert NY State Plane Long Island (EPSG:2263, feet) coordinates to
    (lat, lon) in WGS84. The transformer is built once and cached — building
    it is comparatively expensive, and this is meant to be called per-row
    over datasets with tens of thousands of records."""
    lon, lat = _state_plane_transformer().transform(x_ft, y_ft)
    return lat, lon
