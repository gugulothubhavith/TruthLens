from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import auth, policies
from .store import Database, User


class EmailInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)


def db(request: Request) -> Database:
    return request.app.state.workspace_db


DB = Annotated[Database, Depends(db)]


def verified_user(request: Request, database: DB) -> User:
    with database.session() as session:
        user = auth.user_for_session(session, request.cookies.get(auth.COOKIE))
    if not user:
        raise HTTPException(401, "Sign in to the workspace.")
    return user


Verified = Annotated[User, Depends(verified_user)]


def actor(user: Verified, database: DB) -> User:
    with database.session() as session:
        if not policies.acceptance(session, user.id):
            raise HTTPException(428, "Complete your terms and privacy acknowledgements to enter the workspace.")
    return user


Member = Annotated[User, Depends(actor)]


def admin(user: Member) -> User:
    if not user.admin:
        raise HTTPException(403, "Workspace administrator access is required.")
    return user


Admin = Annotated[User, Depends(admin)]


def who(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "admin": user.admin, "active": user.active,
            "created_at": user.created_at}


def email_address(value: str) -> str:
    try:
        return auth.normalized_email(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
