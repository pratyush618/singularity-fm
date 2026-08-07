"""
Tests for playground helper functions (_execute_method_call, _handle_mock_command).

Tests the parsing and execution logic without the interactive REPL loop.
"""

import json
from io import StringIO
from unittest.mock import AsyncMock, patch

from singularity.testing import MockRPCService, MockMicroservice

# Import the helper functions from the CLI module
from singularity.cli.services import _execute_method_call, _handle_mock_command


# ── Mock client for testing ──


class FakeClient:
    """Minimal client-like object for testing playground helpers."""

    def __init__(self):
        self.instance = self
        self.rpc_mocks = {}
        self.ms_mocks = {}

    async def get(self):
        return {"status": "ok"}

    async def post(self, data: dict):
        return {"created": True, "data": data}

    async def put(self, item_id: str, data: dict):
        return {"updated": item_id, "data": data}


# ── _execute_method_call tests ──


def test_execute_simple_get(capsys):
    """Parse and execute get()."""
    client = FakeClient()
    _execute_method_call("get()", client, ["get", "post", "put"])
    out = capsys.readouterr().out
    assert '"status": "ok"' in out


def test_execute_post_with_kwargs(capsys):
    """Parse and execute post(data={"name": "test"})."""
    client = FakeClient()
    _execute_method_call('post(data={"name": "test"})', client, ["get", "post", "put"])
    out = capsys.readouterr().out
    assert '"created": true' in out
    assert '"name": "test"' in out


def test_execute_unknown_method(capsys):
    """Unknown method shows error."""
    client = FakeClient()
    _execute_method_call("delete()", client, ["get", "post"])
    out = capsys.readouterr().out
    assert "Unknown method" in out


def test_execute_syntax_error(capsys):
    """Invalid syntax shows error."""
    client = FakeClient()
    _execute_method_call("not a call!!!", client, ["get"])
    out = capsys.readouterr().out
    assert "Syntax error" in out or "Expected a method call" in out


def test_execute_not_a_call(capsys):
    """Expression that isn't a call shows helpful message."""
    client = FakeClient()
    _execute_method_call('"just_a_string"', client, ["get"])
    out = capsys.readouterr().out
    assert "Expected a method call" in out


def test_execute_method_exception(capsys):
    """Method that raises shows the error."""

    class ErrorClient:
        instance = None

        async def get(self):
            raise ValueError("test error")

    client = ErrorClient()
    client.instance = client
    _execute_method_call("get()", client, ["get"])
    out = capsys.readouterr().out
    assert "ValueError" in out
    assert "test error" in out


# ── _handle_mock_command tests ──


def test_handle_rpc_mock_new(capsys):
    """Set a new RPC mock response."""
    mocks = {}
    _handle_mock_command('billing get_balance {"balance": 100}', mocks, "RPC", MockRPCService)
    assert "billing" in mocks
    assert mocks["billing"]._responses["get_balance"] == {"balance": 100}
    out = capsys.readouterr().out
    assert "OK" in out


def test_handle_rpc_mock_update(capsys):
    """Update an existing RPC mock response."""
    mocks = {"billing": MockRPCService({"get_balance": {"balance": 0}})}
    _handle_mock_command('billing get_balance {"balance": 200}', mocks, "RPC", MockRPCService)
    assert mocks["billing"]._responses["get_balance"] == {"balance": 200}


def test_handle_mock_invalid_json(capsys):
    """Invalid JSON shows error."""
    mocks = {}
    _handle_mock_command("billing get_balance not_json", mocks, "RPC", MockRPCService)
    out = capsys.readouterr().out
    assert "Invalid JSON" in out
    assert "billing" not in mocks


def test_handle_mock_missing_args(capsys):
    """Missing arguments shows usage."""
    mocks = {}
    _handle_mock_command("billing", mocks, "RPC", MockRPCService)
    out = capsys.readouterr().out
    assert "Usage" in out


def test_handle_ms_mock(capsys):
    """Set a Microservice mock."""
    mocks = {}
    _handle_mock_command('analytics track {"ok": true}', mocks, "MS", MockMicroservice)
    assert "analytics" in mocks
    assert mocks["analytics"]._responses["track"] == {"ok": True}
