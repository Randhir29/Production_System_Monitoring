import uuid
from datetime import datetime
from ipaddress import IPv4Address, IPv6Address

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import INET, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ads_id: Mapped[str] = mapped_column(String(100), unique=True)
    auth_source: Mapped[str] = mapped_column(String(10))
    password_hash: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(String(150))
    email: Mapped[str | None] = mapped_column(String(254))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    updated_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"))


class Role(Base):
    __tablename__ = "roles"

    role_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    role_name: Mapped[str] = mapped_column(String(80), unique=True)
    scope_level: Mapped[str] = mapped_column(String(10))
    is_system: Mapped[bool] = mapped_column(Boolean, default=True)


class Permission(Base):
    __tablename__ = "permissions"

    permission_code: Mapped[str] = mapped_column(String(60), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_code: Mapped[str] = mapped_column(String(40), ForeignKey("roles.role_code"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(
        String(60), ForeignKey("permissions.permission_code"), primary_key=True
    )


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), primary_key=True)
    role_code: Mapped[str] = mapped_column(String(40), ForeignKey("roles.role_code"), primary_key=True)
    assigned_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"))


class UserScope(Base):
    __tablename__ = "user_scopes"

    user_scope_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"))
    scope_type: Mapped[str] = mapped_column(String(10))
    sap_id: Mapped[str | None] = mapped_column(String(10))
    zone_code: Mapped[str | None] = mapped_column(String(10))
    assigned_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"))


class Menu(Base):
    __tablename__ = "menus"

    menu_code: Mapped[str] = mapped_column(String(60), primary_key=True)
    parent_code: Mapped[str | None] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(80))
    route: Mapped[str | None] = mapped_column(String(120))
    icon: Mapped[str | None] = mapped_column(String(60))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RoleMenu(Base):
    __tablename__ = "role_menus"

    role_code: Mapped[str] = mapped_column(String(40), ForeignKey("roles.role_code"), primary_key=True)
    menu_code: Mapped[str] = mapped_column(String(60), ForeignKey("menus.menu_code"), primary_key=True)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    token_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"))
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    session_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class LoginAttempt(Base):
    __tablename__ = "login_attempts"

    attempt_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ads_id: Mapped[str] = mapped_column(String(100))
    client_ip: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    auth_mode: Mapped[str] = mapped_column(String(10))
    is_success: Mapped[bool] = mapped_column(Boolean)
    failure_reason: Mapped[str | None] = mapped_column(String(200))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default="now()")
