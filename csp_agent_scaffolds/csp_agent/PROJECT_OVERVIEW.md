# Eko Anupaalan — CSP Compliance Agent

> An AI-powered compliance automation platform for banking correspondents (Bank Mitra / CSPs).
> It reads their documents, verifies them, tracks every deadline, and automates follow-ups —
> so the last-mile banking network stays compliant and operational.

---

## 1. What this project is

In large parts of India, banking reaches people through **Customer Service Points (CSPs)** — local
agents, often called **Bank Mitra**, who deliver banking in areas without a branch. To keep
operating, each agent must stay compliant with strict KYC and documentation rules. Missing a single
document or deadline can freeze an agent's operations and cut a community off from banking.

**Eko Anupaalan** automates that compliance work end to end. It ingests the agents' documents,
uses AI to read and verify them, tracks submission deadlines, and automatically follows up across
WhatsApp, voice, and email — giving the bank a live view of who is compliant and who is at risk.

---

## 2. Key capabilities

- **Document ingestion** — pulls agreements and compliance documents from email (Gmail), uploads, and portals.
- **AI extraction & verification** — OCR plus LLM-based extraction reads each document and checks it against the required document types and rules.
- **Compliance evaluation** — a rules engine determines, per CSP, which documents are missing, expired, or in review, and what stage of the reminder cycle they are in.
- **Automated outreach** — sends reminders and secure upload links over WhatsApp, voice, and email, escalating from the CSP to their District Coordinator (DC) and Relationship Manager (RM).
- **Portal automation** — automates uploading approved documents into the bank's portal (browser automation).
- **Live dashboard** — a single view for the bank of compliance status, pending documents, and outreach progress.
- **Human-in-the-loop review** — a review queue for documents the AI flags as uncertain.

---

## 3. How it works (pipeline)

```
  Email / Upload / Portal
            │
            ▼
      Ingestion  ──►  AI Extraction (OCR + LLM)  ──►  Compliance Engine
                                                            │
                          ┌─────────────────────────────────┼───────────────────────┐
                          ▼                                  ▼                         ▼
                   Live Dashboard                    Automated Outreach        Portal Upload
                 (status per CSP)             (WhatsApp / Voice / Email,      (browser automation
                                               CSP → DC → RM escalation)       into the bank portal)
```

A background worker runs the ingestion, evaluation, and outreach loops on a schedule; the API and
dashboard serve the live state.

---

## 4. System architecture

The application is a **FastAPI** service backed by **PostgreSQL**, with a vanilla-JS dashboard and a
set of specialised "agents" for different parts of the workflow.

| Component | Path | Role |
|---|---|---|
| API & routers | `app/api/` | All HTTP endpoints (see API surface below) |
| AI extraction | `app/ai/` | OCR + LLM document reading and field extraction |
| Communications | `app/comms/` | WhatsApp (WABS), email, Gmail ingestion, sheet sync, outbound orchestration |
| Dashboard UI | `app/web/` | Single-page dashboard (vanilla JS) |
| Compliance rules | `app/compliance.py` | Per-CSP evaluation of document status and reminder cycle |
| Data models | `app/models.py` | SQLAlchemy ORM models |
| DB access | `app/db.py` | Engine / session management |
| Portal automation | `sbi_upload/` | Browser automation to upload documents into the bank portal |
| OTP relay | `sbi_otp_relay_app/` | Companion app for portal OTP handling |
| Migrations | `migrations/`, `scripts/migrate_schema.py` | Alembic migrations + an idempotent schema patcher |

### Specialised agents
- **Compliance agent** — the core document/compliance workflow.
- **Agent 2 (Terminals)** — terminal/device tracking.
- **Agent 3 (SBI portal upload)** — automated document upload into the bank portal.

---

## 5. API surface

| Prefix | Tag | Purpose | Access |
|---|---|---|---|
| `/` | `portal` | CSP self-service secure upload portal (token links) | Token |
| `/` | `sbi-otp` | Portal OTP relay integration | Service |
| `/api/agent` | `whatsapp-agent` | WhatsApp agent messaging integration | Service token |
| `/api/voice` | `ai-voice-calling` | **Read-only** pull API for the external AI voice-calling partner | Voice key |
| `/` | `login` | Session-based login (admin / RM) | Public → session |
| `/api/hub` | `dashboard` | Main dashboard data | Session |
| `/api/hub` | `agent2-terminals` | Terminals (Agent 2) | Session |
| `/api/hub` | `agent3-sbi-upload` | SBI portal upload (Agent 3) | Session |
| `/api/csp` | `csp` | CSP records | Admin |
| `/api/agreements` | `agreements` | Agreement documents | Admin |
| `/api/documents` | `documents` | Document management | Admin |
| `/api/ingest` | `ingest` | Ingestion control | Admin |
| `/api/review` | `review` | Human review queue | Admin |
| `/api/campaigns` | `campaigns` | Outreach campaigns | Admin |

> The **voice API** is a strict pull model: the calling partner pulls the list of who to call, with
> only on-record phone numbers (via a recipient guard). It never sends messages and never receives
> WhatsApp or admin credentials.

---

## 6. Tech stack

- **Backend:** Python, FastAPI, SQLAlchemy ORM
- **Database:** PostgreSQL (Alembic migrations + idempotent `migrate_schema.py`)
- **AI:** LLM providers (Gemini / Groq) for extraction; Tesseract for OCR
- **Email:** Gmail API (OAuth) for ingestion and sending
- **Messaging:** WhatsApp Business Service (WABS)
- **Automation:** headless browser automation for portal uploads
- **Frontend:** vanilla JavaScript single-page dashboard
- **Auth:** HttpOnly cookie sessions, scrypt password hashing, login lockout, CSRF protection; scoped API keys for service integrations

---

## 7. Security & compliance

- **Recipient guard** — outreach only ever goes to phone numbers already on record for a given CSP/DC/RM.
- **Scoped access** — service integrations (WhatsApp agent, voice partner) receive only narrow, purpose-specific keys; admin endpoints require an authenticated session.
- **Secrets out of the repo** — credentials and tokens live in the environment, not in source control.
- **Regulatory context** — designed with India's **DPDP Act**, **CERT-In** (incident reporting and log retention), and **RBI** business-correspondent / IT-outsourcing expectations in mind.

---

## 8. Productization direction (in progress)

The project is being evolved from a single-bank tool into a **multi-tenant platform** that can serve
many banks, with each bank's data fully isolated. The planned foundation:

- A **tenant (org) registry** and per-tenant database routing (silo / database-per-bank model under evaluation).
- **Google Sign-In (OIDC)** on top of the existing session system.
- A **control plane** for onboarding a new bank (provision database, run migrations, seed admin).
- Defence-in-depth hardening and per-tenant audit trails.

See the productization build plan for the full roadmap.

---

## 9. Project layout

```
csp_agent/
├── app/
│   ├── api/          # HTTP routers (see API surface)
│   ├── ai/           # OCR + LLM extraction
│   ├── comms/        # WhatsApp, email, Gmail, outbound orchestration
│   ├── web/          # dashboard UI
│   ├── compliance.py # per-CSP compliance evaluation
│   ├── models.py     # ORM models
│   ├── db.py         # engine / sessions
│   └── main.py       # app + router wiring
├── sbi_upload/       # portal upload automation
├── migrations/       # Alembic migrations
├── scripts/          # operational scripts (incl. migrate_schema.py)
├── tests/            # test suite
├── README.md         # detailed developer docs
└── RUNBOOK.md        # operations / deployment runbook
```

---

## 10. Getting started

> Full setup and deployment steps are in **`README.md`** and **`RUNBOOK.md`**. In brief:

```bash
# 1. install dependencies
pip install -r requirements.txt

# 2. configure environment (DATABASE_URL, API keys, etc.) — never commit secrets

# 3. apply the database schema
python scripts/migrate_schema.py

# 4. run the app
uvicorn app.main:app --host 127.0.0.1 --port 9440

# 5. run the tests
pytest -q
```

---

*This overview summarises the project at a high level. For implementation details see `README.md`;
for running and operating the live service see `RUNBOOK.md`.*
