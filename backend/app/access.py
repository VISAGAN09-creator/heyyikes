from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth import LocalSessions, Session, SessionVerifier
from .repository import LocalRepository, Repository

sessions: SessionVerifier = LocalSessions()
Credential = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def verify(credential: Credential) -> Session:
    session = sessions.resolve(credential.credentials) if credential else None
    if not session:
        raise HTTPException(401, "Session required", headers={"WWW-Authenticate": "Bearer"})
    return session


Verified = Annotated[Session, Depends(verify)]


def subject(session: Verified) -> str:
    return session.subject


Owner = Annotated[str, Depends(subject)]


def repository(owner: Owner) -> Repository:
    return LocalRepository(owner)


Repo = Annotated[Repository, Depends(repository)]
