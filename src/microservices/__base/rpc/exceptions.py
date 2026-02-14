"""
RPC Exception classes.
"""


class RPCError(Exception):
  """Base RPC error."""


class RPCAccessDenied(RPCError):
  """Caller is blacklisted from accessing the target service."""

  def __init__(self, caller: str, target: str):
    super().__init__(f"RPC access denied: '{caller}' is blacklisted from '{target}'")
    self.caller = caller
    self.target = target


class RPCServiceNotFound(RPCError):
  """Target service not found in registry."""

  def __init__(self, service: str):
    super().__init__(f"RPC service not found: '{service}'")
    self.service = service


class RPCServiceUnavailable(RPCError):
  """Target service is reachable but returned an error or connection failed."""

  def __init__(self, service: str, url: str, detail: str = ""):
    msg = f"RPC service '{service}' unavailable at '{url}'"
    if detail:
      msg += f": {detail}"
    super().__init__(msg)
    self.service = service


class RPCMethodNotFound(RPCError):
  """Method not found on target service."""

  def __init__(self, service: str, method: str):
    super().__init__(f"RPC method not found: '{service}.{method}'")
    self.service = service
    self.method = method
