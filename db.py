import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

PATH = os.getenv("DB_PATH", str(Path(__file__).parent / "app.db"))
MANAGER = ["Reporting manager", "Manager", "Department head"]
# username: (roles this person can approve, location; "*" = all)
DEMO_USERS = {
    "employee": ([], "*"),
    "manager": (MANAGER, "*"),  # covers any location
    "manager_ho": (MANAGER, "Head Office"),
    "manager_plant": (MANAGER, "Manufacturing Plant"),
    "manager_sales": (MANAGER, "Regional Sales Office"),
    "hr": (["HR"], "*"),
    "accounts": (["Accounts", "Finance"], "*"),
    "procurement": (["Procurement"], "*"),
    "itsec": (["IT security"], "*"),
}


@contextmanager
def connect():
    con = sqlite3.connect(PATH)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()


def init():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            username TEXT PRIMARY KEY, salt TEXT, hash TEXT, roles TEXT, location TEXT)""")
        con.execute("""CREATE TABLE IF NOT EXISTS requests(
            id INTEGER PRIMARY KEY, owner TEXT, location TEXT, department TEXT,
            document TEXT, data TEXT, text TEXT, check_status TEXT, issues TEXT,
            route TEXT, step INTEGER DEFAULT 0, status TEXT DEFAULT 'draft',
            history TEXT DEFAULT '[]')""")
        password = os.getenv("DEMO_PASSWORD", "demo123")
        for name, (roles, location) in DEMO_USERS.items():
            salt = secrets.token_hex(16)
            con.execute("INSERT OR IGNORE INTO users VALUES(?,?,?,?,?)",
                        (name, salt, hash_password(password, salt), json.dumps(roles), location))
