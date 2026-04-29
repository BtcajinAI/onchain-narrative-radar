from __future__ import annotations

import argparse
import logging
import sys

from .config import OIFundingSettings
from .oi_funding import OIFundingRadar


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Binance OI expansion + funding-rate flip radar.")
    parser.add_argument("--once", action="store_true", help="Run one scan and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print alerts to logs instead of sending Telegram.")
    parser.add_argument("--data-dir", help="Directory for snapshots, alert history, and logs.")
    parser.add_argument("--interval", type=int, help="Loop scan interval in seconds.")
    parser.add_argument("--min-oi-change", type=float, help="Minimum 4-segment OI increase percentage.")
    parser.add_argument("--min-volume", type=float, help="Minimum 24h quote volume in USDT.")
    parser.add_argument("--dedup-hours", type=int, help="Do not alert the same symbol within this window.")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging.")
    return parser


def configure_logging(settings: OIFundingSettings, *, debug: bool = False) -> None:
    settings.ensure_dirs()
    level = logging.DEBUG if debug else logging.INFO
    formatter = logging.Formatter("[%(asctime)s] %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    root.addHandler(console)

    file_handler = logging.FileHandler(settings.log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = OIFundingSettings.from_env(
        data_dir=args.data_dir,
        interval=args.interval,
        min_oi_change_pct=args.min_oi_change,
        min_volume_usdt=args.min_volume,
        dedup_hours=args.dedup_hours,
        dry_run=args.dry_run if args.dry_run else None,
    )
    configure_logging(settings, debug=args.debug)

    radar = OIFundingRadar(settings)
    try:
        if args.once:
            pushed, found = radar.run_once()
            logging.info("done: found %d funding flips, pushed %d", found, pushed)
            return 0
        radar.run_forever()
        return 0
    except KeyboardInterrupt:
        logging.info("stopped by user")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
