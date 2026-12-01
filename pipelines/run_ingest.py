"""CLI entrypoint to crawl seed schemes and parse them into data/processed/."""

import argparse
from pathlib import Path

from agent.models import RawDocument
from pipelines.crawl.crawler import (
    DEFAULT_MAX_AGE_DAYS,
    PlaywrightFetcher,
    RateLimiter,
    crawl_scheme,
    is_cache_fresh,
    load_seeds,
)
from pipelines.crawl.robots import RobotsPolicy
from pipelines.parse.pipeline import parse_raw_document, save_processed_scheme


def run_ingest(
    seeds_path: Path,
    raw_dir: Path,
    processed_dir: Path,
    *,
    parse_only: bool = False,
    refresh: bool = False,
    max_age_days: float = DEFAULT_MAX_AGE_DAYS,
    min_delay_s: float = 3.0,
) -> list[Path]:
    """Run crawl (unless parse_only=True) and parse steps across all seed schemes."""
    seeds = load_seeds(seeds_path)
    raw_docs: list[tuple[int, RawDocument]] = []

    if parse_only:
        for idx, meta in enumerate(seeds):
            meta_path = raw_dir / meta.scheme_id / "meta.json"
            if not meta_path.exists():
                raise FileNotFoundError(f"Missing cached raw metadata: {meta_path}")
            raw_docs.append(
                (idx, RawDocument.model_validate_json(meta_path.read_text(encoding="utf-8")))
            )
    else:
        needs_network = refresh or any(
            is_cache_fresh(meta, raw_dir, max_age_days=max_age_days) is None for meta in seeds
        )
        if not needs_network:
            for idx, meta in enumerate(seeds):
                cached = is_cache_fresh(meta, raw_dir, max_age_days=max_age_days)
                assert cached is not None
                print(f"[CACHED] {meta.scheme_id} -> {cached.content_path}")
                raw_docs.append((idx, cached))
        else:
            robots = RobotsPolicy()
            limiter = RateLimiter(min_delay_s=min_delay_s)
            with PlaywrightFetcher() as fetcher:
                for idx, meta in enumerate(seeds):
                    res = crawl_scheme(
                        meta=meta,
                        raw_dir=raw_dir,
                        fetcher=fetcher,
                        robots=robots,
                        rate_limiter=limiter,
                        refresh=refresh,
                        max_age_days=max_age_days,
                    )
                    if res is None:
                        print(f"[SKIP] Disallowed by robots.txt: {meta.url}")
                        continue
                    print(
                        f"[{res.status.upper()}] {meta.scheme_id} -> {res.document.content_path}"
                    )
                    raw_docs.append((idx, res.document))

    outputs: list[Path] = []
    for idx, raw_doc in raw_docs:
        processed = parse_raw_document(seeds[idx], raw_doc)
        out_path = save_processed_scheme(processed, processed_dir)
        section_names = [s.section_name for s in processed.sections]
        print(
            f"[PARSED] {processed.scheme_id} -> {out_path} "
            f"sections={section_names} refs={len(processed.references)}"
        )
        outputs.append(out_path)
    return outputs


def main() -> None:
    """Parse CLI arguments and run ingestion pipeline."""
    parser = argparse.ArgumentParser(description="Crawl and parse government scheme seed pages.")
    parser.add_argument("--seeds", type=Path, default=Path("data/seeds/schemes.yaml"))
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--processed-dir", type=Path, default=Path("data/processed"))
    parser.add_argument(
        "--parse-only", action="store_true", help="Skip crawl and parse cached raw."
    )
    parser.add_argument(
        "--refresh", action="store_true", help="Re-fetch URLs ignoring cache age."
    )
    parser.add_argument(
        "--max-age-days",
        type=float,
        default=DEFAULT_MAX_AGE_DAYS,
        help="Re-crawl cached pages older than this many days (default: 7).",
    )
    parser.add_argument("--delay", type=float, default=3.0, help="Seconds between requests.")
    args = parser.parse_args()

    run_ingest(
        seeds_path=args.seeds,
        raw_dir=args.raw_dir,
        processed_dir=args.processed_dir,
        parse_only=args.parse_only,
        refresh=args.refresh,
        max_age_days=args.max_age_days,
        min_delay_s=args.delay,
    )


if __name__ == "__main__":
    main()
