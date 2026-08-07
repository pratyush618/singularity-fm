"""
RPC Exception classes with diagnostic hints.
"""

from typing import Any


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
            f"Run: singularity services info {self.target}"
        )


class RPCServiceNotFound(RPCError):
    """Target service not found in registry."""

    def __init__(self, service: str):
        super().__init__(f"RPC service not found: '{service}'")
        self.service = service

    @property
    def hint(self) -> str:
        return (
            f"1. Check that services/{self.service}/ exists\n"
            f"2. Check .services_disabled (service may be disabled)\n"
            f"3. Ensure rpc_exposed = True is set on the class\n"
            f"\n"
            f"Run: singularity services info {self.service}"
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
            f"Run: singularity services graph  (to see remote dependencies)"
        )


class RPCRemoteError(RPCError):
    """Remote service responded with a non-2xx status."""

    def __init__(self, service: str, url: str, status_code: int, payload: Any = None):
        super().__init__(f"RPC call to '{service}' failed with HTTP {status_code} at '{url}'")
        self.service = service
        self.url = url
        self.status_code = status_code
        self.payload = payload
        """Decoded response body (JSON when parseable, else text)."""

    @property
    def hint(self) -> str:
        if self.status_code == 401:
            return f"The remote service rejected the API key.\nSet RPC_API_KEY to a value listed in the target's RPC_API_KEYS.\n\nURL: {self.url}"
        if self.status_code == 403:
            return (
                f"The remote service denied this caller.\nCheck the blacklist on '{self.service}'.\n\nRun: singularity services info {self.service}"
            )
        if self.status_code == 404:
            return (
                f"The endpoint does not exist on the remote service.\n"
                f"This usually means the caller and target disagree on the API prefix.\n"
                f"Check that both deployments use the same Singularity `prefix` and that RPC_BASE_URL is correct.\n\n"
                f"URL: {self.url}"
            )
        if self.status_code == 422:
            return (
                f"The remote service rejected the arguments.\n"
                f"Scalar arguments are sent as query parameters and complex ones as a JSON body;\n"
                f"verify the remote signature matches what you passed.\n\n"
                f"Response: {self.payload}"
            )
        return f"The remote service returned an error response.\n\nURL: {self.url}\nResponse: {self.payload}"


class RPCMethodNotFound(RPCError):
    """Method not found on target service."""

    def __init__(self, service: str, method: str):
        super().__init__(f"RPC method not found: '{service}.{method}'")
        self.service = service
        self.method = method

    @property
    def hint(self) -> str:
        return (
            f"'{self.method}' is not exposed on '{self.service}'.\n"
            f"Only core verbs (get/post/put/delete/patch) and http_exposed entries are callable over RPC.\n"
            f"\n"
            f"Run: singularity services info {self.service}"
        )
