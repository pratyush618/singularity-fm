"""Tests for CLI command registration."""

import sys

from click.testing import CliRunner

from singularity.cli import cli


def test_help_lists_all_command_groups():
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    for name in ("dev", "generate", "new", "services", "tasks", "scripts"):
        assert name in result.output


def test_help_does_not_import_lazy_groups():
    """--help must render from the static table.

    Importing the groups would drag in optional extras (celery), which breaks
    `singularity --help` on a base install.
    """
    for module in ("singularity.cli.tasks", "singularity.cli.scripts", "singularity.cli.services"):
        sys.modules.pop(module, None)

    result = CliRunner().invoke(cli, ["--help"])

    assert result.exit_code == 0
    assert "singularity.cli.tasks" not in sys.modules


def test_missing_extra_reports_actionable_error(monkeypatch):
    """A group whose optional dependency is absent should explain, not traceback."""
    import builtins

    real_import = builtins.__import__

    def fail_on_celery(name, *args, **kwargs):
        if name.startswith("celery"):
            raise ImportError("No module named 'celery'", name="celery")
        return real_import(name, *args, **kwargs)

    sys.modules.pop("singularity.cli.tasks", None)
    monkeypatch.setattr(builtins, "__import__", fail_on_celery)

    result = CliRunner().invoke(cli, ["tasks", "--help"])

    assert result.exit_code != 0
    assert "optional dependency" in result.output
    assert "singularity-fm[all]" in result.output
