# Doci

An AI document assistant that turns plain-language requests into department documents and routes them for approval. **Prototype: not ready for real company data.**

## Features
- Chat requests such as "I need leave next Monday"
- Company sites or any country and city
- Draft, check and revise with Ollama (default), OpenAI or Claude
- Multi-step approval, send back and resubmit, email alerts
- Attachments and Word download

## How it works
```mermaid
flowchart TD
  A[User request] --> B[AI finds document and details]
  B --> C{Complete?}
  C -- No --> D[Ask user] --> B
  C -- Yes --> E[Draft using department rules] --> F[AI check, one revision]
  F --> G[User sends] --> H[Approvers in order]
  H --> I[Approved]
  H --> J[Rejected or sent back]
```

## Tech
FastAPI, Streamlit, SQLite

## Setup (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
ollama pull qwen3:4b
cd backend
..\.venv\Scripts\python -m uvicorn main:app --port 8000
```
Second terminal, from the project folder:
```powershell
.\.venv\Scripts\python -m streamlit run frontend/app.py
```
On Mac or Linux use `.venv/bin/python`.

Other AI providers: set `LLM_PROVIDER` to `openai` or `anthropic`, plus `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. `LLM_MODEL` overrides the model.

Email: add addresses to `backend/emails.json` and set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`.

## Demo accounts
`employee`, `manager`, `manager_ho`, `manager_plant`, `manager_sales`, `hr`, `accounts`, `procurement`, `itsec`. Password: `demo123` (or `DEMO_PASSWORD` set before first start).

## Tests
`python -m pip install pytest httpx`, then `python -m pytest`

## Limitations
Demo accounts and basic authentication, SQLite, no virus scanning, attachments are not read by the AI, and AI output needs human review.

## AI assistance
Parts of this code were written with help from Claude (Anthropic).
