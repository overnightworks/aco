import pytest

from aco import usage


def _parser_with_commands() -> usage.UsageErrorParser:
    root = usage.UsageErrorParser(prog="aco")
    root.subcommands = usage.Subcommands(root, "command")
    root.subcommands.add_parser("bootstrap", help="bootstrap")
    status = root.subcommands.add_parser("status", help="status")
    status.add_argument("--json", action="store_true")
    item = root.subcommands.add_parser("item", help="item")
    item.subcommands = usage.Subcommands(item, "item_command")
    item.subcommands.add_parser("show", help="show")
    return root


def test_a_reused_parser_reports_only_the_command_of_its_latest_parse() -> None:
    """Descendant state from an earlier refused parse must not leak into the
    next one, or its `--json` would be read off the wrong command."""
    root = _parser_with_commands()
    assert root.subcommands is not None
    with pytest.raises(usage.UsageError):
        root.parse_args(["bootstrap", "--json"])
    with pytest.raises(usage.UsageError):
        root.parse_args(["status", "--json", "--nope"])

    chosen = root.subcommands.chosen()

    assert chosen is not None
    assert chosen[1] == ("--json", "--nope")


def test_a_reused_parser_forgets_the_subcommand_of_an_earlier_parse() -> None:
    """A second parse that names no subcommand must not report the one an
    earlier refused parse chose."""
    root = _parser_with_commands()
    assert root.subcommands is not None
    with pytest.raises(usage.UsageError):
        root.parse_args(["item", "show", "--json"])
    with pytest.raises(usage.UsageError):
        root.parse_args(["item", "--json"])
    chosen = root.subcommands.chosen()
    assert chosen is not None
    nested = chosen[0].subcommands
    assert nested is not None

    assert nested.chosen() is None
