import os
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")

EMAIL_USER = os.getenv("EMAIL_USER")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")
EMAIL_SMTP_HOST = os.getenv("EMAIL_SMTP_HOST", "smtp.gmail.com")
EMAIL_SMTP_PORT = int(os.getenv("EMAIL_SMTP_PORT", "587"))
EMAIL_INGESTION_INTERVAL_MINUTES = int(os.getenv("EMAIL_INGESTION_INTERVAL_MINUTES", "15"))
# Comma-separated senders or domains allowed to trigger ingestion, e.g.
# "csp1@example.com,*.sbi.co.in". Empty (default) means NOT enforced --
# confirm the real policy with your org before setting this, since an
# overly strict allowlist silently drops legitimate agreement emails.
EMAIL_SENDER_ALLOWLIST = [
    s.strip() for s in os.getenv("EMAIL_SENDER_ALLOWLIST", "").split(",") if s.strip()
]

AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")

# Free Open-Source / High-Speed LLM Fallback (Groq / NVIDIA)
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# OCR Engine configuration: 'tesseract' (default, eng+hin) or 'easyocr' (PyTorch)
OCR_ENGINE = os.getenv("OCR_ENGINE", "tesseract")

# Feature flags for the extraction pipeline. Both default to the cheap,
# already-working path; flip to the richer path only after comparing
# output quality on real (sanitized) sample documents -- see README.
#   DOCUMENT_AI_MODE=text        -> extract text with the parser below, send text to the LLM
#   DOCUMENT_AI_MODE=multimodal  -> send page images directly to a vision-capable model (not yet implemented)
#   DOCUMENT_PARSER=pymupdf      -> fast, works well on digital PDFs with selectable text
#   DOCUMENT_PARSER=docling      -> layout-aware, for tables/multi-column forms (not yet implemented)
DOCUMENT_AI_MODE = os.getenv("DOCUMENT_AI_MODE", "text")
DOCUMENT_PARSER = os.getenv("DOCUMENT_PARSER", "pymupdf")

# Default based on ONE real sample (digit + letter + 6 digits, e.g.
# "1A852474" -- no "CSP" prefix, contrary to the earlier unconfirmed
# guess). Still not verified as the universal format across all 500+
# CSPs -- override via env once the real specification is confirmed.
CSP_CODE_REGEX = os.getenv("CSP_CODE_REGEX", r"\b\d[A-Z]\d{6}\b")

# Confidence-based routing thresholds. Tune these after testing against
# real sample documents -- they are starting points, not guarantees.
AI_AUTO_REVIEW_THRESHOLD = float(os.getenv("AI_AUTO_REVIEW_THRESHOLD", "0.90"))
AI_HUMAN_REVIEW_THRESHOLD = float(os.getenv("AI_HUMAN_REVIEW_THRESHOLD", "0.70"))

MAX_UPLOAD_SIZE_BYTES = int(os.getenv("MAX_UPLOAD_SIZE_BYTES", str(10 * 1024 * 1024)))
# Per document on the upload pages (since 18-11-2026): a 13-page agreement
# scanned properly is 3-5 MB, a police certificate or IIBF under 1 MB. The
# phone makes a larger PDF smaller by itself (each page as a photo, 1600 px).
# Never above MAX_UPLOAD_SIZE_BYTES.
MAX_DOC_MB = {"AGREEMENT": float(os.getenv("MAX_AGREEMENT_MB", "8")),
              "POLICE_VERIFICATION": float(os.getenv("MAX_PVR_MB", "3")),
              "IIBF_CERTIFICATE": float(os.getenv("MAX_IIBF_MB", "2"))}


def max_doc_bytes(doc_type: str) -> int:
    return min(int(MAX_DOC_MB.get(doc_type, 8) * 1024 * 1024), MAX_UPLOAD_SIZE_BYTES)


# Files the upload page turned away (_portal_rejected/) are deleted after this
# many days; the record of the attempt stays (app/vault.py purge_rejected).
REJECTED_KEEP_DAYS = int(os.getenv("REJECTED_KEEP_DAYS", "90"))
# Smaller copies of large scans (app/shrink.py). Off until the dry-run report
# (scripts/shrink_documents.py) has been checked on real documents.
SHRINK_NIGHTLY = os.getenv("SHRINK_NIGHTLY", "off").strip().lower() in ("1", "on", "true", "yes")
SHRINK_PER_NIGHT = int(os.getenv("SHRINK_PER_NIGHT", "40"))
SHRINK_MIN_MB = float(os.getenv("SHRINK_MIN_MB", "2.5"))
SHRINK_TYPES = tuple(t.strip() for t in os.getenv("SHRINK_TYPES", "AGREEMENT").split(",") if t.strip())
SHRINK_LONG_SIDE = int(os.getenv("SHRINK_LONG_SIDE", "1800"))      # pixels; about 150 DPI on A4, colour kept
SHRINK_QUALITY = int(os.getenv("SHRINK_QUALITY", "72"))
ORIGINALS_KEEP_DAYS = int(os.getenv("ORIGINALS_KEEP_DAYS", "30"))  # originals of shrunk files (_originals/)
# The weekly full re-read (app/full_reread.py): a seventh of all documents
# each night, at low priority, for at most this many minutes.
FULL_REREAD = os.getenv("FULL_REREAD", "on").strip().lower() in ("1", "on", "true", "yes")
FULL_REREAD_MINUTES = int(os.getenv("FULL_REREAD_MINUTES", "60"))
ALLOWED_MIME_TYPES = {"application/pdf", "image/jpeg", "image/png"}
# Upload page: documents are read after the reply can go (app/upload_jobs.py).
# The request waits this long for the reading; a slower one answers "received,
# being checked" and the page asks again, so Nginx never times out on OCR.
UPLOAD_WAIT_SECONDS = float(os.getenv("UPLOAD_WAIT_SECONDS", "20"))
UPLOAD_READERS = int(os.getenv("UPLOAD_READERS", "2"))       # documents read at the same time

# STORAGE_BACKEND=local for dev (Render's free tier has EPHEMERAL disk --
# never use "local" there, files vanish on every restart/redeploy).
# STORAGE_BACKEND=supabase for anything deployed -- uses the free 1GB
# Storage bucket in the same Supabase project as the database.
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "csp-documents")

# ---------------------------------------------------------------------------
# Settings added for the autonomous renewal agent. Every one has a safe
# default so the app runs before .env is updated.
# ---------------------------------------------------------------------------
APP_TIMEZONE = os.getenv("APP_TIMEZONE", "Asia/Kolkata")

# Parked features (built, switched off until discussed; see PROJECT_DISCUSSION.md):
#   FEATURE_MESSAGING_ANALYTICS  the "Messaging analytics" page, link-open
#                                records and the WhatsApp delivery-status job
FEATURE_MESSAGING_ANALYTICS = os.getenv("FEATURE_MESSAGING_ANALYTICS", "off").strip().lower() in ("1", "on", "true", "yes")


def local_now():
    """Naive local time (APP_TIMEZONE). Columns filled by the database's own
    clock (default=func.now(): AgreementEvent.sent_at, CspQuestion.created_at,
    InboundMessage.received_at...) are in this time; columns the app fills
    with _now() (OutboundMessage times, tokens, sessions) are in UTC."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(APP_TIMEZONE)).replace(tzinfo=None)

# Calling sheet. "local_xlsx" reads ONLY the CALLING_SHEET_TAB tab of the
# local workbook, read-only. "google" reads the live sheet (deployment).
CALLING_SHEET_SOURCE = os.getenv("CALLING_SHEET_SOURCE", "local_xlsx")
CALLING_SHEET_LOCAL_PATH = os.getenv("CALLING_SHEET_LOCAL_PATH", "CSP Details.xlsx")
CALLING_SHEET_TAB = os.getenv("CALLING_SHEET_TAB", "Calling Sheet New")
CALLING_SHEET_SPREADSHEET_ID = os.getenv("CALLING_SHEET_SPREADSHEET_ID", "")
# The live sheet's link, opened on the "Calling Sheet New" tab (its #gid=...
# says which tab). When set, it is read first: directly if the link is
# shared for viewing, else through the service account; the saved copy is
# only the fallback. See app/comms/sheet_source.py.
CALLING_SHEET_LINK = os.getenv("CALLING_SHEET_LINK", "").strip()

# Outbound. "review": everything is a draft until approved on the dashboard.
# "auto": sent automatically (deployment). Anything else is treated as review.
OUTBOUND_COMMUNICATION_MODE = os.getenv("OUTBOUND_COMMUNICATION_MODE", "review").strip().lower()
if OUTBOUND_COMMUNICATION_MODE not in ("review", "auto"):
    OUTBOUND_COMMUNICATION_MODE = "review"

# WhatsApp agent: "stub" (log only), "push" (we POST to it), "pull" (it polls us).
WHATSAPP_MODE = os.getenv("WHATSAPP_MODE", "stub").strip().lower()
WHATSAPP_AGENT_URL = os.getenv("WHATSAPP_AGENT_URL", "")
WHATSAPP_AGENT_TOKEN = os.getenv("WHATSAPP_AGENT_TOKEN", "")
# WHATSAPP_MODE=wabs: at most this many WhatsApp messages approved per day
# (a careless "approve all" can never become a mass send).
WHATSAPP_DAILY_LIMIT = int(os.getenv("WHATSAPP_DAILY_LIMIT", "5") or 5)
# Auto mode only: channels the worker may approve by itself, and the hours
# (server time, start-end) it may do so, so CSPs aren't messaged at night.
AUTO_SEND_CHANNELS = [c.strip().upper() for c in os.getenv("AUTO_SEND_CHANNELS", "WHATSAPP").split(",") if c.strip()]
try:
    AUTO_SEND_HOURS = tuple(int(h) for h in os.getenv("AUTO_SEND_HOURS", "10-18").split("-", 1))
except ValueError:
    AUTO_SEND_HOURS = (10, 18)
# Send-time check (app/comms/send_gate.py): reminders and staff lists are not
# sent in the quiet hours (local time, start-end; replies to a CSP's own
# upload still go), and the same reminder is not sent to the same number
# twice within REPEAT_HOURS.
try:
    QUIET_HOURS = tuple(int(h) for h in os.getenv("QUIET_HOURS", "21-8").split("-", 1))
except ValueError:
    QUIET_HOURS = (21, 8)
REPEAT_HOURS = int(os.getenv("REPEAT_HOURS", "20") or 20)

# Harness (app/rule_health.py, app/safety_gate.py): RULE_BREAKER=on puts a
# rule that reads wrongly on probation (its readings wait for a person);
# "watch" only shows it. A reading's risk score at or over RISK_HOLD_AT waits
# for a person; at or over RISK_CHECK_AT it counts and a person checks it.
RULE_BREAKER = os.getenv("RULE_BREAKER", "on").strip().lower()
RISK_HOLD_AT = int(os.getenv("RISK_HOLD_AT", "60") or 60)
RISK_CHECK_AT = int(os.getenv("RISK_CHECK_AT", "30") or 30)
# Documents a person is asked to confirm each night (most useful first), so
# the reading check's answer set grows by itself (app/active_learning.py).
REFERENCE_DAILY = int(os.getenv("REFERENCE_DAILY", "8") or 0)

# Daily push: from DAILY_PUSH_FROM to DAILY_PUSH_UNTIL (YYYY-MM-DD, both
# days included) every CSP who still has documents to upload gets one
# message a day instead of the usual 4-day / weekly gaps. Empty = off.
def _env_date(name: str):
    from datetime import date
    try:
        return date.fromisoformat(os.getenv(name, "").strip())
    except ValueError:
        return None


DAILY_PUSH_FROM = _env_date("DAILY_PUSH_FROM")
DAILY_PUSH_UNTIL = _env_date("DAILY_PUSH_UNTIL")

# Upload portal and public links.
PORTAL_SECRET_KEY = os.getenv("PORTAL_SECRET_KEY", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
PORTAL_TOKEN_DAYS = int(os.getenv("PORTAL_TOKEN_DAYS", "7"))

# API keys. Empty ADMIN_API_KEY = dashboard/API open (local testing only;
# a warning is logged at startup). /api/agent/* needs AGENT_API_KEY.
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")
# The RM (login email or name) who also sees the CSPs whose RM is "TBA" or
# blank on the calling sheet. Empty = only admins see them.
TBA_CSPS_RM = os.getenv("TBA_CSPS_RM", "").strip().lower()
AGENT_API_KEY = os.getenv("AGENT_API_KEY", "")

# AI voice-calling partner (an OUTSIDE company). Its own key, separate from
# AGENT_API_KEY so it can be revoked on its own. /api/voice/* is OFF until
# VOICE_CALLS_ENABLED is turned on AND VOICE_API_KEY is set, so no CSP data
# leaves until the data-sharing agreement is in place. VOICE_IP_ALLOWLIST,
# when set, is the only client IPs allowed (comma-separated; matched against
# the forwarded client address). UPLOAD_DEADLINE_DAYS is the window the CSP is
# given to upload after a reminder (the AI call records a date inside it).
VOICE_API_KEY = os.getenv("VOICE_API_KEY", "")
VOICE_CALLS_ENABLED = os.getenv("VOICE_CALLS_ENABLED", "off").strip().lower() in ("1", "on", "true", "yes")
VOICE_IP_ALLOWLIST = tuple(s.strip() for s in os.getenv("VOICE_IP_ALLOWLIST", "").split(",") if s.strip())
# The key the partner uses to call POST /api/voice/call-result (the call-END
# callback). Separate from VOICE_API_KEY so each direction's key can be rotated
# on its own. The callback is off unless VOICE_CALLS_ENABLED is on AND this is set.
VOICE_DISPATCH_KEY = os.getenv("VOICE_DISPATCH_KEY", "")
UPLOAD_DEADLINE_DAYS = int(os.getenv("UPLOAD_DEADLINE_DAYS", "15"))

# "Terminal Status" values on the calling sheet that mean the CSP's terminal
# is not working: such CSPs get the "Inactive" label (not Labels 1-4) and are
# never sent a message.
INACTIVE_TERMINAL_STATUSES = tuple(s.strip().lower() for s in os.getenv(
    "INACTIVE_TERMINAL_STATUSES", "inactive,in active,closed,terminated,deactivated,suspended,blocked,dormant"
).split(",") if s.strip())
# Vision model (local Ollama, then Groq) when the rules can't read a
# document. "off" (default): never asked automatically; what the rules can't
# read goes to the Review queue and a person decides. "on": asked during
# Gmail scans and uploads (heavy on the server's memory).
MODEL_AUTO_FALLBACK = os.getenv("MODEL_AUTO_FALLBACK", "off").strip().lower() in ("1", "on", "true", "yes")
# Review helper (app/model_assist.py): the local Ollama model reads documents
# waiting in the Review queue and shows the reviewer what it read. It never
# decides and never messages a CSP. Ollama runs only while it works and is
# stopped right after, or at once when the server's memory is high.
MODEL_ASSIST = os.getenv("MODEL_ASSIST", "on").strip().lower() in ("1", "on", "true", "yes")
MODEL_ASSIST_DAILY_LIMIT = int(os.getenv("MODEL_ASSIST_DAILY_LIMIT", "10"))
# Hours (server's local time) when it may run, "20-8" = 8 pm to 8 am.
MODEL_ASSIST_HOURS = os.getenv("MODEL_ASSIST_HOURS", "20-8")
# Stop (kill) this project's Ollama when the whole server uses more RAM than
# this, or when Ollama itself uses more than MODEL_MAX_OLLAMA_GB.
MODEL_MAX_SERVER_RAM_PERCENT = float(os.getenv("MODEL_MAX_SERVER_RAM_PERCENT", "75"))
MODEL_MAX_OLLAMA_GB = float(os.getenv("MODEL_MAX_OLLAMA_GB", "8"))
MODEL_THREADS = int(os.getenv("MODEL_THREADS", "4"))
OLLAMA_BIN = os.getenv("OLLAMA_BIN", "/home/shiwangi/.ollama/app/bin/ollama")
OLLAMA_MODELS_DIR = os.getenv("OLLAMA_MODELS_DIR", "/home/shiwangi/.ollama/models")
OLLAMA_LOG = os.getenv("OLLAMA_LOG", "/home/shiwangi/.ollama/serve.log")
# Local vision model on the rack server (Ollama), free and on-premises.
LOCAL_VLM_URL = os.getenv("LOCAL_VLM_URL", "http://127.0.0.1:11434").rstrip("/")
LOCAL_VLM_MODEL = os.getenv("LOCAL_VLM_MODEL", "qwen2.5vl:7b")
LOCAL_VLM_TIMEOUT_SECONDS = int(os.getenv("LOCAL_VLM_TIMEOUT_SECONDS", "60"))
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")

# OCR
OCR_MAX_PAGES = int(os.getenv("OCR_MAX_PAGES", "12"))
OCR_DPI = int(os.getenv("OCR_DPI", "220"))
# Laplacian variance below this = blurry photo (tuned on phone photos).
BLUR_THRESHOLD = float(os.getenv("BLUR_THRESHOLD", "60"))
MIN_IMAGE_SIDE_PX = int(os.getenv("MIN_IMAGE_SIDE_PX", "900"))
# How many Tesseract runs may happen at once (pages and attachments share
# this). Default: one less than the CPU count, at most 3.
OCR_WORKERS = max(1, int(os.getenv("OCR_WORKERS", str(max(1, min(3, (os.cpu_count() or 2) - 1))))))
# Cache OCR text per file (by SHA-256) next to the vault, so re-reading a
# document with improved rules never repeats the OCR.
OCR_CACHE = os.getenv("OCR_CACHE", "on").strip().lower() not in ("0", "off", "false", "no")
# Second OCR engine (RapidOCR = PaddleOCR models on ONNX, CPU) for pages
# Tesseract reads with low confidence: phone photos, stamps, faint print.
# "off" disables it; it is skipped automatically when not installed.
OCR_SECOND_ENGINE = os.getenv("OCR_SECOND_ENGINE", "rapidocr").strip().lower()
# Share of automatically accepted documents sent to the Review queue as a
# spot check, to measure real accuracy (app/accuracy.py). 0 turns it off.
SPOT_CHECK_RATE = float(os.getenv("SPOT_CHECK_RATE", "0.05"))
OCR_SECOND_ENGINE_BELOW = float(os.getenv("OCR_SECOND_ENGINE_BELOW", "80"))
# When the issue date or the validity is still unknown after reading, cut
# out the lines around "valid / period / issue date ..." and read them again,
# enlarged, with stamp ink removed (app/ocr_service.py: focused_reread).
FOCUSED_REREAD = os.getenv("FOCUSED_REREAD", "on").strip().lower() not in ("0", "off", "false", "no")

# Gmail
GMAIL_BACKFILL_DAYS = int(os.getenv("GMAIL_BACKFILL_DAYS", "730"))
GMAIL_SCAN_INTERVAL_MINUTES = int(os.getenv("GMAIL_SCAN_INTERVAL_MINUTES", str(EMAIL_INGESTION_INTERVAL_MINUTES)))
# A second Gmail inbox, read the same way (read-only), while CSPs still send
# documents there. Its token file (scripts/authenticate_gmail.py --second);
# empty = switched off. First look-back in days.
GMAIL_SECOND_TOKEN = os.getenv("GMAIL_SECOND_TOKEN", "").strip()
GMAIL_SECOND_BACKFILL_DAYS = int(os.getenv("GMAIL_SECOND_BACKFILL_DAYS", "183"))
INTERNAL_EMAIL_DOMAIN = os.getenv("INTERNAL_EMAIL_DOMAIN", "eko.co.in").lower()

# The document vault (app/vault.py). A relative value is resolved against the
# project folder, never the folder the process was started from. On the rack
# server set an absolute path, e.g. /srv/sbi_kiosk/documents.
STORAGE_ROOT = os.getenv("STORAGE_ROOT", "storage/sbi_kiosk/documents")
# When the vault is a network mount (e.g. the rack server over SSHFS), set
# this to on: nothing is written unless STORAGE_ROOT holds the marker file
# .csp_vault, so a dropped mount can't silently fill an empty local folder.
STORAGE_REQUIRE_MARKER = os.getenv("STORAGE_REQUIRE_MARKER", "off").strip().lower() in ("1", "on", "true", "yes")
# Nightly vault job: refresh expiry, rename files, rebuild INDEX.xlsx.
VAULT_JOB_HOUR = int(os.getenv("VAULT_JOB_HOUR", "0"))
VAULT_JOB_MINUTE = int(os.getenv("VAULT_JOB_MINUTE", "10"))
