"""Run from backend in a private terminal to create or rotate the administrator."""
from getpass import getpass
from contextlib import closing
from passlib.hash import pbkdf2_sha256
from app.core.db import get_connection, init_db


def configure(username, password):
    if len(username.strip()) < 4 or len(password) < 15 or username.strip() == password:
        raise ValueError("Use a username of 4+ characters and a distinct password of 15+ characters.")
    hasher = pbkdf2_sha256.using(rounds=600000)
    with closing(get_connection()) as db, db:
        db.execute("INSERT OR REPLACE INTO administrator(id,login_hash,password_hash) VALUES(1,?,?)",
                   (hasher.hash(username.strip()), hasher.hash(password)))


if __name__ == "__main__":
    init_db()
    print("Create or replace the administrator. This signs out any existing admin session.")
    name = getpass("Admin username (hidden): ")
    password = getpass("New password (15+ characters): ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords did not match. No changes made.")
    configure(name, password)
    print("Administrator saved. Open /admin to sign in.")