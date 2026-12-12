"""Typed loader for ``config/default.toml``.

Every key of the TOML file must map to a field below and vice versa: a missing
or unknown key raises :class:`ConfigError` (no silent defaults).
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import sys
import tomllib
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints

CONFIG_ENV_VAR = "MTGTOOL_CONFIG"
DATA_DIR_ENV_VAR = "MTGTOOL_DATA_DIR"
APP_DIR_NAME = "mtgtool"
SECRETS_FILE_NAME = "secrets.env"
SECRETS_FILE_MODE = 0o600
_REPO_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    """Raised when the configuration file is missing keys or has wrong types."""


@dataclass(frozen=True, slots=True)
class Paths:
    data_dir: str
    db: str
    cache_dir: str
    game_changers: str
    roles_rules: str
    overrides: str
    user_exclude: str
    drivers: str


@dataclass(frozen=True, slots=True)
class Sync:
    timeout_s: float
    retries: int
    backoff_base_s: float
    user_agent: str
    accept: str
    download_chunk_bytes: int
    db_batch_size: int
    rate_limit: dict[str, float]
    ttl_hours: dict[str, float]


@dataclass(frozen=True, slots=True)
class Scryfall:
    bulk_url: str
    oracle_type: str
    tags_type: str
    default_type: str
    excluded_layouts: tuple[str, ...]
    excluded_set_types: tuple[str, ...]
    face_separator: str


@dataclass(frozen=True, slots=True)
class Tags:
    otags: tuple[str, ...]
    exclude: dict[str, tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class Edhrec:
    max_themes: int


@dataclass(frozen=True, slots=True)
class CardTraderPrices:
    condition_min: str
    languages: tuple[str, ...]
    exclude_foil: bool


@dataclass(frozen=True, slots=True)
class Prices:
    source_priority: tuple[str, ...]
    basic_land_cents: int
    missing_price_cents: int
    cardtrader_max_calls: int
    cardmarket_field: str
    cardmarket_url: str
    cardtrader: CardTraderPrices


@dataclass(frozen=True, slots=True)
class FinisherCfg:
    text_intensity: float
    drain_repeatable_intensity: float
    big_power: int
    big_intensity: float
    evasive_power: int
    evasive_keywords: tuple[str, ...]
    unblockable_text: str


@dataclass(frozen=True, slots=True)
class Classify:
    otag_base: float
    tutor_cmc_low: int
    tutor_cheap_mult: float
    removal_instant_mult: float
    removal_cheap_cmc: int
    removal_cheap_mult: float
    removal_exile_mult: float
    wipe_onesided_mult: float
    draw_repeatable_min: float
    draw_per_card: float
    draw_base: float
    draw_x_amount: int
    ramp_mana_div: float
    ramp_mult_min: float
    ramp_mult_max: float
    fast_mana_intensity: float
    fast_mana_net_min: int
    land_intensity: float
    x_amount: int
    typal_produce_weight: float
    typal_consume_weight: float
    mana_words: dict[str, int]
    number_words: dict[str, int]
    tutor_scope: dict[str, float]
    tutor_dest: dict[str, float]
    removal_scope: dict[str, float]
    finisher: FinisherCfg


@dataclass(frozen=True, slots=True)
class Theme:
    min_decks: int
    top_k: int
    min_mechanic_score: float
    on_theme_min_inclusion: float
    secondary_ratio: float
    popularity_exp: float
    to_mechanic: dict[str, str]


@dataclass(frozen=True, slots=True)
class Metrics:
    sat_ref: float
    mdfc_land_weight: float
    rock_src_weight: float
    rock_src_weight_hi: float
    rock_hi_cmc: int
    dork_src_weight: float
    cheap_cmc: int
    draw_on_turn_one: int
    ramp_as_mana: float
    cast_exp: float
    color_target: float
    commander_synergy_mult: float
    syn_k: float
    edh_syn_ref: float
    w_internal: float
    w_edhrec: float
    early_combo_cmc: int
    n_opponents: int
    karsten_base: float
    karsten_per_mv: float
    karsten_per_cheap: float
    curve_cheap_max: int
    curve_top_end_min: int
    curve_low_avg: float
    curve_mid_avg: float
    hist_max_bucket: int
    n_cards: int
    hubs_top: int
    combo_three_piece: int
    combo_score_two_card: float
    combo_score_three_piece: float
    combo_score_any: float
    combo_score_near: float
    combo_access_base: float
    combo_access_tutor: float
    combo_tutor_k: float
    tutor_quality_scale: float
    no_sim_keep_rate: float
    theme_red_k: float
    drain_kill_life: int
    drain_max_turn: int
    drain_round_turns: tuple[int, ...]
    drain_cum_turns: tuple[int, ...]
    drain_score_turn: int
    cast_weight_by_role: dict[str, float]


@dataclass(frozen=True, slots=True)
class Drain:
    trigger_rate: dict[str, float]


@dataclass(frozen=True, slots=True)
class PillarConsistency:
    w_tutor: float
    tutor_k: float
    w_draw: float
    draw_k: float
    w_land_ok: float
    land_ok_range: float
    w_keep_rate: float
    w_land_drops: float
    w_theme: float


@dataclass(frozen=True, slots=True)
class PillarEfficiency:
    w_curve: float
    curve_ref_avg: float
    curve_ref_span: float
    tapped_penalty: float
    w_ramp: float
    ramp_k: float
    w_fast_mana: float
    fast_mana_k: float
    w_castability: float
    ritual_weight: float


@dataclass(frozen=True, slots=True)
class PillarInteraction:
    w_removal: float
    removal_k: float
    w_wipe: float
    wipe_k: float
    w_counter: float
    counter_k: float
    w_protection: float
    protection_k: float
    w_instant: float


@dataclass(frozen=True, slots=True)
class PillarWin:
    w_combo: float
    w_finisher: float
    finisher_k: float
    w_drain: float
    w_synergy: float


@dataclass(frozen=True, slots=True)
class Pillars:
    consistency: PillarConsistency
    efficiency: PillarEfficiency
    interaction: PillarInteraction
    win: PillarWin


@dataclass(frozen=True, slots=True)
class PowerWeights:
    consistency: float
    efficiency: float
    interaction: float
    win: float


@dataclass(frozen=True, slots=True)
class PowerSeverity:
    major: float
    notable: float


@dataclass(frozen=True, slots=True)
class Power:
    min: float
    max: float
    decimals: int
    weights: PowerWeights
    severity: PowerSeverity


@dataclass(frozen=True, slots=True)
class Bracket:
    mld_min: int
    gc_high: int
    gc_mid: int
    two_card_mid: int
    extra_turn_mid: int
    high: int
    mid: int
    low: int


@dataclass(frozen=True, slots=True)
class ReportThresholds:
    pillar: float
    power: float
    avg_mv: float
    castability_mean: float
    price_cents: int
    other: float


@dataclass(frozen=True, slots=True)
class Report:
    suggest_top: int
    sim_turns: tuple[int, ...]
    marginal_top: int
    near_combos_top: int
    list_len: int
    thresholds: ReportThresholds


@dataclass(frozen=True, slots=True)
class Sim:
    n_games: int
    max_turn: int
    seed: int
    draw_on_turn_one: int
    free_mulligan: int
    max_mulligans: int
    commander_min_turn: int
    use_numba: bool
    hand_size: int
    keep_min_lands: int
    keep_max_lands: int
    keep_ramp_cmc: int
    keep_lands_ok: int
    commander_tax: int
    engine_draws: int
    land_drop_turns: int
    mana_spent_turns: int
    screw_turn: int
    screw_max_lands: int
    flood_turn: int
    flood_min_lands: int
    flood_max_hand: int
    cast_count_turn: int
    key_finisher_min: float
    key_max_combo_pieces: int
    priority_finisher: int
    priority_combo: int


@dataclass(frozen=True, slots=True)
class Opt:
    min_inclusion: float
    per_role_extra: int
    cheap_cents: int
    max_pool: int
    w_incl: float
    w_syn: float
    w_theme: float
    w_internal: float
    w_gc: float
    theme_keep: float
    change_penalty: int
    time_limit_s: float
    solver: str
    num_workers: int
    ls_max_iter: int
    ls_w_pillars: float
    ls_w_changes: float
    ls_epsilon: float
    ls_time_limit_s: float
    ls_first_improvement_mult: float
    w_combo_kept: int
    ls_out_candidates: int
    ls_in_candidates: int
    ls_max_pairs: int
    max_changes_default: int
    theme_min_inclusion: float
    role_weight: dict[str, float]
    quota: dict[str, tuple[float, float]]


@dataclass(frozen=True, slots=True)
class Config:
    paths: Paths
    sync: Sync
    scryfall: Scryfall
    tags: Tags
    edhrec: Edhrec
    prices: Prices
    classify: Classify
    theme: Theme
    metrics: Metrics
    drain: Drain
    pillars: Pillars
    power: Power
    bracket: Bracket
    report: Report
    sim: Sim
    opt: Opt


def _coerce(tp: Any, value: Any, path: str) -> Any:
    """Convert a TOML value to the annotated type, raising on mismatch."""
    origin = get_origin(tp)
    if dataclasses.is_dataclass(tp):
        if not isinstance(value, dict):
            raise ConfigError(f"{path}: expected a table")
        return _build(tp, value, path)
    if origin is dict:
        key_tp, val_tp = get_args(tp)
        if not isinstance(value, dict):
            raise ConfigError(f"{path}: expected a table")
        return {
            _coerce(key_tp, k, f"{path}.{k}"): _coerce(val_tp, v, f"{path}.{k}")
            for k, v in value.items()
        }
    if origin is tuple:
        args = get_args(tp)
        if not isinstance(value, list):
            raise ConfigError(f"{path}: expected an array")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_coerce(args[0], v, f"{path}[{i}]") for i, v in enumerate(value))
        if len(args) != len(value):
            raise ConfigError(f"{path}: expected {len(args)} items, got {len(value)}")
        return tuple(
            _coerce(a, v, f"{path}[{i}]") for i, (a, v) in enumerate(zip(args, value, strict=True))
        )
    if origin in (Union, types.UnionType):
        raise ConfigError(f"{path}: union types are not supported in config")
    if tp is float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ConfigError(f"{path}: expected a number, got {value!r}")
        return float(value)
    if tp is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{path}: expected an integer, got {value!r}")
        return value
    if tp is bool:
        if not isinstance(value, bool):
            raise ConfigError(f"{path}: expected a boolean, got {value!r}")
        return value
    if tp is str:
        if not isinstance(value, str):
            raise ConfigError(f"{path}: expected a string, got {value!r}")
        return value
    raise ConfigError(f"{path}: unsupported annotation {tp!r}")


def _build(cls: type[Any], data: dict[str, Any], path: str) -> Any:
    hints = get_type_hints(cls)
    names = {f.name for f in dataclasses.fields(cls)}
    missing = sorted(names - data.keys())
    if missing:
        raise ConfigError(f"missing config key(s) in [{path}]: {', '.join(missing)}")
    extra = sorted(data.keys() - names)
    if extra:
        raise ConfigError(f"unknown config key(s) in [{path}]: {', '.join(extra)}")
    kwargs = {name: _coerce(hints[name], data[name], f"{path}.{name}") for name in names}
    return cls(**kwargs)


def find_config_file(explicit: str | Path | None = None) -> Path:
    """Locate ``config/default.toml``: explicit path, env var, cwd upwards, repo root."""
    if explicit is not None:
        return Path(explicit)
    env = os.environ.get(CONFIG_ENV_VAR)
    if env:
        return Path(env)
    here = Path.cwd().resolve()
    for folder in (here, *here.parents):
        candidate = folder / "config" / "default.toml"
        if candidate.is_file():
            return candidate
    return _REPO_ROOT / "config" / "default.toml"


def load_config(path: str | Path | None = None) -> Config:
    """Load and validate the configuration."""
    file = find_config_file(path)
    try:
        with file.open("rb") as fh:
            raw = tomllib.load(fh)
    except FileNotFoundError as exc:
        raise ConfigError(f"config file not found: {file}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {file}: {exc}") from exc
    cfg: Config = _build(Config, raw, "root")
    return cfg


def project_root(config_file: Path) -> Path:
    """Folder that relative paths in ``[paths]`` are resolved against."""
    return config_file.resolve().parent.parent


def resolve_path(cfg_path: str, config_file: Path | None = None) -> Path:
    """Resolve a ``[paths]`` entry relative to the project root."""
    p = Path(cfg_path)
    if p.is_absolute():
        return p
    return project_root(find_config_file(config_file)) / p


def data_dir(cfg: Config, config_file: Path | None = None) -> Path:
    """Where the database and cache live (docs/10 §4).

    ``MTGTOOL_DATA_DIR`` > ``[paths] data_dir`` > ``$XDG_DATA_HOME/mtgtool`` or
    ``~/.local/share/mtgtool`` on Linux > ``<project>/data`` (development).
    """
    env = os.environ.get(DATA_DIR_ENV_VAR)
    if env:
        return Path(env).expanduser()
    if cfg.paths.data_dir:
        return resolve_path(cfg.paths.data_dir, config_file)
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_DIR_NAME
    if sys.platform.startswith("linux"):
        return Path.home() / ".local" / "share" / APP_DIR_NAME
    return project_root(find_config_file(config_file)) / "data"


def db_path(cfg: Config, config_file: Path | None = None) -> Path:
    return data_dir(cfg, config_file) / cfg.paths.db


def cache_path(cfg: Config, config_file: Path | None = None) -> Path:
    return data_dir(cfg, config_file) / cfg.paths.cache_dir


def secrets_file() -> Path:
    """``~/.config/mtgtool/secrets.env`` (or under ``$XDG_CONFIG_HOME``)."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / APP_DIR_NAME / SECRETS_FILE_NAME


def read_secrets(path: Path | None = None) -> dict[str, str]:
    """Parse ``KEY=VALUE`` lines (``#`` comments and blank lines ignored)."""
    file = path or secrets_file()
    if not file.exists():
        return {}
    values: dict[str, str] = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text and not text.startswith("#") and "=" in text:
            key, _, value = text.partition("=")
            values[key.strip()] = value.strip()
    return values


def get_secret(name: str, path: Path | None = None) -> str | None:
    """Environment variable first, then the secrets file (docs/10 §4)."""
    return os.environ.get(name) or read_secrets(path).get(name)


def set_secret(name: str, value: str, path: Path | None = None) -> Path:
    """Write ``name=value`` into the secrets file (permissions 600 where supported)."""
    file = path or secrets_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    values = read_secrets(file)
    values[name] = value
    body = "".join(f"{k}={v}\n" for k, v in sorted(values.items()))
    file.write_text(body, encoding="utf-8")
    with contextlib.suppress(OSError):  # not supported on every filesystem
        file.chmod(SECRETS_FILE_MODE)
    return file
