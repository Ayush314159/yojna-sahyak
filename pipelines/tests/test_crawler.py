"""Offline unit tests for robots.txt policy, rate limiting, and caching crawler."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from agent.models import SchemeMeta
from pipelines.crawl.crawler import (
    FetchedPayload,
    RateLimiter,
    crawl_scheme,
    crawl_seeds,
    load_seeds,
)
from pipelines.crawl.robots import RobotsPolicy


class FakeRobotsFetcher:
    def __init__(self, rules_by_origin: dict[str, str | None]) -> None:
        self._rules = rules_by_origin

    def fetch_robots_txt(self, robots_url: str) -> str | None:
        origin = robots_url.rsplit("/robots.txt", 1)[0]
        return self._rules.get(origin)


class FakePageFetcher:
    def __init__(self, pages: dict[str, bytes]) -> None:
        self._pages = pages
        self.calls: list[str] = []

    def fetch(self, url: str) -> FetchedPayload:
        self.calls.append(url)
        return FetchedPayload(
            url=url,
            content=self._pages[url],
            doc_type="html",
            status_code=200,
            content_type="text/html",
        )


def test_load_real_seed_file() -> None:
    seeds = load_seeds(Path("data/seeds/schemes.yaml"))
    assert [s.scheme_id for s in seeds] == ["pm-kisan", "pmuy", "jmmsy"]
    assert all(s.url_hi is not None for s in seeds)
    assert seeds[2].state == "Jharkhand"


def test_robots_policy_enforces_disallow() -> None:
    policy = RobotsPolicy(
        fetcher=FakeRobotsFetcher(
            {"https://example.gov.in": "User-agent: *\nDisallow: /private/\n"}
        )
    )
    assert policy.is_allowed("https://example.gov.in/schemes/pmuy") is True
    assert policy.is_allowed("https://example.gov.in/private/secret") is False


def test_rate_limiter_enforces_minimum_delay() -> None:
    now = [100.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return now[0]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(min_delay_s=3.0, clock=fake_clock, sleeper=fake_sleep)
    limiter.wait_if_needed()
    now[0] += 1.0  # only 1 s passed
    limiter.wait_if_needed()
    now[0] += 5.0  # > 3 s passed
    limiter.wait_if_needed()

    assert sleeps == [2.0]


def test_crawl_scheme_caches_and_skips_unchanged(tmp_path: Path) -> None:
    url = "https://www.myscheme.gov.in/schemes/pmuy"
    meta = SchemeMeta(
        scheme_id="pmuy",
        name="PMUY",
        url=url,
        level="central",
    )
    pages = {url: b"<html><body><h2>Eligibility</h2><p>Women</p></body></html>"}
    fetcher = FakePageFetcher(pages)
    policy = RobotsPolicy(fetcher=FakeRobotsFetcher({"https://www.myscheme.gov.in": None}))
    limiter = RateLimiter(min_delay_s=3.0, clock=lambda: 0.0, sleeper=lambda _: None)

    raw_dir = tmp_path / "raw"
    clock_now = [datetime(2026, 11, 1, 10, 0, tzinfo=UTC)]

    # First crawl fetches and persists html + meta.json
    first = crawl_scheme(
        meta, raw_dir, fetcher, policy, limiter, max_age_days=7.0, now_fn=lambda: clock_now[0]
    )
    assert first is not None
    assert first.status == "fetched"
    assert len(fetcher.calls) == 1
    assert (raw_dir / "pmuy" / "source.html").exists()
    assert (raw_dir / "pmuy" / "meta.json").exists()

    # Within 7-day max-age hits cache (0 extra fetch calls)
    clock_now[0] = clock_now[0] + timedelta(days=3)
    second = crawl_scheme(
        meta, raw_dir, fetcher, policy, limiter, refresh=False, max_age_days=7.0,
        now_fn=lambda: clock_now[0],
    )
    assert second is not None
    assert second.status == "cached"
    assert len(fetcher.calls) == 1

    # Past 7-day max-age re-fetches; identical html -> "unchanged" and refreshes fetched_at
    clock_now[0] = clock_now[0] + timedelta(days=5)
    third = crawl_scheme(
        meta, raw_dir, fetcher, policy, limiter, refresh=False, max_age_days=7.0,
        now_fn=lambda: clock_now[0],
    )
    assert third is not None
    assert third.status == "unchanged"
    assert third.document.fetched_at == clock_now[0]
    assert len(fetcher.calls) == 2

    # Refresh with modified HTML updates cached artifact and reports "changed"
    pages[url] = b"<html><body><h2>Eligibility</h2><p>Updated</p></body></html>"
    fourth = crawl_scheme(
        meta, raw_dir, fetcher, policy, limiter, refresh=True, now_fn=lambda: clock_now[0]
    )
    assert fourth is not None
    assert fourth.status == "changed"
    assert fourth.document.sha256 != first.document.sha256


def test_crawl_seeds_skips_disallowed_urls(tmp_path: Path) -> None:
    seeds_file = tmp_path / "seeds.yaml"
    seeds_file.write_text(
        """
schemes:
  - scheme_id: allowed-one
    name: Allowed
    url: https://example.gov.in/schemes/allowed
    level: central
  - scheme_id: blocked-one
    name: Blocked
    url: https://example.gov.in/blocked/secret
    level: central
""",
        encoding="utf-8",
    )
    fetcher = FakePageFetcher({"https://example.gov.in/schemes/allowed": b"<html>ok</html>"})
    policy = RobotsPolicy(
        fetcher=FakeRobotsFetcher(
            {"https://example.gov.in": "User-agent: *\nDisallow: /blocked/\n"}
        )
    )
    limiter = RateLimiter(min_delay_s=0.0, clock=lambda: 0.0, sleeper=lambda _: None)

    results = crawl_seeds(
        seeds_file, tmp_path / "raw", fetcher, robots=policy, rate_limiter=limiter
    )
    assert [r.document.scheme_id for r in results] == ["allowed-one"]
    assert fetcher.calls == ["https://example.gov.in/schemes/allowed"]
