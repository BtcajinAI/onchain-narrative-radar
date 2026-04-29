from __future__ import annotations

import argparse
import logging
import sys

from .config import HeatLongSettings
from .heat_long import HeatLongRadar


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Heat + funding + OI long-side radar.")
    parser.add_argument("--once", action="store_true", help="Run one scan and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print report to logs instead of sending Telegram.")
    parser.add_argument("--data-dir", help="Directory for heat history and logs.")
    parser.add_argument("--interval", type=int, help="Loop scan interval in seconds.")
    parser.add_argument("--vol-surge-mult", type=float, help="Volume surge multiple over recent daily average.")
    parser.add_argument("--min-vol-usd", type=float, help="Minimum 24h quote volume for volume-surge scan.")
    parser.add_argument("--min-oi-delta", type=float, help="Minimum 6h OI move to keep in OI map.")
    parser.add_argument("--min-oi-usd", type=float, help="Minimum OI USD value to keep in OI map.")
    parser.add_argument("--max-volume-scan", type=int, help="Max high-volume symbols to check for daily volume surge.")
    parser.add_argument("--square-candidate-limit", type=int, help="Max candidate coins to query from Binance Square.")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging.")
    return parser


def configure_logging(settings: HeatLongSettings, *, debug: bool = False) -> None:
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
    settings = HeatLongSettings.from_env(
        data_dir=args.data_dir,
        interval=args.interval,
        vol_surge_mult=args.vol_surge_mult,
        min_vol_usd=args.min_vol_usd,
        min_oi_delta_pct=args.min_oi_delta,
        min_oi_usd=args.min_oi_usd,
        max_volume_scan=args.max_volume_scan,
        square_candidate_limit=args.square_candidate_limit,
        dry_run=args.dry_run if args.dry_run else None,
    )
    configure_logging(settings, debug=args.debug)

    radar = HeatLongRadar(settings)
    try:
        if args.once:
            pushed, found = radar.run_once()
            logging.info("done: hot coins %d, reports sent %d", found, pushed)
            return 0
        radar.run_forever()
        return 0
    except KeyboardInterrupt:
        logging.info("stopped by user")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
