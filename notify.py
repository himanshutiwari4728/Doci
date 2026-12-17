import json
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

import db

FILE = Path(__file__).parent / "emails.json"


def approvers(req):
    """Usernames who can act on the current step."""
    with db.connect() as con:
        users = con.execute("SELECT * FROM users WHERE username != ?", (req["owner"],)).fetchall()
    return [u["username"] for u in users
            if req["waiting_for"] in json.loads(u["roles"]) and u["location"] in ("*", req["location"])]


def send(username, subject, body):
    address = json.loads(FILE.read_text()).get(username)
    host = os.getenv("SMTP_HOST")
    if not host or not address:
        print(f"[email not sent] to {username}: {subject}")
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = os.environ["SMTP_USER"], address, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=20) as smtp:
            smtp.starttls()
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(msg)
    except Exception as e:  # an email problem must not undo an approval
        print("Email error:", e)


def notify(req):
    title = f"Request #{req['id']}: {req['document']}"
    if req["status"] == "pending":
        for name in approvers(req):
            send(name, f"{title} needs your approval", "Sign in and open your Approval inbox.")
    else:
        send(req["owner"], f"{title} is {req['status']}", "Sign in and open My requests for details.")
