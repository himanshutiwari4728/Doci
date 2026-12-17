import json
from datetime import date, timedelta

import agent


def understand(text, documents, current, known):
    """documents: {"Department|Document": [fields]}"""
    days = [date.today() + timedelta(n) for n in range(15)]
    calendar = ", ".join(f"{d:%A %d-%m-%Y}" for d in days)
    reply = agent.ask(agent.make_client(), f"""You fill in office document requests.
Calendar, starting today: {calendar}
Available documents and fields: {json.dumps(documents)}
Current document: {current or "none yet"}. Already known: {json.dumps(known)}
User message: {text}
Choose the document and extract only values the user actually stated.
Turn words like "next Monday" into a date from the calendar.
Reply with JSON only: {{"choice": "Department|Document" or null, "data": {{"field": "value"}}}}""")
    return json.loads(reply[reply.find("{"):reply.rfind("}") + 1])
