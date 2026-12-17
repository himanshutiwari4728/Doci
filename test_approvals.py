import os
import sys
import tempfile
from pathlib import Path

os.environ["DB_PATH"] = str(Path(tempfile.mkdtemp()) / "test.db")
os.environ["DEMO_PASSWORD"] = "test"
sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def test_approval_order():
    main.create_document = lambda *a: {"text": "x", "status": "passed", "issues": []}
    client = TestClient(main.app)
    fields = main.CONFIG["departments"]["Human Resources"]["Leave application"]["fields"]
    r = client.post("/documents", auth=("employee", "test"), json={
        "location": "Head Office", "department": "Human Resources",
        "document": "Leave application", "data": {f: "v" for f in fields}}).json()
    client.post(f"/requests/{r['id']}/submit", auth=("employee", "test"))

    def approve(user, step):
        return client.post(f"/requests/{r['id']}/decision", auth=(user, "test"),
                           json={"action": "approve", "step": step})

    assert approve("hr", 0).status_code == 403
    assert approve("manager_ho", 0).json()["status"] == "pending"
    assert approve("hr", 1).json()["status"] == "approved"
