from __future__ import annotations

import argparse
import warnings
from getpass import GetPassWarning, getpass
from dotenv import load_dotenv
from sqlalchemy import select

from .auth import encode_password, issue_link, normalized_email, replace_password
from .config import Settings
from .store import Database, User, WorkspacePolicy


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Initialize a private TruthLens workspace.")
    parser.add_argument("email", nargs="?", help="Administrator email address")
    parser.add_argument("--name", default="Workspace admin")
    method = parser.add_mutually_exclusive_group()
    method.add_argument("--print-local-link", action="store_true", help="Return a one-time link for local setup")
    method.add_argument("--set-password", action="store_true", help="Prompt for a password without echoing it")
    method.add_argument("--status", action="store_true", help="Check whether an active administrator exists")
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.status:
        database = Database(settings.database_url)
        database.initialize()
        with database.session() as transaction:
            configured = transaction.scalar(select(User.id).where(User.active.is_(True), User.admin.is_(True)).limit(1))
        print("An administrator account is configured." if configured else "No administrator account is configured.")
        raise SystemExit(0 if configured else 3)
    if not args.email:
        parser.error("Provide an administrator email address.")
    if args.print_local_link and not settings.origin.startswith(("http://127.0.0.1:", "http://localhost:")):
        parser.error("Local setup links require a loopback workspace origin.")
    encoded = None
    if args.set_password:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", GetPassWarning)
                password = getpass("Administrator password: ")
                confirmation = getpass("Confirm password: ")
        except (GetPassWarning, EOFError):
            parser.error("Run this command from an interactive terminal that can hide the password.")
        if password != confirmation:
            parser.error("The passwords do not match.")
        try:
            encoded = encode_password(password)
        except ValueError as exc:
            parser.error(str(exc))
    database = Database(settings.database_url)
    database.initialize()
    email = normalized_email(args.email)
    with database.session() as transaction:
        user = transaction.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, name=args.name.strip()[:120], admin=True)
            transaction.add(user)
            transaction.flush()
        else:
            user.admin = True
            user.active = True
        if transaction.get(WorkspacePolicy, 1) is None:
            transaction.add(WorkspacePolicy(id=1, nvidia=False, cloud_media=False))
        if encoded:
            replace_password(transaction, user, encoded)
        token = issue_link(transaction, user) if args.print_local_link else None
    print(f"Administrator ready: {email}")
    if token:
        print(f"{settings.origin}/#sign-in={token}")
    elif encoded:
        print(f"Open {settings.origin} and sign in with your email and password.")
    else:
        print(f"Open {settings.origin} and request an email sign-in link.")


if __name__ == "__main__":
    main()
