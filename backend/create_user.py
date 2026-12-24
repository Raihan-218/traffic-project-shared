"""Create a user or change a password.

Module owner: Sheikh Raihan (API, Security, Backend)

    python -m backend.create_user raihan --role admin
"""

import argparse
import getpass

from sqlalchemy import select

from backend.database import Database
from backend.models import User
from backend.security import ROLES, hash_password
from backend.settings import get_settings
from decision.network import load_network


def save_user(database: Database, username: str, password: str, role: str) -> None:
    with database.sessions.begin() as session:
        user = session.scalar(select(User).where(User.username == username))
        if user is None:
            user = User(username=username)
            session.add(user)
        user.password_hash = hash_password(password)
        user.role = role


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    parser.add_argument("--role", choices=list(ROLES), default="viewer")
    args = parser.parse_args()
    password = getpass.getpass("Password (10 characters or more): ")
    if password != getpass.getpass("Repeat password: "):
        raise SystemExit("Passwords do not match.")
    database = Database(get_settings().database_url)
    database.create(load_network())
    try:
        save_user(database, args.username, password, args.role)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    print(f"Saved {args.username} ({args.role}).")


if __name__ == "__main__":
    main()
