# 1. Why from __future__ import annotations is required
# This statement changes how Python evaluates type hints. Instead of evaluating them at runtime, it treats them as strings. It is required here for two main reasons:
# Forward References: The replaced_by relationship references RefreshToken. In standard Python, you cannot reference a class inside its own definition because the class is not fully built yet. This import prevents Python from crashing when it sees RefreshToken inside the type hint.
# Pipe Operator (|): It allows you to use the modern union syntax datetime | None for optional fields in older Python versions (like Python 3.7 to 3.9) without crashing.


from __future__ import annotations

import uuid
from datetime import datetime

from db.base import Base
from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship


class RefreshToken(Base):
    __tablename__ = "refresh_tokens" 

    __table_args__ = (  #This configuration defines database indexes on specific columns.
        Index(
            "ix_refresh_tokens_user_id",
            "user_id",
        ),
        Index(
            "ix_refresh_tokens_token_hash",
            "token_hash",
        ),
        Index(
            "ix_refresh_tokens_family_id",
            "family_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(   # The Python type hint indicating this attribute will be a Python uuid.UUID object.
        UUID(as_uuid=True),  # A PostgreSQL-specific data type. It tells SQLAlchemy to use PostgreSQL's native 128-bit UUID column type, and convert it automatically to a Python uuid.UUID object when queried.
        primary_key=True,
        default=uuid.uuid4,  #Generates a random UUID on the Python side if you create a new record without providing an ID.
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    token_hash: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        nullable=False,
    )

    family_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        default=uuid.uuid4,
    )

    # family_id is required to:

    # 1.) Group tokens by session/device.

    # 2.) Enable bulk revocation when replay is detected.

    # 3.) Support refresh‑token rotation securely.

    # 4.) Keep audit logs consistent.

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    replaced_by_token_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "refresh_tokens.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    user = relationship(
        "User",
        back_populates="refresh_tokens",
    )

    replaced_by = relationship(
        "RefreshToken",     # Points back to the same class (self-reference).
        remote_side=[id],   # Tells SQLAlchemy that the local foreign key (replaced_by_token_id) points to the id column of the remote side of the relationship (which is the same table). This clarifies which side is the parent and which is the child.
        uselist=False,      # Converts a default one-to-many relationship into a one-to-one relationship. An old token can only be replaced by exactly one new token.
    )