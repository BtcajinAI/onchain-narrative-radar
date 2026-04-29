from __future__ import annotations

import argparse
import logging
import sys

from .config import Settings
from .scanner import NarrativeRadar


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="On-chain narrative and momentum radar.")
    parser.add_argument("--once", action="store_true", help="Run one scan and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print alerts to logs instead of sending Telegram.")
    parser.add_argument("--data-dir", help="Directory for SQLite DB and logs.")
    parser.add_argument("--interval", type=int, help="Scan interval in seconds.")
    parser.add_argument("--max-alerts", type=int, help="Maximum Telegram alerts per scan.")
    parser.add_argument("--no-startup-message", action="store_true", help="Do not send startup notification.")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging.")
    return parser


def configure_logging(settings: Settings, *, debug: bool = False) -> None:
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
    settings = Settings.from_env(
        data_dir=args.data_dir,
        interval=args.interval,
        max_alerts=args.max_alerts,
        dry_run=args.dry_run if args.dry_run else None,
    )
    configure_logging(settings, debug=args.debug)

    radar = NarrativeRadar(settings)
    try:
        if args.once:
            pushed, found = radar.run_once()
            logging.info("done: found %d alerts, pushed %d", found, pushed)
            return 0
        radar.run_forever(startup_message=not args.no_startup_message)
        return 0
    except KeyboardInterrupt:
        logging.info("stopped by user")
        return 130
    finally:
        radar.close()


if __name__ == "__main__":
    raise SystemExit(main())
