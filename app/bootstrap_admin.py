"""One-time interactive first-admin creation. Run inside API container."""
import argparse
import getpass
import sys
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from app.auth import password_hash
import app.audit  # register transactional audit hooks
from app.database import SessionLocal
from app.models import User


def main():
    parser = argparse.ArgumentParser(description="Create the first admin (interactive)")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    email = args.email.strip().lower()
    name = args.name.strip()
    if not name or "@" not in email or len(email) > 255:
        parser.error("Provide a valid email and nonempty name")
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.role == "admin").limit(1)) is not None:
            sys.exit("Admin already exists; refusing bootstrap")
        if db.scalar(select(User.id).where(func.lower(User.email) == email)) is not None:
            sys.exit("Email already exists; refusing to elevate an existing account")
        pwd = getpass.getpass("New admin password (12+ chars): ")
        confirm = getpass.getpass("Repeat password: ")
        if len(pwd) < 12 or len(pwd) > 128 or pwd != confirm:
            sys.exit("Passwords differ or length is not 12–128 characters")
        db.add(User(email=email, full_name=name, password_hash=password_hash.hash(pwd), role="admin"))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            sys.exit("Concurrent creation or duplicate email; no changes saved")
        print(f"Created first administrator: {email}")


if __name__ == "__main__":
    main()
