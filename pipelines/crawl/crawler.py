"""Polite Playwright crawler with robots.txt, rate limiting, max-age cache, and sha256."""

import contextlib
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol

import yaml

from agent.models import DocType, RawDocument, SchemeMeta
from pipelines.crawl.robots import DEFAULT_USER_AGENT, RobotsPolicy

if TYPE_CHECKING:
    from playwright.sync_api import Browser, BrowserContext, Playwright

DEFAULT_MAX_AGE_DAYS = 7.0
CrawlStatus = Literal["fetched", "cached", "changed", "unchanged"]


@dataclass(frozen=True)
class FetchedPayload:
    """Raw bytes and metadata returned by a PageFetcher."""

    url: str
    content: bytes
    doc_type: DocType
    status_code: int = 200
    content_type: str = "text/html"


class PageFetcher(Protocol):
    """Interface for fetching scheme pages or PDFs."""

    def fetch(self, url: str) -> FetchedPayload:
        """Fetch raw bytes for the given URL."""
        ...


class PlaywrightFetcher:
    """Headless Chromium fetcher that waits for JS-rendered scheme sections."""

    def __init__(
        self,
        timeout_ms: int = 45_000,
        render_wait_ms: int = 12_000,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self._timeout_ms = timeout_ms
        self._render_wait_ms = render_wait_ms
        self._user_agent = user_agent
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None

    def __enter__(self) -> "PlaywrightFetcher":
        from playwright.sync_api import sync_playwright

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=True)
        self._context = self._browser.new_context(user_agent=self._user_agent)
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        if self._context is not None:
            self._context.close()
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()

    def fetch(self, url: str) -> FetchedPayload:
        """Navigate to url, wait for myScheme JS sections to render, and return bytes."""
        if self._context is None:
            with self:
                return self.fetch(url)

        assert self._context is not None
        if url.lower().endswith(".pdf"):
            api_resp = self._context.request.get(url, timeout=self._timeout_ms)
            return FetchedPayload(
                url=url,
                content=api_resp.body(),
                doc_type="pdf",
                status_code=api_resp.status,
                content_type=api_resp.headers.get("content-type", "application/pdf"),
            )

        page = self._context.new_page()
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=self._timeout_ms)
            status_code = response.status if response is not None else 200
            content_type = (
                response.headers.get("content-type", "text/html")
                if response is not None
                else "text/html"
            )

            if "application/pdf" in content_type.lower() and response is not None:
                return FetchedPayload(
                    url=url,
                    content=response.body(),
                    doc_type="pdf",
                    status_code=status_code,
                    content_type=content_type,
                )

            with contextlib.suppress(Exception):
                page.wait_for_load_state("networkidle", timeout=self._render_wait_ms)

            # Wait for rendered scheme content (e.g. Eligibility / Benefits / Details sections)
            with contextlib.suppress(Exception):
                page.wait_for_function(
                    """() => {
                        const text = (document.body?.innerText || '').toLowerCase();
                        return text.includes('eligibility') || text.includes('पात्रता')
                            || text.includes('benefits') || text.includes('लाभ');
                    }""",
                    timeout=self._render_wait_ms,
                )

            # Click collapsed FAQ triggers in case a page lazy-renders FAQ answers on expand
            with contextlib.suppress(Exception):
                faq_triggers = page.locator("#faqs .cursor-pointer").all()
                for trigger in faq_triggers:
                    trigger.click(timeout=1_000)

            page.evaluate(
                """() => {
                    window.scrollTo(0, document.body.scrollHeight);
                    window.scrollTo(0, 0);
                }"""
            )
            page.wait_for_timeout(800)
            html_bytes = page.content().encode("utf-8")
            return FetchedPayload(
                url=url,
                content=html_bytes,
                doc_type="html",
                status_code=status_code,
                content_type=content_type,
            )
        finally:
            page.close()


class RateLimiter:
    """Enforces a minimum delay between consecutive outbound HTTP requests."""

    def __init__(
        self,
        min_delay_s: float = 3.0,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_delay_s = min_delay_s
        self._clock = clock
        self._sleeper = sleeper
        self._last_request_ts: float | None = None

    def wait_if_needed(self) -> None:
        """Sleep until at least min_delay_s has elapsed since the previous request."""
        now = self._clock()
        if self._last_request_ts is not None:
            elapsed = now - self._last_request_ts
            remaining = self.min_delay_s - elapsed
            if remaining > 0:
                self._sleeper(remaining)
                now = self._clock()
        self._last_request_ts = now


def compute_sha256(content: bytes) -> str:
    """Return lowercase hexadecimal SHA-256 digest for content."""
    return hashlib.sha256(content).hexdigest()


def load_seeds(seeds_path: Path) -> list[SchemeMeta]:
    """Load and validate scheme seed entries from YAML."""
    data = yaml.safe_load(seeds_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "schemes" not in data:
        raise ValueError(f"Expected top-level 'schemes' key in {seeds_path}")
    raw_schemes = data["schemes"]
    if not isinstance(raw_schemes, list):
        raise ValueError(f"Expected 'schemes' list in {seeds_path}")
    return [SchemeMeta.model_validate(item) for item in raw_schemes]


@dataclass(frozen=True)
class CrawlResult:
    """Summary of crawling a single seed URL."""

    document: RawDocument
    status: CrawlStatus


def _resolve_cached_path(content_path: Path, raw_dir: Path) -> Path:
    if content_path.is_absolute():
        return content_path
    if content_path.exists():
        return content_path
    return raw_dir.parent.parent / content_path


def is_cache_fresh(
    meta: SchemeMeta,
    raw_dir: Path,
    *,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
    now_fn: Callable[[], datetime] | None = None,
) -> RawDocument | None:
    """Return cached RawDocument if present, valid, and younger than max_age_days."""
    meta_path = raw_dir / meta.scheme_id / "meta.json"
    if not meta_path.exists():
        return None
    existing_doc = RawDocument.model_validate_json(meta_path.read_text(encoding="utf-8"))
    cached_file = _resolve_cached_path(existing_doc.content_path, raw_dir)
    if existing_doc.url != str(meta.url) or not cached_file.exists():
        return None

    now = (now_fn or (lambda: datetime.now(UTC)))()
    fetched_at = existing_doc.fetched_at
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=UTC)
    if (now - fetched_at) < timedelta(days=max_age_days):
        return existing_doc
    return None


def crawl_scheme(
    meta: SchemeMeta,
    raw_dir: Path,
    fetcher: PageFetcher,
    robots: RobotsPolicy,
    rate_limiter: RateLimiter,
    *,
    refresh: bool = False,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
    now_fn: Callable[[], datetime] | None = None,
) -> CrawlResult | None:
    """Crawl a single scheme URL into data/raw/<scheme_id>/ if allowed by robots.txt."""
    url = str(meta.url)
    scheme_dir = raw_dir / meta.scheme_id
    meta_path = scheme_dir / "meta.json"
    now_provider = now_fn or (lambda: datetime.now(UTC))

    existing_doc: RawDocument | None = None
    if meta_path.exists():
        existing_doc = RawDocument.model_validate_json(meta_path.read_text(encoding="utf-8"))
        if not refresh:
            fresh_doc = is_cache_fresh(
                meta, raw_dir, max_age_days=max_age_days, now_fn=now_provider
            )
            if fresh_doc is not None:
                return CrawlResult(document=fresh_doc, status="cached")

    if not robots.is_allowed(url):
        return None

    rate_limiter.wait_if_needed()
    payload = fetcher.fetch(url)
    new_hash = compute_sha256(payload.content)
    timestamp = now_provider()

    if existing_doc is not None and existing_doc.url == url and existing_doc.sha256 == new_hash:
        refreshed_doc = existing_doc.model_copy(update={"fetched_at": timestamp})
        meta_path.write_text(refreshed_doc.model_dump_json(indent=2), encoding="utf-8")
        return CrawlResult(document=refreshed_doc, status="unchanged")

    scheme_dir.mkdir(parents=True, exist_ok=True)
    ext = "pdf" if payload.doc_type == "pdf" else "html"
    content_file = scheme_dir / f"source.{ext}"
    content_file.write_bytes(payload.content)

    status: CrawlStatus = (
        "changed" if existing_doc is not None and existing_doc.url == url else "fetched"
    )
    doc = RawDocument(
        scheme_id=meta.scheme_id,
        url=url,
        doc_type=payload.doc_type,
        content_path=content_file,
        fetched_at=timestamp,
        sha256=new_hash,
        status_code=payload.status_code,
        lang=meta.lang,
    )
    meta_path.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
    return CrawlResult(document=doc, status=status)


def crawl_seeds(
    seeds_path: Path,
    raw_dir: Path,
    fetcher: PageFetcher,
    *,
    robots: RobotsPolicy | None = None,
    min_delay_s: float = 3.0,
    refresh: bool = False,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
    rate_limiter: RateLimiter | None = None,
) -> list[CrawlResult]:
    """Crawl all schemes listed in seeds_path politely and return CrawlResult items."""
    seeds = load_seeds(seeds_path)
    policy = robots or RobotsPolicy()
    limiter = rate_limiter or RateLimiter(min_delay_s=min_delay_s)

    results: list[CrawlResult] = []
    for meta in seeds:
        result = crawl_scheme(
            meta=meta,
            raw_dir=raw_dir,
            fetcher=fetcher,
            robots=policy,
            rate_limiter=limiter,
            refresh=refresh,
            max_age_days=max_age_days,
        )
        if result is not None:
            results.append(result)
    return results
