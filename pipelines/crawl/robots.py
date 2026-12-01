"""Polite robots.txt lookup and caching."""

from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

DEFAULT_USER_AGENT = "YojanaSahayakBot/0.1"


class RobotsFetcher(Protocol):
    """Interface for retrieving robots.txt content."""

    def fetch_robots_txt(self, robots_url: str) -> str | None:
        """Return robots.txt text, or None if not found / unreachable."""
        ...


class UrllibRobotsFetcher:
    """Standard-library robots.txt fetcher with timeout and User-Agent."""

    def __init__(self, user_agent: str = DEFAULT_USER_AGENT, timeout_s: float = 10.0) -> None:
        self.user_agent = user_agent
        self.timeout_s = timeout_s

    def fetch_robots_txt(self, robots_url: str) -> str | None:
        """Fetch robots.txt over HTTP(S), returning None on 404 or network error."""
        req = Request(robots_url, headers={"User-Agent": self.user_agent})
        try:
            with urlopen(req, timeout=self.timeout_s) as resp:  # noqa: S310
                charset = resp.headers.get_content_charset() or "utf-8"
                body: bytes = resp.read()
                return body.decode(charset, errors="replace")
        except (HTTPError, URLError, TimeoutError, ValueError):
            return None


class RobotsPolicy:
    """Per-origin cached robots.txt evaluator."""

    def __init__(
        self,
        fetcher: RobotsFetcher | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self._fetcher: RobotsFetcher = fetcher or UrllibRobotsFetcher(user_agent=user_agent)
        self._user_agent = user_agent
        self._cache: dict[str, RobotFileParser | None] = {}

    def is_allowed(self, url: str) -> bool:
        """Return True if crawling the given URL is permitted by origin robots.txt."""
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return False

        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._cache:
            robots_url = f"{origin}/robots.txt"
            content = self._fetcher.fetch_robots_txt(robots_url)
            if content is None:
                self._cache[origin] = None
            else:
                parser = RobotFileParser()
                parser.set_url(robots_url)
                parser.parse(content.splitlines())
                self._cache[origin] = parser

        cached_parser = self._cache[origin]
        if cached_parser is None:
            return True
        return cached_parser.can_fetch(self._user_agent, url)
