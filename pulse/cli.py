"""
cli.py — Review Pulse command-line interface.

Commands
--------
  run       Run the full pipeline for a product and ISO week.
  dry-run   Run the full pipeline but skip all MCP writes.
  backfill  Run the pipeline sequentially for a range of ISO weeks.
  status    Show the ledger status for a product / ISO week.

Usage
-----
  python -m pulse.cli run --product groww
  python -m pulse.cli run --product groww --iso-week 2026-W23
  python -m pulse.cli dry-run --product groww
  python -m pulse.cli backfill --product groww --from-week 2026-W01 --to-week 2026-W10
  python -m pulse.cli status --product groww
  python -m pulse.cli status --product groww --iso-week 2026-W23
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, timedelta
from typing import Optional


def _configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )


def _current_iso_week() -> str:
    """Return the ISO week string for the previous complete week (safe default)."""
    today = date.today()
    # Go back to last Monday
    last_monday = today - timedelta(days=today.weekday() + 7)
    iso_cal = last_monday.isocalendar()
    return f"{iso_cal[0]}-W{iso_cal[1]:02d}"


def _iso_week_range(from_week: str, to_week: str):
    """Yield ISO week strings from from_week to to_week inclusive."""
    import re
    pattern = re.compile(r"(\d{4})-W(\d{2})")

    def parse(s: str):
        m = pattern.match(s)
        if not m:
            raise ValueError(f"Invalid ISO week format: {s!r}. Expected YYYY-Www.")
        return int(m.group(1)), int(m.group(2))

    def to_date(year: int, week: int) -> date:
        return date.fromisocalendar(year, week, 1)  # Monday of that week

    def from_date(d: date) -> str:
        iso = d.isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"

    start_y, start_w = parse(from_week)
    end_y, end_w = parse(to_week)
    current = to_date(start_y, start_w)
    end = to_date(end_y, end_w)

    while current <= end:
        yield from_date(current)
        current += timedelta(weeks=1)


# ─── Command handlers ──────────────────────────────────────────────────────────

def cmd_run(args: argparse.Namespace) -> int:
    from pulse.agent.orchestrator import Orchestrator

    iso_week = args.iso_week or _current_iso_week()
    print(f"[pulse run] product={args.product}  iso_week={iso_week}  email_mode={args.email_mode or 'config default'}")

    orch = Orchestrator(dry_run=False, email_mode=args.email_mode)
    try:
        result = orch.run(product=args.product, iso_week=iso_week)
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(f"[ERROR] Run failed: {exc}", file=sys.stderr)
        return 1


def cmd_dry_run(args: argparse.Namespace) -> int:
    from pulse.agent.orchestrator import Orchestrator

    iso_week = args.iso_week or _current_iso_week()
    print(f"[pulse dry-run] product={args.product}  iso_week={iso_week}")
    print("NOTE: No MCP writes will be made. This is a dry run.")

    orch = Orchestrator(dry_run=True)
    try:
        result = orch.run(product=args.product, iso_week=iso_week)
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(f"[ERROR] Dry run failed: {exc}", file=sys.stderr)
        return 1


def cmd_backfill(args: argparse.Namespace) -> int:
    from pulse.agent.orchestrator import Orchestrator

    weeks = list(_iso_week_range(args.from_week, args.to_week))
    print(f"[pulse backfill] product={args.product}  weeks={weeks[0]} → {weeks[-1]} ({len(weeks)} weeks)")

    orch = Orchestrator(dry_run=args.dry_run, email_mode=args.email_mode)
    errors = []
    for week in weeks:
        print(f"\n--- Backfilling {week} ---")
        try:
            result = orch.run(product=args.product, iso_week=week)
            status = result.get("status", "?")
            print(f"    ✓ {week}: {status}")
        except Exception as exc:
            print(f"    ✗ {week}: {exc}", file=sys.stderr)
            errors.append((week, str(exc)))

    if errors:
        print(f"\n[backfill] Completed with {len(errors)} error(s):")
        for w, e in errors:
            print(f"  {w}: {e}")
        return 1

    print(f"\n[backfill] All {len(weeks)} weeks completed successfully.")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    from pulse.ledger.store import LedgerStore

    store = LedgerStore()

    if args.iso_week:
        run = store.get_completed_run(args.product, args.iso_week)
        if run:
            deliveries = store.get_deliveries(run.run_id)
            print(json.dumps(
                {
                    "run": run.model_dump(),
                    "deliveries": [d.model_dump() for d in deliveries],
                },
                indent=2,
            ))
        else:
            print(f"No completed run found for product={args.product!r} iso_week={args.iso_week!r}")
        return 0

    # List recent runs
    runs = store.list_runs(product=args.product, limit=20)
    if not runs:
        print(f"No runs found for product={args.product!r}")
        return 0

    print(f"Recent runs for product={args.product!r}:")
    for r in runs:
        completed = r.completed_at or "-"
        print(f"  {r.iso_week}  {r.status:10s}  reviews={r.review_count}  run_id={r.run_id}  completed={completed}")
    return 0


# ─── Argument parser ───────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulse",
        description="Review Pulse — weekly Google Play Store review analysis for Groww.",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # ── run ───────────────────────────────────────────────────────────────────
    p_run = subparsers.add_parser("run", help="Run the full pipeline for a product and ISO week.")
    p_run.add_argument("--product", required=True, help="Product slug, e.g. groww")
    p_run.add_argument(
        "--iso-week",
        dest="iso_week",
        default=None,
        help="ISO 8601 week e.g. 2026-W23. Defaults to the previous complete week.",
    )
    p_run.add_argument(
        "--email-mode",
        dest="email_mode",
        choices=["draft", "send"],
        default=None,
        help="Override email mode from product config.",
    )

    # ── dry-run ───────────────────────────────────────────────────────────────
    p_dry = subparsers.add_parser("dry-run", help="Run the full pipeline without any MCP writes.")
    p_dry.add_argument("--product", required=True, help="Product slug, e.g. groww")
    p_dry.add_argument("--iso-week", dest="iso_week", default=None)

    # ── backfill ──────────────────────────────────────────────────────────────
    p_back = subparsers.add_parser(
        "backfill", help="Run the pipeline for a range of ISO weeks (idempotent)."
    )
    p_back.add_argument("--product", required=True)
    p_back.add_argument("--from-week", required=True, dest="from_week", help="Start ISO week e.g. 2026-W01")
    p_back.add_argument("--to-week", required=True, dest="to_week", help="End ISO week e.g. 2026-W10")
    p_back.add_argument("--dry-run", dest="dry_run", action="store_true", help="Skip MCP writes")
    p_back.add_argument("--email-mode", dest="email_mode", choices=["draft", "send"], default=None)

    # ── status ────────────────────────────────────────────────────────────────
    p_status = subparsers.add_parser("status", help="Show run ledger status.")
    p_status.add_argument("--product", required=True)
    p_status.add_argument("--iso-week", dest="iso_week", default=None)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    _configure_logging(verbose=args.verbose)

    dispatch = {
        "run": cmd_run,
        "dry-run": cmd_dry_run,
        "backfill": cmd_backfill,
        "status": cmd_status,
    }

    handler = dispatch.get(args.command)
    if handler is None:
        parser.print_help()
        return 1

    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
