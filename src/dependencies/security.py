from typing import Optional

import jwt
from fastapi import HTTPException, Request, WebSocket
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config.settings import settings


class JWTBearer(HTTPBearer):
  def __init__(self, auto_error: bool = True):
    super().__init__(auto_error=auto_error)

  async def __call__(
    self,
    request: Request = None,  # type: ignore
    websocket: WebSocket = None,  # type: ignore
  ) -> Optional[HTTPAuthorizationCredentials]:
    if request:
      credentials = await super().__call__(request)
      if not credentials or credentials.scheme != "Bearer":
        raise HTTPException(status_code=403, detail="Invalid authorization")
      try:
        payload = jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=["HS256"])
        return payload
      except jwt.InvalidTokenError:
        raise HTTPException(status_code=403, detail="Invalid or expired token")
    elif websocket:
      token = websocket.query_params.get("token")
      if not token:
        raise HTTPException(status_code=403, detail="Invalid authorization")
      try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        return payload
      except jwt.InvalidTokenError:
        raise HTTPException(status_code=403, detail="Invalid or expired token")
    else:
      raise HTTPException(status_code=403, detail="Invalid authorization")
