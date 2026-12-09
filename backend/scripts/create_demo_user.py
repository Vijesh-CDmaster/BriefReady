"""Create the local demo account for reviewers and demos.

Run from ``backend/``::

    ./.venv/Scripts/python.exe -m scripts.create_demo_user

The script is safe to run more than once: when the account already exists it
reports that and changes nothing. Pass ``--reset-password`` to set the demo
password again (useful after a password change or a forgotten password).

The demo credentials are development-only. Never seed them into production.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select

from app.db.session import get_session_factory, reset_db_state
from app.models.user import User
from app.modules.auth.service import hash_password, register_user

DEMO_EMAIL = "demo@briefready.studio"
DEMO_PASSWORD = "DemoPass123!"
DEMO_DISPLAY_NAME = "Demo User"


def main() -> int:
    parser = argparse.ArgumentParser(description="Create the BriefReady demo user.")
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="Set the demo password again when the account already exists.",
    )
    args = parser.parse_args()

    session_factory = get_session_factory()
    if session_factory is None:
        print("DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    db = session_factory()
    try:
        existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if existing is not None:
            if args.reset_password:
                existing.password_hash = hash_password(DEMO_PASSWORD)
                existing.is_active = True
                db.commit()
                print("Demo password reset for an existing account.")
            else:
                print("Demo account already exists; nothing changed.")
        else:
            register_user(
                db,
                email=DEMO_EMAIL,
                password=DEMO_PASSWORD,
                display_name=DEMO_DISPLAY_NAME,
            )
            db.commit()
            print("Demo account created.")
        print(f"  Email:    {DEMO_EMAIL}")
        print(f"  Password: {DEMO_PASSWORD}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
        reset_db_state()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
