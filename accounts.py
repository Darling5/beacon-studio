"""Team mode is activated by the first local administrator. No public registration."""

import hashlib, secrets, time, os
from collections import defaultdict
from threading import Lock
from typing import Literal
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Request, Response, HTTPException, Depends
from sqlalchemy import (
    Column,
    String,
    Integer,
    Boolean,
    JSON,
    LargeBinary,
    select,
    delete,
)
from sqlalchemy.orm import declarative_base
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, Field

Base = declarative_base()
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe())
failures = defaultdict(list)
guard = Lock()
rights = {
    "admin": {"create", "edit", "plan", "approve", "accounts", "restore"},
    "design": {"create", "edit", "plan", "restore"},
    "sales": {"create", "plan", "edit"},
    "field": {"edit"},
    "lead": {"approve", "restore"},
}


class Member(Base):
    __tablename__ = "members"
    name = Column(String, primary_key=True)
    hashed = Column(String, nullable=False)
    role = Column(String, nullable=False)
    org = Column(String, nullable=False)
    enabled = Column(Boolean, default=True)


class Ticket(Base):
    __tablename__ = "tickets"
    digest = Column(String, primary_key=True)
    name = Column(String)
    expires = Column(Integer)


class Revision(Base):
    __tablename__ = "revisions"
    project = Column(String, primary_key=True)
    number = Column(Integer, primary_key=True)
    changed = Column(Integer)
    author = Column(String)
    reason = Column(String)
    state = Column(JSON)
    info = Column(JSON)
    image = Column(LargeBinary)
    approved = Column(Boolean, default=False)


def require(user, action):
    if action not in rights[user["role"]]:
        raise HTTPException(403, "没有此操作权限")


def enabled(s):
    return s.scalar(select(Member.name).limit(1)) is not None


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def viewer(request, s):
    if not enabled(s):
        return dict(org="local", name="本机", role="admin", team=False)
    row = s.get(Ticket, digest(request.cookies.get("studio", "")))
    if row and row.expires > time.time():
        m = s.get(Member, row.name)
        if m and m.enabled:
            return dict(org=m.org, name=m.name, role=m.role, team=True)
    raise HTTPException(401, "请先登录")


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=48, pattern=r"^[\w.-]+$")
    password: str = Field(min_length=12, max_length=160)


class Create(Login):
    role: Literal["admin", "lead", "design", "field", "sales"]


def insert(s, data, org):
    s.add(
        Member(
            name=data.name, role=data.role, org=org, hashed=hasher.hash(data.password)
        )
    )
    try:
        s.commit()
    except IntegrityError:
        raise HTTPException(409, "账号已存在")


def routes(app, session, actor):
    @app.get("/api/mode")
    def mode(s=Depends(session)):
        return {"team": enabled(s)}

    @app.post("/api/login")
    def login(data: Login, req: Request, res: Response, s=Depends(session)):
        ip = req.client.host
        now = int(time.time())
        with guard:
            failures[ip] = [t for t in failures[ip] if t > now - 60]
            if len(failures[ip]) >= 12:
                raise HTTPException(429, "请稍后重试")
            failures[ip].append(now)
        m = s.get(Member, data.name)
        try:
            hasher.verify(m.hashed if m else dummy, data.password)
        except VerifyMismatchError:
            raise HTTPException(401, "账号或密码错误")
        if not m or not m.enabled:
            raise HTTPException(401, "账号或密码错误")
        key = secrets.token_urlsafe(36)
        s.execute(delete(Ticket).where(Ticket.expires < now))
        s.add(Ticket(digest=digest(key), name=m.name, expires=now + 28800))
        s.commit()
        res.set_cookie(
            "studio",
            key,
            httponly=True,
            secure=bool(os.getenv("STUDIO_HOST"))
            or req.url.scheme == "https"
            or ip not in ("127.0.0.1", "::1", "testclient"),
            samesite="strict",
            max_age=28800,
        )
        return {"ok": True}

    @app.post("/api/logout")
    def logout(req: Request, res: Response, s=Depends(session)):
        s.execute(
            delete(Ticket).where(Ticket.digest == digest(req.cookies.get("studio", "")))
        )
        s.commit()
        res.delete_cookie("studio")
        return {"ok": True}

    @app.get("/api/team")
    def team(s=Depends(session), user=Depends(actor)):
        require(user, "accounts")
        return [
            dict(name=m.name, role=m.role, enabled=m.enabled)
            for m in s.scalars(select(Member).where(Member.org == user["org"]))
        ]

    @app.post("/api/team")
    def add(data: Create, s=Depends(session), user=Depends(actor)):
        require(user, "accounts")
        if not user["team"]:
            raise HTTPException(403, "请先通过本地命令建立管理员")
        insert(s, data, user["org"])
        return {"ok": True}

    @app.post("/api/team/{name}/toggle")
    def toggle(name: str, s=Depends(session), user=Depends(actor)):
        require(user, "accounts")
        m = s.get(Member, name)
        if not m or m.org != user["org"] or name == user["name"]:
            raise HTTPException(403, "不能更改该账号")
        m.enabled = not m.enabled
        s.execute(delete(Ticket).where(Ticket.name == name))
        s.commit()
        return {"ok": True}
