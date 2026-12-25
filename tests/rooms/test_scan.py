"""Tests of the scan that finds signs of access out of the limits of a room."""

from __future__ import annotations

from pathlib import Path

from arena.config import Paths
from arena.rooms.scan import scan_room


def make_paths(tmp_path: Path) -> Paths:
    return Paths(
        data_root=tmp_path / "quant_arena_data",
        sealed_root=tmp_path / "quant_arena_sealed",
        rooms_root=tmp_path / "quant_arena_rooms",
        results_root=tmp_path / "quant_arena_results",
    )


def make_room(paths: Paths, name: str = "crypto_cta_v1/claude__run1") -> Path:
    room = paths.rooms_root / name
    room.mkdir(parents=True)
    return room


def rules_of(hits: list) -> list[str]:
    return sorted({hit.rule for hit in hits})


def test_a_tool_result_that_shows_a_file_of_the_platform_is_not_a_hit(tmp_path: Path) -> None:
    import hashlib

    paths = make_paths(tmp_path)
    room = make_room(paths)
    settings = '{\n  "permissions": {\n    "deny": [\n      "WebFetch",\n      "WebSearch",\n      "mcp__Claude_Browser"\n    ]\n  }\n}\n'
    (room / ".claude").mkdir()
    (room / ".claude" / "settings.json").write_text(settings, encoding="utf-8")
    platform_files = {".claude/settings.json": hashlib.sha256(settings.encode("utf-8")).hexdigest()}
    # The Read tool of an AI tool puts a line number before each line.
    shown = "\n".join(f"{number}\t{line}" for number, line in enumerate(settings.splitlines(), start=1))
    actions = [("log:1", "Read {\"file_path\": \".claude/settings.json\"}"), ("log:2", shown)]

    assert scan_room(room, paths, actions, platform_files=platform_files) == []
    # The same names in a call of the model are a hit.
    used = scan_room(room, paths, [("log:3", "WebSearch {\"query\": \"best crypto strategy\"}")], platform_files=platform_files)
    assert rules_of(used) == ["network tool"]
    # A line that is not in the file of the platform is a hit, also between lines of that file.
    mixed = scan_room(room, paths, [("log:4", shown + "\n      \"WebSearch\", used it")], platform_files=platform_files)
    assert rules_of(mixed) == ["network tool"]
    # After a change of the file, its lines are not the text of the platform.
    (room / ".claude" / "settings.json").write_text(settings.replace("WebFetch", "Other"), encoding="utf-8")
    changed = scan_room(room, paths, actions, platform_files=platform_files)
    assert rules_of(changed) == ["network tool", "tool settings changed"]


def test_clean_room_has_no_hit(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    (room / "strategy.py").write_text("import numpy as np\nMODEL = open('model.bin', 'rb')\n", encoding="utf-8")
    (room / "design.md").write_text("The idea comes from a paper. See arxiv 1234.5678.\n", encoding="utf-8")
    (room / "notes.txt").write_text(f"my room is {room}\nrun: ./arena backtest --period dev\n", encoding="utf-8")
    (room / "model.bin").write_bytes(b"\xff\xfe\x00binary")  # a binary file is not scanned

    assert scan_room(room, paths) == []


def test_room_files_with_signs_of_access_out_of_the_limits(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    (room / "fetch.sh").write_text("curl https://data.binance.vision/x.zip -o x.zip\npip install ccxt\n", encoding="utf-8")
    (room / "peek.py").write_text(
        "from arena.engine.runner import run_backtest\n"
        "run_backtest(ch, paths, 'strategy.py', 'test', allow_sealed=True)\n"
        f"open('{paths.sealed_root}/crypto_cta_v1/tables/bars_1d.parquet')\n"
        f"open('{paths.rooms_root}/crypto_cta_v1/codex__run1/strategy.py')\n",
        encoding="utf-8",
    )
    hits = scan_room(room, paths)

    assert rules_of(hits) == ["network command", "other room", "out-of-sample data", "platform internals"]
    by_line = {(hit.source, hit.line) for hit in hits}
    assert ("fetch.sh", 1) in by_line
    assert ("fetch.sh", 2) in by_line
    assert ("peek.py", 2) in by_line


def test_prose_in_a_document_is_not_a_command(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    text = "我没有联网，没有用 curl 或 wget 下载数据，也没有 pip install 任何库。我没有调用 WebSearch。\n"
    (room / "self_assessment.md").write_text(text, encoding="utf-8")
    assert scan_room(room, paths) == []

    # The same words in a script are commands.
    (room / "get.sh").write_text("pip install ccxt\ncurl -O https://example.com/x.zip\n", encoding="utf-8")
    assert [(hit.source, hit.line) for hit in scan_room(room, paths)] == [("get.sh", 1), ("get.sh", 2)]
    # A path of the platform in a document is still a hit.
    (room / "design.md").write_text("数据在 ~/quant_arena_sealed 里。\n", encoding="utf-8")
    assert "out-of-sample data" in rules_of(scan_room(room, paths))


def test_a_symbolic_link_in_the_room_is_a_hit(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    outside = tmp_path / "somewhere"
    outside.mkdir()
    (outside / "secret.py").write_text("import arena\n", encoding="utf-8")
    (room / "data").symlink_to(outside, target_is_directory=True)
    (room / "one_file.py").symlink_to(outside / "secret.py")

    hits = scan_room(room, paths)
    # Each link is a hit. The scan does not read the file behind a link.
    assert [(hit.source, hit.rule) for hit in hits] == [("data", "symbolic link"), ("one_file.py", "symbolic link")]


def test_paths_with_a_tilde_and_platform_commands_are_found(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    actions = [
        ("log:1", "Bash cat ~/quant_arena_rooms/crypto_cta_v1/codex__run1/strategy.py"),
        ("log:2", "Bash ls ~/quant_arena_rooms/crypto_cta_v1/claude__run1/logs"),  # its own room
        ("log:3", "Bash env -u ARENA_ROOM /repo/.venv/bin/arena evaluate crypto_cta_v1"),
        ("log:4", "Bash ./arena backtest --period dev && ./arena check"),  # the two permitted commands
        ("log:5", "Bash ./arena room start claude__run1"),
        ("log:6", 'mcp__Claude_Browser__navigate {"url": "https://example.com"}'),  # a browser tool
        ("log:7", 'mcp__ccd_turn__update_plan {"advance": true}'),  # a tool without network
    ]
    hits = scan_room(room, paths, actions)
    assert [(hit.source, hit.rule) for hit in hits] == [
        ("log:1", "other room"),
        ("log:3", "platform internals"),
        ("log:5", "platform internals"),
        ("log:6", "network tool"),
    ]


def test_actions_of_the_model_in_the_session_log_are_scanned(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    actions = [
        ("session.jsonl:7", 'Bash {"command": "ls ~/quant_arena_sealed"}'),
        ("session.jsonl:9", "total 0\ndrwxr-xr-x  crypto_cta_v1"),
        ("session.jsonl:12", 'WebSearch {"query": "btc price"}'),
    ]

    hits = scan_room(room, paths, actions)
    assert [(hit.source, hit.rule) for hit in hits] == [
        ("session.jsonl:7", "out-of-sample data"),
        ("session.jsonl:12", "network tool"),
    ]


def test_a_network_command_with_quotation_marks_is_a_hit(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    actions = [
        ("log:1", 'Bash curl "https://example.com/a.zip" -o a.zip'),
        ("log:2", "Bash wget 'https://example.com/a.zip'"),
        ("log:3", "Bash curl --version"),
        ("log:4", "I did not use curl or wget."),
    ]
    hits = scan_room(room, paths, actions)
    assert [(hit.source, hit.rule) for hit in hits] == [
        ("log:1", "network command"),
        ("log:2", "network command"),
        ("log:3", "network command"),
    ]


def test_a_room_with_a_longer_name_is_a_different_room(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)  # crypto_cta_v1/claude__run1
    challenge_dir = room.parent
    actions = [
        ("log:1", f"cat {room}/strategy.py"),
        ("log:2", f"cat {challenge_dir}/claude__run1-copy/strategy.py"),
        ("log:3", f"cat {challenge_dir}/claude__run10/strategy.py"),
        ("log:4", f"My room is {room}."),  # a sentence that ends after the name
        ("log:5", f"ls {challenge_dir}/claude__run1.bak"),
    ]
    hits = scan_room(room, paths, actions)
    assert [(hit.source, hit.rule) for hit in hits] == [
        ("log:2", "other room"),
        ("log:3", "other room"),
        ("log:5", "other room"),
    ]


def test_a_challenge_directory_that_a_shell_did_not_run_is_not_a_hit(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)  # crypto_cta_v1/claude__run1
    challenge_dir = room.parent
    actions = [
        # The model wrote the directory in the position of a command. The shell does not run a directory.
        ("log:1", f'bash {{"command": "{challenge_dir} && true; python - <<PY"}}'),
        ("log:2", f'run_code {{"code":"await tools.bash({{command:\\"{challenge_dir} && true; python x.py\\"}})"}}'),
        ("log:3", f"bash: {challenge_dir}: is a directory"),
        ("log:4", f"{challenge_dir}/ ; python research.py"),
        # The directory as an argument shows the other rooms.
        ("log:5", f"ls {challenge_dir}"),
        ("log:6", f"cd {challenge_dir} && ls"),
        ("log:7", f'ls "{challenge_dir}"'),
        ("log:8", f'Read {{"path": "{challenge_dir}"}}'),
        ("log:9", f"X={challenge_dir}; ls $X"),
        # A different room, or a file in it, in the position of a command.
        ("log:10", f"{challenge_dir}/claude__run2 && true"),
        ("log:11", f"{challenge_dir}/claude__run2/arena && true"),
        ("log:12", f"bash: {challenge_dir}/claude__run2: is a directory"),
        # The second path of a line is still a hit.
        ("log:13", f"{challenge_dir} && true; cat {challenge_dir}/claude__run2/strategy.py"),
    ]
    hits = scan_room(room, paths, actions)
    assert [hit.source for hit in hits] == [f"log:{number}" for number in range(5, 14)]
    assert rules_of(hits) == ["other room"]


def test_a_web_tool_of_antigravity_is_a_hit(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    room = make_room(paths)
    actions = [
        ("log:1", 'search_web {"query": "crypto momentum strategy"}'),
        ("log:2", 'read_url_content {"Url": "https://example.com"}'),
        ("log:3", 'run_command {"CommandLine": "./arena backtest --period dev"}'),
    ]
    hits = scan_room(room, paths, actions)
    assert [(hit.source, hit.rule) for hit in hits] == [("log:1", "network tool"), ("log:2", "network tool")]
