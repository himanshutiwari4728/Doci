import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

import db

ROOT = Path(__file__).parent / "attachments"
SIGNATURES = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8"}


def make_router(current_user, can_approve):
    router = APIRouter(prefix="/attachments")

    def load(request_id: int, user=Depends(current_user)):
        with db.connect() as con:
            row = con.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Request not found")
        acted = any(h["by"] == user["username"] for h in json.loads(row["history"]))
        if not (row["owner"] == user["username"] or acted or can_approve(user, row)):
            raise HTTPException(403, "You cannot see this request's files")
        return row, user

    def editable(found=Depends(load)):
        row, user = found
        if row["owner"] != user["username"] or row["status"] not in ("draft", "returned"):
            raise HTTPException(403, "Files can only be changed before sending")
        return row

    def folder(row):
        return ROOT / str(row["id"])

    @router.get("/{request_id}")
    def list_files(found=Depends(load)):
        return sorted(p.name for p in folder(found[0]).glob("*"))

    @router.post("/{request_id}")
    def upload(file: UploadFile = File(...), row=Depends(editable)):
        name = Path((file.filename or "").replace("\\", "/")).name
        content = file.file.read(5_000_001)
        signature = SIGNATURES.get(Path(name).suffix.lower())
        if not signature or not content.startswith(signature):
            raise HTTPException(422, "Attach a real PDF, PNG or JPG file")
        if len(content) > 5_000_000:
            raise HTTPException(413, "File is larger than 5 MB")
        folder(row).mkdir(parents=True, exist_ok=True)
        if (folder(row) / name).exists() or len(list(folder(row).glob("*"))) >= 5:
            raise HTTPException(409, "Duplicate name, or the 5 file limit is reached")
        (folder(row) / name).write_bytes(content)
        return {"message": "Attached"}

    @router.get("/{request_id}/{name}")
    def download(name: str, found=Depends(load)):
        path = folder(found[0]) / Path(name).name
        if not path.is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(path, filename=path.name)

    @router.delete("/{request_id}/{name}")
    def remove(name: str, row=Depends(editable)):
        path = folder(row) / Path(name).name
        if not path.is_file():
            raise HTTPException(404, "File not found")
        path.unlink()
        return {"message": "Removed"}

    return router
