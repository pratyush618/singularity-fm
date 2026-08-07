from typing import Any, Optional

import jwt
from fastapi import HTTPException, Request, WebSocket
from fastapi.security import HTTPBearer

from singularity.config import get_settings


class JWTBearer(HTTPBearer):
    def __init__(self, auto_error: bool = True):
        super().__init__(auto_error=auto_error)

    async def __call__(  # type: ignore[override]
        self,
        request: Request = None,  # type: ignore[assignment]
        websocket: WebSocket = None,  # type: ignore[assignment]
    ) -> Optional[dict[str, Any]]:
        secret = get_settings().jwt_secret
        if request:
            credentials = await super().__call__(request)
            if not credentials or credentials.scheme != "Bearer":
                raise HTTPException(status_code=403, detail="Invalid authorization")
            try:
                return jwt.decode(credentials.credentials, secret, algorithms=["HS256"])
            except jwt.InvalidTokenError:
                raise HTTPException(status_code=403, detail="Invalid or expired token")
        elif websocket:
            token = websocket.query_params.get("token")
            if not token:
                raise HTTPException(status_code=403, detail="Invalid authorization")
            try:
                return jwt.decode(token, secret, algorithms=["HS256"])
            except jwt.InvalidTokenError:
                raise HTTPException(status_code=403, detail="Invalid or expired token")
        else:
            raise HTTPException(status_code=403, detail="Invalid authorization")
