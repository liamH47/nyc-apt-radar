"""Shared client for the MTA's static GTFS subway feed (stops.txt)."""

import csv
import io
import zipfile
from dataclasses import dataclass

import httpx

DEFAULT_GTFS_URL = "http://web.mta.info/developers/data/nyct/subway/google_transit.zip"


@dataclass(frozen=True)
class GtfsStop:
    stop_id: str
    name: str
    lat: float
    lon: float


def fetch_stops(url: str = DEFAULT_GTFS_URL, timeout: float = 30.0) -> list[GtfsStop]:
    """Download the static GTFS zip and parse stops.txt into typed records,
    skipping any row missing lat/lon."""
    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    response.raise_for_status()

    stops: list[GtfsStop] = []
    with (
        zipfile.ZipFile(io.BytesIO(response.content)) as archive,
        archive.open("stops.txt") as fh,
    ):
        reader = csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig"))
        for row in reader:
            if not row.get("stop_lat") or not row.get("stop_lon"):
                continue
            stops.append(
                GtfsStop(
                    stop_id=row["stop_id"],
                    name=row["stop_name"],
                    lat=float(row["stop_lat"]),
                    lon=float(row["stop_lon"]),
                )
            )
    return stops
