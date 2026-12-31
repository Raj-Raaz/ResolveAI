import os
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash

from database.connection import get_connection

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
SECRET_KEY = os.environ["JWT_SECRET_KEY"]
ALGORITHM = "HS256"

password_hash = PasswordHash.recommended()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")


def authenticate_user(customer_id, password):
    with get_connection() as conn:
        user = conn.execute(
            """
            SELECT password_hash, role
            FROM resolveai.users
            WHERE customer_id = %s
        """,
            (customer_id,),
        ).fetchone()

    if not user or not password_hash.verify(password, user[0]):
        raise HTTPException(401, "Invalid credentials")

    return user[1]


def create_token(customer_id, role):
    payload = {"sub": customer_id, "role": role, "exp": datetime.now(UTC) + timedelta(minutes=60)}

    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme)):
    try:
        return jwt.decode(
            token, SECRET_KEY, algorithms=[ALGORITHM], options={"require": ["sub", "exp", "role"]}
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token") from None


# Each request and its LangGraph tools share the authenticated customer ID.
customer_id = ContextVar("customer_id")


async def customer_scope(user: dict = Depends(get_current_user)):
    token = customer_id.set(user["sub"])
    try:
        yield
    finally:
        customer_id.reset(token)


def require_reviewer(user: dict = Depends(get_current_user)):
    if user["role"] != "reviewer":
        raise HTTPException(403, "Reviewer access required")
    with get_connection() as conn:
        reviewer = conn.execute(
            """
            SELECT 1 FROM resolveai.users WHERE customer_id = %s AND role = 'reviewer'
        """,
            (user["sub"],),
        ).fetchone()
    if not reviewer:
        raise HTTPException(403, "Reviewer access required")
    return user
