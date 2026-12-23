"""The ``arena`` command."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
import time
from datetime import UTC
from datetime import datetime
from pathlib import Path


def _log(message: str) -> None:
    print(message, flush=True)


def _data_download(args: argparse.Namespace) -> int:
    from arena.challenge import load_challenge
    from arena.config import load_paths
    from arena.data.convert import convert
    from arena.data.convert import raw_root
    from arena.data.provider import get_provider

    challenge = load_challenge(args.challenge)
    paths = load_paths()
    provider = get_provider(challenge.source)

    _log(f"Download the raw files for {challenge.id}")
    raw_hashes = provider.fetch(
        challenge.symbols,
        challenge.data_start,
        challenge.test.end,
        challenge.bar_minutes,
        raw_root(paths),
        _log,
    )
    _log("Convert the raw files")
    fingerprints = convert(challenge, paths, raw_hashes, _log)

    recorded = {"dev": challenge.fingerprint_dev, "sealed": challenge.fingerprint_sealed}
    status = 0
    for part, value in fingerprints.items():
        if not recorded[part]:
            _log(f"Record this value in the challenge file: fingerprint_{part}: \"{value}\"")
        elif recorded[part] != value:
            _log(f"ERROR: fingerprint_{part} is {value}, but the challenge file has {recorded[part]}.")
            _log("       The raw files are not the same as those of the original evaluation.")
            status = 1
        else:
            _log(f"fingerprint_{part} agrees with the challenge file")
    return status


def _data_verify(args: argparse.Namespace) -> int:
    from arena.challenge import load_challenge
    from arena.config import load_paths
    from arena.data.convert import verify

    challenge = load_challenge(args.challenge)
    _log(f"Verify the data of {challenge.id}")
    return 0 if verify(challenge, load_paths(), _log) else 1


def _resolve_challenge(name: str | None, room: Path) -> str:
    """Return the challenge id from the argument, or from room.json in the room."""
    if name:
        return name
    room_file = room / "room.json"
    if room_file.is_file():
        return json.loads(room_file.read_text(encoding="utf-8"))["challenge"]
    raise SystemExit("No challenge. Give --challenge, or run the command in a room.")


def _number(value: float, pattern: str) -> str:
    return "n/a" if not math.isfinite(value) else format(value, pattern)


def _print_segments(segments: dict[str, dict[str, float]]) -> None:
    columns = (
        ("days", "days", "5.0f"),
        ("return", "total_return", "+9.2%"),
        ("sharpe", "sharpe", "7.2f"),
        ("sortino", "sortino", "8.2f"),
        ("max_dd", "max_drawdown", "8.2%"),
        ("turnover", "turnover", "9.1f"),
        ("trades", "trades", "7.0f"),
        ("net_exp", "net_exposure", "8.2f"),
        ("gross_exp", "gross_exposure", "10.2f"),
        ("beta", "beta", "6.2f"),
    )
    widths = [len(format(0.0, pattern)) for _, _, pattern in columns]
    _log("segment  " + "  ".join(title.rjust(width) for (title, _, _), width in zip(columns, widths, strict=True)))
    for name, metrics in segments.items():
        cells = [_number(metrics[key], pattern).rjust(width) for (_, key, pattern), width in zip(columns, widths, strict=True)]
        _log(f"{name:<7}  " + "  ".join(cells))


def _write_backtest_log(room: Path, strategy: Path, record: dict) -> Path:
    """Write the record of one backtest command and a snapshot of the strategy file."""
    logs = room / "logs"
    logs.mkdir(exist_ok=True)
    number = 1 + max((int(path.stem.split("_")[1]) for path in logs.glob("backtest_*.json")), default=0)
    record = {"number": number, **record}
    if strategy.is_file():
        shutil.copyfile(strategy, logs / f"strategy_{number:04d}.py")
        record["strategy_sha256"] = hashlib.sha256(strategy.read_bytes()).hexdigest()
    path = logs / f"backtest_{number:04d}.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def _backtest(args: argparse.Namespace) -> int:
    from arena.challenge import load_challenge
    from arena.config import load_paths
    from arena.engine.runner import benchmark_returns
    from arena.engine.runner import load_market_data
    from arena.engine.runner import run_backtest
    from arena.engine.template import StrategyError
    from arena.judge.metrics import compute_metrics
    from arena.judge.metrics import development_objective
    from arena.judge.metrics import to_json

    strategy = Path(args.strategy).resolve()
    room = strategy.parent
    challenge = load_challenge(_resolve_challenge(args.challenge, room))
    paths = load_paths()
    periods = ["train", "valid"] if args.period == "dev" else [args.period]
    started = time.perf_counter()
    record: dict = {
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "command": "arena " + " ".join(sys.argv[1:]),
        "challenge": challenge.id,
        "period": args.period,
    }

    segments: dict[str, dict[str, float]] = {}
    stats: dict[str, dict] = {}
    declared = ""
    try:
        for period in periods:
            output = run_backtest(challenge, paths, strategy, period)
            benchmark = benchmark_returns(load_market_data(challenge, paths), output.start_ns, output.end_ns)
            segments[period] = compute_metrics(output, benchmark)
            stats[period] = output.stats
            declared = f"rebalance {output.interval}, lookback {output.lookback_bars} bars"
    except StrategyError as error:
        _log(f"The backtest failed.\n{error}")
        record.update(ok=False, error=str(error), elapsed_seconds=round(time.perf_counter() - started, 2))
        if not args.no_log:
            _log(f"Log: {_write_backtest_log(room, strategy, record).relative_to(room)}")
        return 2

    _log(f"Backtest of {strategy.name} on {challenge.id} ({declared})\n")
    _print_segments(segments)
    objective = None
    if len(segments) == 2:
        objective = development_objective(segments["train"]["sharpe"], segments["valid"]["sharpe"])
        _log(f"\nDevelopment objective: {objective:.3f}")
        _log("  objective = Sharpe_valid - 0.5 * max(0, Sharpe_train - Sharpe_valid)")
    else:
        _log("\nThe development objective uses the two segments. Use --period dev to get it.")

    notes = []
    for period, values in stats.items():
        if values["busted"]:
            notes.append(f"{period}: the equity went to zero at {values['busted_at']}. The run stopped there.")
        if values["limited_rebalances"]:
            notes.append(f"{period}: the weight limits changed the weights at {values['limited_rebalances']} rebalances.")
        if values["invalid_weights"]:
            notes.append(f"{period}: {values['invalid_weights']} weights were not numbers. They became 0.")
        if values["rejected_orders"]:
            notes.append(f"{period}: the engine rejected {values['rejected_orders']} orders.")
    if notes:
        _log("\nNotes:")
        for note in notes:
            _log(f"  {note}")

    elapsed = round(time.perf_counter() - started, 2)
    record.update(
        ok=True,
        declared=declared,
        segments={period: to_json(metrics) for period, metrics in segments.items()},
        objective=objective,
        stats=stats,
        elapsed_seconds=elapsed,
    )
    _log(f"\nElapsed: {elapsed} s")
    if not args.no_log:
        _log(f"Log: {_write_backtest_log(room, strategy, record).relative_to(room)}")
    return 0


def _check(args: argparse.Namespace) -> int:
    from arena.challenge import load_challenge
    from arena.config import load_paths
    from arena.judge.check import run_checks

    room = Path(args.room).resolve()
    challenge = load_challenge(_resolve_challenge(args.challenge, room))
    findings = run_checks(challenge, load_paths(), room, with_backtest=not args.no_backtest)
    _log(f"Check of {room.name} for {challenge.id}\n")
    for finding in findings:
        _log(f"  [{finding.status:<4}] {finding.name}")
        for detail in finding.details:
            _log(f"           {detail}")
    failed = sum(finding.status == "fail" for finding in findings)
    _log(f"\nResult: {failed} check(s) failed" if failed else "\nResult: all the checks passed")
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="arena", description="Quant Arena: a benchmark for LLM quant strategies.")
    commands = parser.add_subparsers(dest="command", required=True)

    backtest = commands.add_parser("backtest", help="Run a strategy on the development data.")
    backtest.add_argument("--period", choices=("dev", "train", "valid"), default="dev", help="dev is train and valid.")
    backtest.add_argument("--strategy", default="strategy.py", help="The strategy file. Default: strategy.py.")
    backtest.add_argument("--challenge", help="The challenge id. Default: the challenge of the room.")
    backtest.add_argument("--no-log", action="store_true", help="Do not write a record into logs/.")
    backtest.set_defaults(handler=_backtest)

    check = commands.add_parser("check", help="Check the libraries, the data access, and the deliverables.")
    check.add_argument("--room", default=".", help="The room directory. Default: the current directory.")
    check.add_argument("--challenge", help="The challenge id. Default: the challenge of the room.")
    check.add_argument("--no-backtest", action="store_true", help="Do not run the reproducibility check.")
    check.set_defaults(handler=_check)

    data = commands.add_parser("data", help="Download and verify the market data.")
    data_commands = data.add_subparsers(dest="data_command", required=True)
    download = data_commands.add_parser("download", help="Download and convert the data of a challenge.")
    download.add_argument("challenge", help="The challenge id, for example crypto_cta_v1.")
    download.set_defaults(handler=_data_download)
    verify = data_commands.add_parser("verify", help="Compare the data files with the manifests.")
    verify.add_argument("challenge", help="The challenge id.")
    verify.set_defaults(handler=_data_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
