from __future__ import annotations

import argparse
import logging
import sys

from .config import MarketScannerSettings
from .market_scanner import PaperMarketScanner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Paper market scanner for abnormal Binance futures signals.")
    parser.add_argument("--once", action="store_true", help="Run one scan and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Print paper opens without writing trades.json.")
    parser.add_argument("--data-dir", help="Directory for paper trades, scanner state, and logs.")
    parser.add_argument("--interval", type=int, help="Loop scan interval in seconds.")
    parser.add_argument("--initial-balance", type=float, help="Initial paper account balance in USDT.")
    parser.add_argument("--max-open-positions", type=int, help="Maximum concurrent paper positions.")
    parser.add_argument("--position-pct", type=float, help="Paper margin percentage per position.")
    parser.add_argument("--leverage", type=float, help="Paper leverage multiplier.")
    parser.add_argument("--cooldown-hours", type=int, help="Same-symbol cooldown window.")
    parser.add_argument("--min-volume-m", type=float, help="Minimum 24h quote volume in million USDT.")
    parser.add_argument("--max-symbols", type=int, help="Limit symbols scanned after volume sorting; 0 scans all.")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging.")
    return parser


def configure_logging(settings: MarketScannerSettings, *, debug: bool = False) -> None:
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
    settings = MarketScannerSettings.from_env(
        data_dir=args.data_dir,
        interval=args.interval,
        initial_balance=args.initial_balance,
        max_open_positions=args.max_open_positions,
        position_pct=args.position_pct,
        leverage=args.leverage,
        cooldown_hours=args.cooldown_hours,
        min_volume_m=args.min_volume_m,
        max_symbols=args.max_symbols,
        dry_run=args.dry_run if args.dry_run else None,
    )
    configure_logging(settings, debug=args.debug)

    scanner = PaperMarketScanner(settings)
    try:
        if args.once:
            opened, candidates = scanner.run_once()
            logging.info("done: candidates %d, paper opened %d", candidates, opened)
            return 0
        scanner.run_forever()
        return 0
    except KeyboardInterrupt:
        logging.info("stopped by user")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
