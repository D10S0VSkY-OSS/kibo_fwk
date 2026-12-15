from __future__ import annotations

import pytest

from kibo_fwk.kibodev import cli, commands, ratchet


@pytest.mark.parametrize(
    ("argv", "target", "expected_call"),
    [
        (["test", "-k", "x"], (commands, "run_test"), (["-k", "x"],)),
        (["format"], (commands, "run_format"), ([],)),
        (["compile"], (commands, "run_compile"), ([],)),
        (["ratchet", "--base", "main"], (ratchet, "run_ratchet"), ("main",)),
        (["start", "app.py"], (commands, "run_start"), ("app.py", [])),
    ],
)
def test_each_subcommand_dispatches_to_its_handler(
    monkeypatch: pytest.MonkeyPatch, argv, target, expected_call
) -> None:
    seen: list[tuple] = []
    monkeypatch.setattr(target[0], target[1], lambda *a, **k: seen.append(a) or 0)
    parser = cli._build_parser()
    args, extra = parser.parse_known_args(argv)
    assert args.func(args, extra) == 0
    assert seen == [expected_call]


def test_verify_and_secrets_forward_their_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, dict] = {}
    monkeypatch.setattr(
        commands,
        "run_verify",
        lambda extra, *, unsafe: calls.setdefault("v", {"unsafe": unsafe}) and 0,
    )
    monkeypatch.setattr(
        commands,
        "run_secrets",
        lambda extra, *, audit: calls.setdefault("s", {"audit": audit}) and 0,
    )
    parser = cli._build_parser()
    for argv in (["verify", "--unsafe-fixes"], ["secrets", "--audit"]):
        args, extra = parser.parse_known_args(argv)
        args.func(args, extra)
    assert calls == {"v": {"unsafe": True}, "s": {"audit": True}}


def test_command_table_covers_every_documented_subcommand() -> None:
    documented = {
        line.split()[1] for line in cli.__doc__.splitlines() if line.strip().startswith("kibo ")
    }
    assert documented <= {command.name for command in cli.COMMANDS}


def test_limits_command_fails_on_a_file_over_the_limit(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("[tool.kibo.limits]\nmax_file_lines = 2\n")
    (tmp_path / "big.py").write_text("a = 1\nb = 2\nc = 3\n")
    monkeypatch.chdir(tmp_path)
    args = cli._build_parser().parse_args(["limits"])
    assert args.func(args, []) == 1
