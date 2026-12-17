import json
import os
from datetime import date

PROVIDER = os.getenv("LLM_PROVIDER", "ollama")  # ollama, openai or anthropic
MODEL = os.getenv("LLM_MODEL") or {"ollama": "qwen3:4b", "openai": "gpt-6.2-sol",
                                   "anthropic": "claude-sonnet-5-5"}[PROVIDER]


def make_client():
    if PROVIDER == "ollama":
        from ollama import Client
        return Client(timeout=600)
    if PROVIDER == "openai":
        from openai import OpenAI
        return OpenAI()
    from anthropic import Anthropic
    return Anthropic()


def ask(client, prompt):
    messages = [{"role": "user", "content": prompt}]
    if PROVIDER == "ollama":
        r = client.chat(model=MODEL, messages=messages, think=False,
                        options={"num_ctx": 8192, "temperature": 0.2})
        text, cut = r.message.content, r.done_reason == "length"
    elif PROVIDER == "openai":
        r = client.responses.create(model=MODEL, input=prompt, max_output_tokens=8000)
        text, cut = r.output_text, r.status == "incomplete"
    else:
        r = client.messages.create(model=MODEL, max_tokens=4000, messages=messages)
        text = "".join(x.text for x in r.content if x.type == "text")
        cut = r.stop_reason == "max_tokens"
    if cut:
        raise ValueError("Response was cut off")
    return text.strip()


def template(info, spec, data):
    lines = [info["document"].upper(),
             f"Location: {info['location']}",
             f"Department: {info['department']}",
             f"Date: {date.today():%d-%m-%Y}", ""]
    lines += [f"{k}: {v}" for k, v in data.items()]
    lines += [""] + [f"{r} signature: ____________" for r in spec["route"]]
    return "\n".join(lines)


def check(client, spec, data, draft):
    reply = ask(client, f"""Check the document against these rules: {spec['rules']}.
Source details: {json.dumps(data)}
Document: {draft}
Flag wrong totals, date errors and invented facts.
Reply with JSON only: {{"issues": ["..."]}} (empty list if none).""")
    start, end = reply.find("{"), reply.rfind("}") + 1
    return json.loads(reply[start:end])["issues"]


def create_document(info, spec, data):
    """Draft, check, revise once. Falls back to a plain template."""
    draft, issues = None, []
    try:
        client = make_client()
        for _ in range(2):
            draft = ask(client, f"""Write a formal {info['document']} for the {info['department']} department at {info['location']}.
Today: {date.today()}. Plain text only.
Rules: {spec['rules']}. Add signature lines for: {spec['route']}.
Use only these details, never invent facts: {json.dumps(data)}
Fix these problems from the last draft: {issues}""")
            issues = check(client, spec, data, draft)
            if not issues:
                return {"text": draft, "status": "passed", "issues": []}
        return {"text": draft, "status": "needs_review", "issues": issues}
    except Exception as e:
        print("Agent error:", e)
        if draft:
            return {"text": draft, "status": "unchecked", "issues": []}
        return {"text": template(info, spec, data), "status": "template", "issues": []}
