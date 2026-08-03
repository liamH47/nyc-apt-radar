import math

from app.services.geo import (
    GeoPoint,
    assign_to_nearest,
    haversine_km,
    nearest,
    state_plane_to_wgs84,
)

# Astoria, Queens and Times Square, Manhattan — real coordinates, real
# straight-line distance (~5.3km), used as a known-good sanity check on the formula.
ASTORIA = GeoPoint(id="astoria", lat=40.7644, lon=-73.9235)
TIMES_SQUARE = GeoPoint(id="times_square", lat=40.7580, lon=-73.9855)


def test_haversine_km_zero_distance_for_identical_points() -> None:
    assert haversine_km(40.7128, -74.0060, 40.7128, -74.0060) == 0.0


def test_haversine_km_matches_known_real_world_distance() -> None:
    km = haversine_km(ASTORIA.lat, ASTORIA.lon, TIMES_SQUARE.lat, TIMES_SQUARE.lon)
    assert 4.5 < km < 6.0


def test_haversine_km_is_symmetric() -> None:
    forward = haversine_km(ASTORIA.lat, ASTORIA.lon, TIMES_SQUARE.lat, TIMES_SQUARE.lon)
    backward = haversine_km(TIMES_SQUARE.lat, TIMES_SQUARE.lon, ASTORIA.lat, ASTORIA.lon)
    assert math.isclose(forward, backward)


def test_nearest_returns_closest_candidate() -> None:
    candidates = [
        GeoPoint(id="far", lat=40.6, lon=-74.2),
        GeoPoint(id="close", lat=40.7645, lon=-73.9236),
    ]
    result = nearest(ASTORIA, candidates)
    assert result is not None
    assert result.id == "close"


def test_nearest_returns_none_for_empty_candidates() -> None:
    assert nearest(ASTORIA, []) is None


def test_nearest_respects_max_km() -> None:
    assert nearest(ASTORIA, [TIMES_SQUARE], max_km=1.0) is None
    assert nearest(ASTORIA, [TIMES_SQUARE], max_km=20.0) is not None


def test_assign_to_nearest_buckets_each_point() -> None:
    points = [
        GeoPoint(id="p1", lat=40.7645, lon=-73.9236),  # right next to Astoria
        GeoPoint(id="p2", lat=40.7580, lon=-73.9855),  # right next to Times Square
    ]
    neighborhoods = [ASTORIA, TIMES_SQUARE]

    result = assign_to_nearest(points, neighborhoods, max_km=1.5)

    assert result == {"p1": "astoria", "p2": "times_square"}


def test_assign_to_nearest_returns_none_when_out_of_range() -> None:
    far_point = GeoPoint(id="far", lat=41.5, lon=-75.0)
    result = assign_to_nearest([far_point], [ASTORIA], max_km=1.5)
    assert result == {"far": None}


def test_state_plane_to_wgs84_matches_a_real_captured_coordinate() -> None:
    # Real sign_x_coord/sign_y_coord from the parking_regulations NYC Open
    # Data fixture: Liberty Ave & 111 St, Queens (~40.685, -73.831).
    lat, lon = state_plane_to_wgs84(1031236, 188870)
    assert 40.68 < lat < 40.69
    assert -73.84 < lon < -73.82


def test_state_plane_to_wgs84_transformer_is_cached_across_calls() -> None:
    from app.services.geo import _state_plane_transformer

    first = _state_plane_transformer()
    second = _state_plane_transformer()
    assert first is second
