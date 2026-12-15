"""Command-line interface.

python -m kohasearch.cli search "safe drinking water in cities" --method D
python -m kohasearch.cli search "water" --method A --json
python -m kohasearch.cli retention            # delete expired sidecar data
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from kohasearch.app_factory import build_services
from kohasearch.config import ConfigError, load_dotenv_file, load_settings
from kohasearch.rules.validation import ValidationError
from kohasearch.sidecar.repositories import SidecarRepository, connect_sidecar, utc_now


def _search(args: argparse.Namespace) -> int:
    overrides = {"ai": {"provider": args.provider}} if args.provider else None
    settings = load_settings(overrides=overrides)
    services = build_services(settings)
    services.adapter.warm_up()
    request = {"query": args.query, "method": args.method, "branch": args.branch, "page": args.page}
    try:
        result = services.adapter.search(request)
    except ValidationError as exc:
        print(f"Invalid request: {exc.field}: {exc.message}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(asdict(result), indent=2))
        return 0
    print(f"run {result.run_id} method {result.method} status {result.status}")
    if result.fallback_used:
        print(f"FALLBACK: standard search used (reason: {result.fallback_reason})")
    for item in result.items:
        print(f"{item.rank:>3}. [{item.label}] {item.title} / {item.author} (#{item.biblionumber})")
    if result.pending_review:
        print(f"{result.pending_review} tentative AI match(es) sent to librarian review")
    print(f"latency ms: {result.latency_ms}")
    return 0


def _retention(_: argparse.Namespace) -> int:
    settings = load_settings()
    sidecar = SidecarRepository(connect_sidecar(settings.path("paths.sidecar_db")))
    counts = sidecar.purge_expired(utc_now(), int(settings.get("retention.review_days")))
    print(json.dumps({"deleted": counts}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    load_dotenv_file()
    parser = argparse.ArgumentParser(prog="kohasearch")
    sub = parser.add_subparsers(dest="command", required=True)
    search = sub.add_parser("search", help="run one search")
    search.add_argument("query")
    search.add_argument("--method", default="D", choices=["A", "B", "C", "D"])
    search.add_argument("--branch", default=None)
    search.add_argument("--page", default=1, type=int)
    search.add_argument("--provider", default=None, help="override ai.provider")
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=_search)
    retention = sub.add_parser("retention", help="delete expired sidecar data")
    retention.set_defaults(func=_retention)
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
