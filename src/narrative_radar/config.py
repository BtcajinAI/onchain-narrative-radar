from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), _strip_quotes(value))


def load_default_env() -> None:
    load_env_file(Path.cwd() / ".env")
    load_env_file(Path.home() / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or value == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    scan_interval: int
    max_alerts_per_scan: int
    telegram_bot_token: str
    telegram_chat_id: str
    dry_run: bool
    request_timeout: float = 15.0
    momentum_consecutive_up: int = 3

    @property
    def db_file(self) -> Path:
        return self.data_dir / "narrative_history.db"

    @property
    def log_file(self) -> Path:
        return self.data_dir / "narrative_radar.log"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: str | None = None,
        interval: int | None = None,
        max_alerts: int | None = None,
        dry_run: bool | None = None,
    ) -> "Settings":
        load_default_env()

        raw_dir = data_dir or os.getenv("RADAR_DATA_DIR") or "~/crypto-trading"
        return cls(
            data_dir=Path(raw_dir).expanduser().resolve(),
            scan_interval=interval if interval is not None else _env_int("SCAN_INTERVAL", 30),
            max_alerts_per_scan=max_alerts
            if max_alerts is not None
            else _env_int("MAX_ALERTS_PER_SCAN", 8),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN", ""),
            telegram_chat_id=os.getenv("TG_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", ""),
            dry_run=dry_run if dry_run is not None else _env_bool("DRY_RUN", False),
        )


@dataclass(frozen=True)
class OIFundingSettings:
    data_dir: Path
    scan_interval: int
    min_oi_change_pct: float
    min_volume_usdt: float
    dedup_hours: int
    telegram_bot_token: str
    telegram_chat_id: str
    dry_run: bool
    request_timeout: float = 15.0

    @property
    def alert_history_file(self) -> Path:
        return self.data_dir / "oi_funding_alerts.json"

    @property
    def funding_snapshot_file(self) -> Path:
        return self.data_dir / "fr_snapshot.json"

    @property
    def log_file(self) -> Path:
        return self.data_dir / "oi_funding_radar.log"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: str | None = None,
        interval: int | None = None,
        min_oi_change_pct: float | None = None,
        min_volume_usdt: float | None = None,
        dedup_hours: int | None = None,
        dry_run: bool | None = None,
    ) -> "OIFundingSettings":
        load_default_env()

        raw_dir = data_dir or os.getenv("RADAR_DATA_DIR") or "~/crypto-trading"
        return cls(
            data_dir=Path(raw_dir).expanduser().resolve(),
            scan_interval=interval if interval is not None else _env_int("OI_SCAN_INTERVAL", 60),
            min_oi_change_pct=min_oi_change_pct
            if min_oi_change_pct is not None
            else _env_float("OI_MIN_CHANGE_PCT", 8.0),
            min_volume_usdt=min_volume_usdt
            if min_volume_usdt is not None
            else _env_float("OI_MIN_VOLUME_USDT", 0.0),
            dedup_hours=dedup_hours if dedup_hours is not None else _env_int("OI_DEDUP_HOURS", 24),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN", ""),
            telegram_chat_id=os.getenv("TG_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", ""),
            dry_run=dry_run if dry_run is not None else _env_bool("DRY_RUN", False),
        )


@dataclass(frozen=True)
class HeatLongSettings:
    data_dir: Path
    scan_interval: int
    vol_surge_mult: float
    min_vol_usd: float
    min_oi_delta_pct: float
    min_oi_usd: float
    max_volume_scan: int
    square_candidate_limit: int
    telegram_bot_token: str
    telegram_chat_id: str
    dry_run: bool
    request_timeout: float = 15.0

    @property
    def heat_history_file(self) -> Path:
        return self.data_dir / "heat_history.json"

    @property
    def log_file(self) -> Path:
        return self.data_dir / "heat_long_radar.log"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: str | None = None,
        interval: int | None = None,
        vol_surge_mult: float | None = None,
        min_vol_usd: float | None = None,
        min_oi_delta_pct: float | None = None,
        min_oi_usd: float | None = None,
        max_volume_scan: int | None = None,
        square_candidate_limit: int | None = None,
        dry_run: bool | None = None,
    ) -> "HeatLongSettings":
        load_default_env()

        raw_dir = data_dir or os.getenv("RADAR_DATA_DIR") or "~/crypto-trading"
        return cls(
            data_dir=Path(raw_dir).expanduser().resolve(),
            scan_interval=interval if interval is not None else _env_int("HEAT_SCAN_INTERVAL", 300),
            vol_surge_mult=vol_surge_mult
            if vol_surge_mult is not None
            else _env_float("HEAT_VOL_SURGE_MULT", 2.5),
            min_vol_usd=min_vol_usd if min_vol_usd is not None else _env_float("HEAT_MIN_VOL_USD", 20_000_000),
            min_oi_delta_pct=min_oi_delta_pct
            if min_oi_delta_pct is not None
            else _env_float("HEAT_MIN_OI_DELTA_PCT", 3.0),
            min_oi_usd=min_oi_usd if min_oi_usd is not None else _env_float("HEAT_MIN_OI_USD", 2_000_000),
            max_volume_scan=max_volume_scan
            if max_volume_scan is not None
            else _env_int("HEAT_MAX_VOLUME_SCAN", 120),
            square_candidate_limit=square_candidate_limit
            if square_candidate_limit is not None
            else _env_int("HEAT_SQUARE_CANDIDATE_LIMIT", 80),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN", ""),
            telegram_chat_id=os.getenv("TG_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", ""),
            dry_run=dry_run if dry_run is not None else _env_bool("DRY_RUN", False),
        )


@dataclass(frozen=True)
class MarketScannerSettings:
    data_dir: Path
    scan_interval: int
    initial_balance: float
    max_open_positions: int
    position_pct: float
    leverage: float
    cooldown_hours: int
    min_volume_m: float
    max_symbols: int
    telegram_bot_token: str
    telegram_chat_id: str
    dry_run: bool
    request_timeout: float = 15.0

    @property
    def trades_file(self) -> Path:
        return self.data_dir / "trades.json"

    @property
    def state_file(self) -> Path:
        return self.data_dir / "scanner_state.json"

    @property
    def log_file(self) -> Path:
        return self.data_dir / "market_scanner.log"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: str | None = None,
        interval: int | None = None,
        initial_balance: float | None = None,
        max_open_positions: int | None = None,
        position_pct: float | None = None,
        leverage: float | None = None,
        cooldown_hours: int | None = None,
        min_volume_m: float | None = None,
        max_symbols: int | None = None,
        dry_run: bool | None = None,
    ) -> "MarketScannerSettings":
        load_default_env()

        raw_dir = data_dir or os.getenv("RADAR_DATA_DIR") or "~/crypto-trading"
        return cls(
            data_dir=Path(raw_dir).expanduser().resolve(),
            scan_interval=interval if interval is not None else _env_int("MARKET_SCAN_INTERVAL", 60),
            initial_balance=initial_balance
            if initial_balance is not None
            else _env_float("MARKET_INITIAL_BALANCE", 100.0),
            max_open_positions=max_open_positions
            if max_open_positions is not None
            else _env_int("MARKET_MAX_OPEN_POSITIONS", 3),
            position_pct=position_pct if position_pct is not None else _env_float("MARKET_POSITION_PCT", 30.0),
            leverage=leverage if leverage is not None else _env_float("MARKET_LEVERAGE", 3.0),
            cooldown_hours=cooldown_hours
            if cooldown_hours is not None
            else _env_int("MARKET_COOLDOWN_HOURS", 4),
            min_volume_m=min_volume_m if min_volume_m is not None else _env_float("MARKET_MIN_VOLUME_M", 10.0),
            max_symbols=max_symbols if max_symbols is not None else _env_int("MARKET_MAX_SYMBOLS", 0),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TG_BOT_TOKEN", ""),
            telegram_chat_id=os.getenv("TG_CHAT_ID") or os.getenv("TELEGRAM_CHAT_ID", ""),
            dry_run=dry_run if dry_run is not None else _env_bool("DRY_RUN", False),
        )
