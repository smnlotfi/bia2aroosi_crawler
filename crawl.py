#!/usr/bin/env python3
"""Bia2Aroosi bridal beauty salon crawler with resume support."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from crawler.checkpoint import get_session
from crawler.exporter import export_fixture
from crawler.scraper import run_discovery, run_scrape
from crawler.utils import normalize_province_code


def main():
    parser = argparse.ArgumentParser(description="Crawl bia2aroosi bridal beauty salons")
    parser.add_argument(
        "--db",
        default=str(ROOT / "salon_crawler.db"),
        help="SQLite database path (default: salon_crawler.db)",
    )
    parser.add_argument(
        "--phase",
        choices=["all", "discover", "scrape", "export"],
        default="all",
        help="Which phase to run",
    )
    parser.add_argument(
        "--province",
        help="Limit to a single province code (e.g. 07 for Tehran, 30 for Alborz)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from checkpoint (default behaviour)",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Retry failed scrape jobs",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.5,
        help="Delay between HTTP requests in seconds",
    )
    parser.add_argument(
        "--output",
        help="Output fixture JSON path (default: output/suppliers_crawled.json)",
    )
    parser.add_argument(
        "--include-files",
        action="store_true",
        help="Include files.file records and image FKs (avatar, cover, logo, gallery, services)",
    )
    parser.add_argument(
        "--rebuild-export",
        action="store_true",
        help="Export all scraped+exported salons into a fresh fixture",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show crawl progress and exit",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Max salons to scrape in this run (for testing)",
    )
    args = parser.parse_args()
    province = normalize_province_code(args.province)

    session = get_session(args.db)

    if args.status:
        from collections import Counter
        from crawler.checkpoint import CrawlQueue, CrawlProvinceState
        from schema import Salon

        q_counts = Counter(r.status for r in session.query(CrawlQueue).all())
        provinces = session.query(CrawlProvinceState).all()
        print("Queue status:", dict(q_counts))
        print("Salons in DB:", session.query(Salon).count())
        for p in provinces:
            print(f"  Province {p.province_code}: {p.status} ({p.salon_count} queued)")
        session.close()
        return

    if args.phase in ("all", "discover"):
        print("=== Phase 1: Discovery ===")
        run_discovery(session, province_code=province, delay=args.delay)

    if args.phase in ("all", "scrape"):
        print("=== Phase 2: Scrape profiles + download images ===")
        if args.limit:
            from crawler.checkpoint import CrawlQueue
            from crawler.scraper import scrape_profile

            query = session.query(CrawlQueue).filter_by(status="pending")
            if province:
                query = query.filter_by(province_code=province)
            jobs = query.order_by(CrawlQueue.id).limit(args.limit).all()
            total = len(jobs)
            if total == 0:
                hint = f" for province {province}" if province else ""
                print(f"  No pending jobs{hint}. Run --phase discover first.")
            for i, job in enumerate(jobs, 1):
                print(f"  [{i}/{total}] scraping {job.slug}...")
                try:
                    scrape_profile(session, job, args.delay)
                except Exception as exc:
                    print(f"    ERROR: {exc}")
        else:
            run_scrape(
                session,
                province_code=province,
                retry_failed=args.retry_failed,
                delay=args.delay,
            )

    if args.phase in ("all", "export"):
        print("=== Phase 3: Export fixture ===")
        out = Path(args.output) if args.output else None
        export_fixture(
            session,
            output_path=out,
            province_code=province,
            include_exported=args.rebuild_export,
            mark_exported=not args.rebuild_export,
            include_files=args.include_files,
        )

    session.close()
    print("Done.")


if __name__ == "__main__":
    main()
