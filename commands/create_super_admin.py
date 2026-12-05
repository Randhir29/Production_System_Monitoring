import asyncio
import getpass
import selectors

import models  # type: ignore
from core.security import hash_password
from db.session import AsyncSessionLocal
from models.user import User, UserRole
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

# ---------------------------------------------------------
# Import all SQLAlchemy models
# ---------------------------------------------------------




async def create_super_admin() -> None:
    """
    Create the initial Super Admin account.

    This command is intended for one-time administrative use
    and must not be exposed through an HTTP API.
    """

    # -------------------------------------------------
    # Get username
    # -------------------------------------------------

    username = input(
        "Super Admin username: "
    ).strip()

    if not username:
        print("Username cannot be empty.")
        return
    
    # -------------------------------------------------
    # Get email
    # -------------------------------------------------
    
    email = input(
            "Super Admin email: "
        ).strip()
    
    if not email:
        print("Email cannot be empty.")
        return

    # -------------------------------------------------
    # Get password
    # -------------------------------------------------

    password = getpass.getpass(
        "Super Admin password: "
    )

    confirm_password = getpass.getpass(
        "Confirm password: "
    )

    if password != confirm_password:
        print("Passwords do not match.")
        return

    if not password:
        print("Password cannot be empty.")
        return

    async with AsyncSessionLocal() as db:

        try:

            # -------------------------------------------------
            # Check whether a Super Admin already exists
            # -------------------------------------------------

            result = await db.execute(
                select(User).where(
                    User.role == UserRole.SUPER_ADMIN
                )
            )

            existing_super_admin = (
                result.scalars().first()
            )

            if existing_super_admin is not None:
                print(
                    "A Super Admin already exists. "
                    "Bootstrap creation is not allowed."
                )
                return

            # -------------------------------------------------
            # Check username
            # -------------------------------------------------

            result = await db.execute(
                select(User).where(
                    User.username == username
                )
            )

            existing_user = (
                result.scalars().first()
            )

            if existing_user is not None:
                print(
                    f"Username '{username}' already exists."
                )
                return
            
            # -------------------------------------------------
            # Check email
            # -------------------------------------------------
            
            result = await db.execute(
                select(User).where(
                    User.email == email
                )
            )

            existing_email = (
                result.scalars().first()
            )

            if existing_email is not None:
                print(
                    f"Email '{email}' already exists."
                )
                return

            # -------------------------------------------------
            # Create Super Admin
            # -------------------------------------------------

            super_admin = User(
                username=username,
                email=email,
                password_hash=hash_password(password),
                role=UserRole.SUPER_ADMIN,
                is_active=True,
                is_2fa_enabled=False,
            )

            db.add(super_admin)

            await db.commit()

            await db.refresh(
                super_admin
            )

            print()
            print(
                "Super Admin created successfully."
            )
            print(
                f"User ID: {super_admin.id}"
            )
            print(
                f"Username: {super_admin.username}"
            )
            print(
                f"Email: {super_admin.email}"
            )

        except IntegrityError:

            await db.rollback()

            print(
                "Unable to create Super Admin because "
                "of a database integrity conflict."
            )


def main() -> None:

    asyncio.run(
        create_super_admin(),

        loop_factory=lambda: (
            asyncio.SelectorEventLoop(
                selectors.SelectSelector()
            )
        ),
    )


if __name__ == "__main__":
    main()