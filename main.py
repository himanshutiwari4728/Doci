import json
import secrets
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

import db
from agent import create_document
from chat import understand
from notify import notify

CONFIG = json.loads((Path(__file__).parent / "config.json").read_text())
app = FastAPI(title="Document Agent API")
security = HTTPBasic()
db.init()


class DocumentRequest(BaseModel):
    location: str
    department: str
    document: str
    data: dict[str, str]


class Decision(BaseModel):
    action: Literal["approve", "reject", "return"]
    step: int
    comment: str = ""


def current_user(cred: HTTPBasicCredentials = Depends(security)):
    with db.connect() as con:
        u = con.execute("SELECT * FROM users WHERE username=?", (cred.username,)).fetchone()
    if not u or not secrets.compare_digest(db.hash_password(cred.password, u["salt"]), u["hash"]):
        raise HTTPException(401, "Wrong username or password")
    return {"username": u["username"], "location": u["location"], "roles": json.loads(u["roles"])}


def can_approve(user, row):
    route = json.loads(row["route"])
    return (row["status"] == "pending" and user["username"] != row["owner"]
            and route[row["step"]] in user["roles"]
            and user["location"] in ("*", row["location"]))


def view(row):
    r = dict(row)
    for k in ("data", "issues", "route", "history"):
        r[k] = json.loads(r[k])
    r["waiting_for"] = r["route"][r["step"]] if r["status"] == "pending" else None
    return r


def log(row, user, action, comment=""):
    entry = {"by": user["username"], "action": action, "comment": comment,
             "at": datetime.now().strftime("%d-%m-%Y %H:%M")}
    return json.dumps(json.loads(row["history"]) + [entry])


def fetch(con, request_id):
    row = con.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Request not found")
    return row


@app.get("/me")
def me(user=Depends(current_user)):
    return user


@app.get("/options")
def options(user=Depends(current_user)):
    return CONFIG


@app.post("/documents")
def documents(req: DocumentRequest, user=Depends(current_user)):
    allowed = CONFIG["locations"].get(req.location, list(CONFIG["departments"]))
    if not req.location.strip() or req.department not in allowed:
        raise HTTPException(404, "Department is not available at this location")
    spec = CONFIG["departments"][req.department].get(req.document)
    if not spec:
        raise HTTPException(404, "Document not found")
    data = {f: req.data.get(f, "").strip() for f in spec["fields"]}
    missing = [f for f, v in data.items() if not v]
    if missing:
        raise HTTPException(422, f"Please fill in: {', '.join(missing)}")
    result = create_document(req.model_dump(exclude={"data"}), spec, data)
    route = spec["route"][1:]  # first step is the person asking
    with db.connect() as con:
        cur = con.execute(
            """INSERT INTO requests(owner, location, department, document, data, text,
               check_status, issues, route) VALUES(?,?,?,?,?,?,?,?,?)""",
            (user["username"], req.location, req.department, req.document, json.dumps(data),
             result["text"], result["status"], json.dumps(result["issues"]), json.dumps(route)))
        return view(fetch(con, cur.lastrowid))


@app.post("/requests/{request_id}/submit")
def submit(request_id: int, tasks: BackgroundTasks, user=Depends(current_user)):
    with db.connect() as con:
        row = fetch(con, request_id)
        if row["owner"] != user["username"] or row["status"] != "draft":
            raise HTTPException(403, "Only your own draft can be submitted")
        people = con.execute("SELECT * FROM users WHERE username != ?", (row["owner"],)).fetchall()
        for role in json.loads(row["route"]):
            if not any(role in json.loads(p["roles"]) and p["location"] in ("*", row["location"])
                       for p in people):
                raise HTTPException(409, f"No approver set up for: {role}")
        con.execute("UPDATE requests SET status='pending', history=? WHERE id=?",
                    (log(row, user, "submitted"), request_id))
        result = view(fetch(con, request_id))
    tasks.add_task(notify, result)
    return result


@app.get("/requests/{box}")
def requests_list(box: Literal["mine", "inbox"], user=Depends(current_user)):
    with db.connect() as con:
        rows = con.execute("SELECT * FROM requests ORDER BY id DESC").fetchall()
    if box == "mine":
        return [view(r) for r in rows if r["owner"] == user["username"]]
    return [view(r) for r in rows if can_approve(user, r)]


@app.post("/requests/{request_id}/decision")
def decide(request_id: int, d: Decision, tasks: BackgroundTasks, user=Depends(current_user)):
    if d.action != "approve" and not d.comment.strip():
        raise HTTPException(422, "Add a comment to reject or send back")
    with db.connect() as con:
        row = fetch(con, request_id)
        if row["step"] != d.step or not can_approve(user, row):
            raise HTTPException(403, "This request is not waiting for your approval")
        step, status = row["step"], {"reject": "rejected", "return": "returned"}.get(d.action)
        if d.action == "approve":
            last = step == len(json.loads(row["route"])) - 1
            status = "approved" if last else "pending"
            step += 0 if last else 1
        done = con.execute(
            "UPDATE requests SET status=?, step=?, history=? WHERE id=? AND step=? AND status='pending'",
            (status, step, log(row, user, d.action, d.comment), request_id, d.step))
        if not done.rowcount:
            raise HTTPException(409, "Someone else already acted on this request")
        result = view(fetch(con, request_id))
    tasks.add_task(notify, result)
    return result


class Edit(BaseModel):
    data: dict[str, str]


@app.put("/requests/{request_id}")
def edit(request_id: int, e: Edit, user=Depends(current_user)):
    with db.connect() as con:
        row = fetch(con, request_id)
    if row["owner"] != user["username"] or row["status"] != "returned":
        raise HTTPException(403, "Only your own sent-back request can be edited")
    spec = CONFIG["departments"][row["department"]][row["document"]]
    data = {f: e.data.get(f, "").strip() for f in spec["fields"]}
    if not all(data.values()):
        raise HTTPException(422, "Please fill in every field")
    info = {k: row[k] for k in ("location", "department", "document")}
    result = create_document(info, spec, data)
    with db.connect() as con:
        done = con.execute(
            """UPDATE requests SET data=?, text=?, check_status=?, issues=?, route=?,
               step=0, status='draft', history=? WHERE id=? AND status='returned'""",
            (json.dumps(data), result["text"], result["status"], json.dumps(result["issues"]),
             json.dumps(spec["route"][1:]), log(row, user, "edited"), request_id))
        if not done.rowcount:
            raise HTTPException(409, "This request has already been updated")
        return view(fetch(con, request_id))


class ChatMessage(BaseModel):
    location: str
    text: str
    current: str | None = None
    data: dict[str, str] = {}


@app.post("/chat")
def chat(m: ChatMessage, user=Depends(current_user)):
    allowed = CONFIG["locations"].get(m.location, list(CONFIG["departments"]))
    docs = {f"{d}|{name}": spec["fields"] for d in allowed
            for name, spec in CONFIG["departments"][d].items()}
    try:
        found = understand(m.text, docs, m.current, m.data)
        choice = found.get("choice") or m.current
        new = found.get("data") or {}
    except Exception as e:
        print("Chat error:", e)
        raise HTTPException(502, "The AI could not read that. Please try again.")
    if choice not in docs:
        return {"reply": "Which document do you need? I can do: " +
                ", ".join(k.split("|")[1] for k in docs), "choice": None, "data": {}}
    data = m.data if choice == m.current else {}
    data |= {k: str(v).strip() for k, v in new.items() if k in docs[choice] and v}
    missing = [f for f in docs[choice] if not data.get(f)]
    name = choice.split("|")[1]
    reply = (f"For your **{name.lower()}**, please tell me: **{missing[0]}**"
             if missing else f"I have everything for your {name.lower()}. Check the details below.")
    return {"reply": reply, "choice": choice, "data": data}


from attachment_api import make_router as attachment_router  # noqa: E402

app.include_router(attachment_router(current_user, can_approve))


@app.get("/")
def home():
    return {"message": "Doci backend is running. Open /docs"}
