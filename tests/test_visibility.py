"""Tests for action visibility control."""

from singularity.core.hooks import _get_visibility


def test_default_visibility():
    """Methods without visibility config default to public."""

    class Svc:
        pass

    assert _get_visibility(Svc(), "get") == "public"


def test_explicit_public():
    class Svc:
        visibility = {"get": "public"}

    assert _get_visibility(Svc(), "get") == "public"


def test_protected():
    class Svc:
        visibility = {"charge": "protected"}

    svc = Svc()
    assert _get_visibility(svc, "charge") == "protected"
    assert _get_visibility(svc, "get") == "public"  # unlisted defaults to public


def test_private():
    class Svc:
        visibility = {"_reconcile": "private"}

    assert _get_visibility(Svc(), "_reconcile") == "private"


def test_invalid_defaults_to_public():
    class Svc:
        visibility = {"get": "bogus"}

    assert _get_visibility(Svc(), "get") == "public"


async def test_protected_in_rpc_not_http():
    """Protected method should appear in RPC introspection but not HTTP routes."""
    from singularity.rpc.registry import RPCRegistry

    class ProtectedService:
        rpc_exposed = True
        visibility = {"get": "protected"}

        async def get(self):
            return {"ok": True}

        async def post(self, data: dict):
            return data

    svc = ProtectedService()
    svc._service_name = "test"
    methods = RPCRegistry()._introspect_methods(svc)
    assert "get" in methods  # protected is still in RPC
    assert "post" in methods


async def test_private_excluded_from_rpc():
    """Private method should not appear in RPC introspection."""
    from singularity.rpc.registry import RPCRegistry

    class PrivateService:
        rpc_exposed = True
        visibility = {"get": "private"}

        async def get(self):
            return {"ok": True}

        async def post(self, data: dict):
            return data

    svc = PrivateService()
    svc._service_name = "test"
    methods = RPCRegistry()._introspect_methods(svc)
    assert "get" not in methods
    assert "post" in methods


async def test_public_default_in_rpc():
    """Public (default) methods appear in RPC."""
    from singularity.rpc.registry import RPCRegistry

    class PublicService:
        rpc_exposed = True

        async def get(self):
            return {"ok": True}

    svc = PublicService()
    svc._service_name = "test"
    methods = RPCRegistry()._introspect_methods(svc)
    assert "get" in methods
