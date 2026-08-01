import httpx
import respx

from app.jobs.scrape_aggregates import scrape_one


@respx.mock
def test_scrape_one_respects_disallowed_robots_txt() -> None:
    base_url = "https://example-listings.test"
    respx.get(f"{base_url}/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nDisallow: /search/")
    )

    result = scrape_one(base_url, "Astoria")

    assert result.was_blocked is True
    assert result.listing_count is None


@respx.mock
def test_scrape_one_treats_403_as_blocked_not_a_crash() -> None:
    base_url = "https://example-listings.test"
    respx.get(f"{base_url}/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nAllow: /")
    )
    respx.get(f"{base_url}/search/astoria").mock(return_value=httpx.Response(403))

    result = scrape_one(base_url, "Astoria")

    assert result.was_blocked is True


@respx.mock
def test_scrape_one_treats_network_timeout_as_blocked_not_a_crash() -> None:
    base_url = "https://example-listings.test"
    respx.get(f"{base_url}/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nAllow: /")
    )
    respx.get(f"{base_url}/search/astoria").mock(side_effect=httpx.ConnectTimeout("timed out"))

    result = scrape_one(base_url, "Astoria")

    assert result.was_blocked is True


@respx.mock
def test_scrape_one_succeeds_when_allowed_and_reachable() -> None:
    base_url = "https://example-listings.test"
    respx.get(f"{base_url}/robots.txt").mock(
        return_value=httpx.Response(200, text="User-agent: *\nAllow: /")
    )
    respx.get(f"{base_url}/search/astoria").mock(
        return_value=httpx.Response(200, text="<html></html>")
    )

    result = scrape_one(base_url, "Astoria")

    assert result.was_blocked is False
