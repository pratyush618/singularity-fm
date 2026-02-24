"""
RPC Exception classes with diagnostic hints.
"""


class RPCError(Exception):
  """Base RPC error."""

  @property
  def hint(self) -> str:
    return ""


class RPCAccessDenied(RPCError):
  """Caller is blacklisted from accessing the target service."""

  def __init__(self, caller: str, target: str):
    super().__init__(f"RPC access denied: '{caller}' is blacklisted from '{target}'")
    self.caller = caller
    self.target = target

  @property
  def hint(self) -> str:
    return (
      f"Service '{self.target}' has a blacklist that includes '{self.caller}'.\n"
      f"Remove '{self.caller}' from the blacklist to allow access.\n"
      f"\n"
      f"Run: services info {self.target}"
    )


class RPCServiceNotFound(RPCError):
  """Target service not found in registry."""

  def __init__(self, service: str):
    super().__init__(f"RPC service not found: '{service}'")
    self.service = service

  @property
  def hint(self) -> str:
    return (
      f"1. Check that src/services/{self.service}/ exists\n"
      f"2. Check .services_disabled (service may be disabled)\n"
      f"3. Ensure rpc_exposed = True is set on the class\n"
      f"\n"
      f"Run: services info {self.service}"
    )


class RPCServiceUnavailable(RPCError):
  """Target service is reachable but returned an error or connection failed."""

  def __init__(self, service: str, url: str, detail: str = ""):
    msg = f"RPC service '{service}' unavailable at '{url}'"
    if detail:
      msg += f": {detail}"
    super().__init__(msg)
    self.service = service
    self.url = url

  @property
  def hint(self) -> str:
    return (
      f"The remote service didn't respond.\n"
      f"1. Check that the service is running at {self.url}\n"
      f"2. Check network connectivity and firewall rules\n"
      f"3. Check Redis for stale RPC specs\n"
      f"\n"
      f"Run: services graph  (to see remote dependencies)"
    )


class RPCMethodNotFound(RPCError):
  """Method not found on target service."""

  def __init__(self, service: str, method: str):
    super().__init__(f"RPC method not found: '{service}.{method}'")
    self.service = service
    self.method = method

  @property
  def hint(self) -> str:
    return (
      f"Method '{self.method}' is not defined on the '{self.service}' service.\n"
      f"\n"
      f"Run: services info {self.service}  (to see available methods)"
    )
