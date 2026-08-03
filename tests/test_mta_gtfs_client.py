import io
import zipfile

import httpx
import pytest
import respx

from app.clients.mta_gtfs import DEFAULT_GTFS_URL, GtfsStop, fetch_stops

STOPS_CSV = (
    "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
    "101,Van Cortlandt Park-242 St,40.889248,-73.898583,1,\n"
    "101N,Van Cortlandt Park-242 St,40.889248,-73.898583,0,101\n"
    "999,Missing Coordinates Stop,,,1,\n"
)


def _build_gtfs_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("stops.txt", STOPS_CSV)
    return buffer.getvalue()


@respx.mock
def test_fetch_stops_parses_valid_rows() -> None:
    respx.get(DEFAULT_GTFS_URL).mock(return_value=httpx.Response(200, content=_build_gtfs_zip()))

    stops = fetch_stops()

    assert stops == [
        GtfsStop(stop_id="101", name="Van Cortlandt Park-242 St", lat=40.889248, lon=-73.898583),
        GtfsStop(stop_id="101N", name="Van Cortlandt Park-242 St", lat=40.889248, lon=-73.898583),
    ]


@respx.mock
def test_fetch_stops_skips_rows_missing_coordinates() -> None:
    respx.get(DEFAULT_GTFS_URL).mock(return_value=httpx.Response(200, content=_build_gtfs_zip()))

    stops = fetch_stops()

    assert all(stop.stop_id != "999" for stop in stops)


@respx.mock
def test_fetch_stops_raises_on_http_error() -> None:
    respx.get(DEFAULT_GTFS_URL).mock(return_value=httpx.Response(503))

    with pytest.raises(httpx.HTTPStatusError):
        fetch_stops()
