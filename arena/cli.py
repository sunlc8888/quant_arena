"""The ``arena`` command."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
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


def _time_gate(room: Path) -> tuple[bool, float | None]:
    """Show the time that is left for a room. Return (the command can run, seconds left).

    A directory without room.json is not a room. Such a directory has no time limit.
    """
    if not (room / "room.json").is_file():
        return True, None
    from arena.config import load_paths
    from arena.rooms.rooms import RoomError
    from arena.rooms.rooms import seconds_left

    try:
        left = seconds_left(load_paths(), room)
    except RoomError as error:
        _log(f"ERROR: {error}")
        return False, None
    if left <= 0:
        _log("ERROR: the time budget of this room is used. The backtest does not run.")
        _log("       Make sure that strategy.py, design.md, and self_assessment.md are complete.")
        return False, left
    _log(f"Time left: {int(left // 60)} min {int(left % 60)} s\n")
    return True, left


def _room_create(args: argparse.Namespace) -> int:
    from arena.challenge import load_challenge
    from arena.config import load_paths
    from arena.rooms.rooms import START_PROMPT
    from arena.rooms.rooms import RoomError
    from arena.rooms.rooms import create_room

    challenge = load_challenge(args.challenge)
    try:
        room = create_room(
            challenge,
            load_paths(),
            tool=args.tool,
            model=args.model,
            effort=args.effort,
            run=args.run,
            offline=args.offline == "yes",
        )
    except RoomError as error:
        _log(f"ERROR: {error}")
        return 1
    _log(f"Room: {room}")
    _log("\nNext steps:")
    _log("  1. Open this directory in the AI tool. Set the tool to work without approvals and without network.")
    _log(f"  2. Run: arena room start {room.name}")
    _log("  3. Paste this start prompt into the AI tool:\n")
    _log(START_PROMPT.read_text(encoding="utf-8").strip())
    _log(f"\n  4. After the AI tool stops, run: arena room freeze {room.name}")
    return 0


def _room_start(args: argparse.Namespace) -> int:
    from arena.config import load_paths
    from arena.rooms.rooms import RoomError
    from arena.rooms.rooms import find_room
    from arena.rooms.rooms import start_room

    paths = load_paths()
    try:
        record = start_room(paths, find_room(paths, args.room))
    except RoomError as error:
        _log(f"ERROR: {error}")
        return 1
    _log(f"Started: {record['started_utc']}")
    _log(f"Deadline: {record['deadline_utc']} ({record['budget_minutes']} minutes)")
    return 0


def _room_status(args: argparse.Namespace) -> int:
    from arena.config import load_paths
    from arena.rooms.rooms import RoomError
    from arena.rooms.rooms import find_room
    from arena.rooms.rooms import load_record

    paths = load_paths()
    try:
        room = find_room(paths, args.room)
        record = load_record(paths, room)
    except RoomError as error:
        _log(f"ERROR: {error}")
        return 1
    for key in ("challenge", "name", "tool", "model", "effort", "run", "offline_declared", "started_utc", "deadline_utc"):
        _log(f"{key}: {record[key]}")
    _log(f"backtests: {len(list((room / 'logs').glob('backtest_*.json')))}")
    if record["started_utc"]:
        _time_gate(room)
    return 0


def _room_freeze(args: argparse.Namespace) -> int:
    from arena.config import load_paths
    from arena.rooms.rooms import RoomError
    from arena.rooms.rooms import find_room
    from arena.rooms.rooms import freeze_room

    paths = load_paths()
    try:
        result = freeze_room(
            paths,
            find_room(paths, args.room),
            interrupted=args.interrupted,
            session_logs=[Path(path).resolve() for path in args.session_log],
        )
    except RoomError as error:
        _log(f"ERROR: {error}")
        return 1
    run = json.loads((result / "run.json").read_text(encoding="utf-8"))
    _log(f"Frozen: {result}")
    _log(f"Duration: {run['duration_seconds'] // 60} min, backtests: {run['backtests']} ({run['backtests_passed']} passed)")
    _log(f"Final strategy: {run['final_strategy']}")
    _log(f"Labels: {', '.join(run['labels']) or 'none'}")
    for hit in run["scan_hits"][:20]:
        _log(f"  scan: {hit['source']} line {hit['line']}: {hit['rule']}: {hit['text'][:100]}")
    return 0


def _evaluate(args: argparse.Namespace) -> int:
    from arena.challenge import load_challenge
    from arena.config import load_paths
    from arena.judge.evaluate import evaluate_challenge

    challenge = load_challenge(args.challenge)
    _log(f"Final evaluation of {challenge.id}")
    try:
        records = evaluate_challenge(
            challenge,
            load_paths(),
            names=args.run or None,
            force=args.force,
            baselines=not args.no_baselines,
            log=_log,
        )
    except FileNotFoundError as error:
        _log(f"ERROR: {error}")
        return 1
    failed = [record for record in records if record.get("evaluation_error")]
    _log(f"\n{'run':<44} {'score':>7}  labels")
    for record in sorted(records, key=lambda item: -(item.get("total_score") or 0.0)):
        if record not in failed:
            _log(f"{record['name']:<44} {record.get('total_score') or 0.0:7.2f}  {', '.join(record['labels'])}")
    for record in failed:
        _log(f"ERROR: {record['name']} has no result: {record['evaluation_error']}")
    return 1 if failed else 0


def _board(args: argparse.Namespace) -> int:
    import subprocess

    page = Path(__file__).with_name("board.py")
    command = [sys.executable, "-m", "streamlit", "run", str(page), "--browser.gatherUsageStats", "false"]
    if args.port:
        command += ["--server.port", str(args.port)]
    if args.headless:
        command += ["--server.headless", "true"]
    return subprocess.call(command)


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


def _write_backtest_log(room: Path, source: bytes | None, record: dict) -> Path:
    """Write the record of one backtest command and a snapshot of the strategy text.

    ``source`` is the text that the command ran, not the file as it is at the end.
    """
    logs = room / "logs"
    logs.mkdir(exist_ok=True)
    number = 1 + max((int(path.stem.split("_")[1]) for path in logs.glob("backtest_*.json")), default=0)
    if source is not None:
        record = {**record, "strategy_sha256": hashlib.sha256(source).hexdigest()}
    while True:
        path = logs / f"backtest_{number:04d}.json"
        try:
            # Exclusive creation: two commands at the same time cannot get the same number.
            with path.open("x", encoding="utf-8") as handle:
                handle.write(json.dumps({"number": number, **record}, indent=2) + "\n")
            break
        except FileExistsError:
            number += 1
    if source is not None:
        (logs / f"strategy_{number:04d}.py").write_bytes(source)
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
    no_log = args.no_log
    if os.environ.get("ARENA_ROOM"):
        # In a room, the time limit and the records always belong to the room. A strategy
        # file in a different directory cannot get a backtest without them.
        room = Path(os.environ["ARENA_ROOM"]).resolve()
        no_log = False
        if not strategy.is_relative_to(room):
            _log("ERROR: the strategy file must be in the room.")
            return 2
    challenge = load_challenge(_resolve_challenge(args.challenge, room))
    paths = load_paths()
    periods = ["train", "valid"] if args.period == "dev" else [args.period]
    # Read the file one time. All the segments and the snapshot use this same text.
    source = strategy.read_bytes() if strategy.is_file() else None
    can_run, left = _time_gate(room)
    if not can_run:
        return 3
    started = time.perf_counter()
    record: dict = {
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "command": "arena " + " ".join(sys.argv[1:]),
        "challenge": challenge.id,
        "period": args.period,
        "seconds_left": None if left is None else int(left),
    }

    segments: dict[str, dict[str, float]] = {}
    stats: dict[str, dict] = {}
    declared = ""
    try:
        for period in periods:
            output = run_backtest(challenge, paths, strategy, period, strategy_source=source)
            benchmark = benchmark_returns(load_market_data(challenge, paths), output.start_ns, output.end_ns)
            segments[period] = compute_metrics(output, benchmark)
            stats[period] = output.stats
            declared = f"rebalance {output.interval}, lookback {output.lookback_bars} bars"
    except StrategyError as error:
        _log(f"The backtest failed.\n{error}")
        record.update(ok=False, error=str(error), elapsed_seconds=round(time.perf_counter() - started, 2))
        if not no_log:
            _log(f"Log: {_write_backtest_log(room, source, record).relative_to(room)}")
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
    if not no_log:
        _log(f"Log: {_write_backtest_log(room, source, record).relative_to(room)}")
    return 0


def _check(args: argparse.Namespace) -> int:
    from arena.challenge import load_challenge
    from arena.config import load_paths
    from arena.judge.check import run_checks

    room = Path(os.environ.get("ARENA_ROOM") or args.room).resolve()
    challenge = load_challenge(_resolve_challenge(args.challenge, room))
    can_run, _ = _time_gate(room)
    if not can_run:
        _log("The check continues without the backtest.\n")
    findings = run_checks(challenge, load_paths(), room, with_backtest=can_run and not args.no_backtest)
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

    room = commands.add_parser("room", help="Create, start, and freeze the room of a run.")
    room_commands = room.add_subparsers(dest="room_command", required=True)
    create = room_commands.add_parser("create", help="Create a room for one run of one contestant model.")
    create.add_argument("challenge", help="The challenge id.")
    create.add_argument("--tool", required=True, help="The AI tool, for example claude-code.")
    create.add_argument("--model", required=True, help="The model id that the tool uses.")
    create.add_argument("--effort", default="", help="The reasoning effort level, if the tool has one.")
    create.add_argument("--run", type=int, required=True, help="The run number: 1, 2, ...")
    create.add_argument("--offline", choices=("yes", "no"), default="yes", help="Your declaration: the tool has no network.")
    create.set_defaults(handler=_room_create)
    start = room_commands.add_parser("start", help="Record the start time. The time budget starts now.")
    start.add_argument("room", help="The room name or path.")
    start.set_defaults(handler=_room_start)
    status = room_commands.add_parser("status", help="Show the record and the time that is left.")
    status.add_argument("room", help="The room name or path.")
    status.set_defaults(handler=_room_status)
    freeze = room_commands.add_parser("freeze", help="Copy the room into the results directory and scan it.")
    freeze.add_argument("room", help="The room name or path.")
    freeze.add_argument("--interrupted", action="store_true", help="The subscription quota stopped the run.")
    freeze.add_argument("--session-log", action="append", default=[], help="A session log of the AI tool. Can repeat.")
    freeze.set_defaults(handler=_room_freeze)

    evaluate = commands.add_parser("evaluate", help="Run the final evaluation of the frozen runs of a challenge.")
    evaluate.add_argument("challenge", help="The challenge id.")
    evaluate.add_argument("--run", action="append", default=[], help="Evaluate only this frozen run. Can repeat.")
    evaluate.add_argument("--force", action="store_true", help="Evaluate again a run that has results.")
    evaluate.add_argument("--no-baselines", action="store_true", help="Do not evaluate the baseline strategies.")
    evaluate.set_defaults(handler=_evaluate)

    board = commands.add_parser("board", help="Start the read-only leaderboard page.")
    board.add_argument("--port", type=int, help="The port of the page. Default: 8501.")
    board.add_argument("--headless", action="store_true", help="Do not open a browser window.")
    board.set_defaults(handler=_board)

    data = commands.add_parser("data", help="Download and verify the market data.")
    data_commands = data.add_subparsers(dest="data_command", required=True)
    download = data_commands.add_parser("download", help="Download and convert the data of a challenge.")
    download.add_argument("challenge", help="The challenge id, for example crypto_cta_v1.")
    download.set_defaults(handler=_data_download)
    verify = data_commands.add_parser("verify", help="Compare the data files with the manifests.")
    verify.add_argument("challenge", help="The challenge id.")
    verify.set_defaults(handler=_data_verify)

    return parser


# The commands that the start script of a room can run.
ROOM_COMMANDS = ("backtest", "check")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    room = os.environ.get("ARENA_ROOM")
    if room:
        # The start script of a room sets this variable. A room has only two commands.
        if args.command not in ROOM_COMMANDS:
            _log(f"ERROR: this command is not available in a room. Use: {', '.join(ROOM_COMMANDS)}.")
            return 2
        os.chdir(room)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
