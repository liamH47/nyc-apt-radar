import httpx
import respx

from app.clients.nyc_open_data import NYC_OPEN_DATA_BASE_URL, fetch_dataset

DATASET_URL = f"{NYC_OPEN_DATA_BASE_URL}/abcd-1234.json"


@respx.mock
def test_fetch_dataset_stops_after_a_short_page() -> None:
    respx.get(DATASET_URL).mock(return_value=httpx.Response(200, json=[{"id": "1"}, {"id": "2"}]))

    records = fetch_dataset("abcd-1234", page_size=5000)

    assert records == [{"id": "1"}, {"id": "2"}]
    assert respx.calls.call_count == 1


@respx.mock
def test_fetch_dataset_paginates_until_short_page() -> None:
    route = respx.get(DATASET_URL)
    route.side_effect = [
        httpx.Response(200, json=[{"id": str(i)} for i in range(3)]),
        httpx.Response(200, json=[{"id": str(i)} for i in range(3, 6)]),
        httpx.Response(200, json=[{"id": "6"}]),  # short page -> stop
    ]

    records = fetch_dataset("abcd-1234", page_size=3)

    assert len(records) == 7
    assert respx.calls.call_count == 3


@respx.mock
def test_fetch_dataset_respects_max_pages() -> None:
    route = respx.get(DATASET_URL)
    route.mock(return_value=httpx.Response(200, json=[{"id": "1"}, {"id": "2"}]))

    records = fetch_dataset("abcd-1234", page_size=2, max_pages=3)

    assert respx.calls.call_count == 3
    assert len(records) == 6


@respx.mock
def test_fetch_dataset_forwards_extra_params_alongside_pagination() -> None:
    route = respx.get(DATASET_URL).mock(return_value=httpx.Response(200, json=[]))

    fetch_dataset("abcd-1234", params={"$where": "borough='QUEENS'"})

    sent = route.calls.last.request.url.params
    assert sent["$where"] == "borough='QUEENS'"
    assert sent["$limit"] == "5000"
    assert sent["$offset"] == "0"
