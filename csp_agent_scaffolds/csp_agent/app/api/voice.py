"""
app/api/voice.py
API for the outside AI voice-calling partner (X-Voice-Key). Pull model: at
trigger time the partner pulls the list of people to call; our own agent still
owns the schedule (week 3-4 CSP+DC, week 5-6 +RM) and still sends every
WhatsApp/email link itself. The partner only makes the voice call and speaks
what we hand it.

GET /api/voice/calls?role=CSP|DC|RM|ALL&limit=500

Each CSP entry carries only the nine agreed fields - CSP number, CSP name,
document name(s), status (missing/expired), reminder week, DC name, DC number,
RM number - plus a scenario code so the partner picks the right script. No
document file is ever sent. Numbers come through the recipient guard, so only
a number the calling sheet lists for that CSP/DC/RM is ever returned.

Off until VOICE_CALLS_ENABLED is on and VOICE_API_KEY is set (see
app/auth.require_voice), so nothing leaves before the data-sharing agreement
is in place.
"""
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import require_voice, require_voice_dispatch
from ..comms import outbound
from ..compliance import DOC_LABELS, evaluate, working_clause
from ..config import UPLOAD_DEADLINE_DAYS
from ..db import get_db
from ..models import CSP, InternalUser, OutboundStatus, OutreachCycle

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(require_voice)])

SCENARIO_BY_COUNT = {1: "CSP_ONE_PENDING", 2: "CSP_TWO_PENDING"}


def _number(db: Session, csp: CSP, role: str) -> str | None:
    """The one guarded phone number for this CSP / DC / RM, or None. Reuses the
    recipient guard, so a number the calling sheet does not list is never
    returned."""
    nums = outbound.allowed_destinations(db, csp, role, "WHATSAPP")
    return f"+91{nums[0]}" if nums else None


@router.get("/calls")
def calls(role: str = Query("ALL"), limit: int = Query(500, ge=1, le=2000),
          db: Session = Depends(get_db)):
    role = (role or "ALL").upper()
    today = date.today()
    deadline = (today + timedelta(days=UPLOAD_DEADLINE_DAYS)).isoformat()

    csp_calls: list[dict] = []
    by_dc: dict[int, list] = defaultdict(list)
    by_rm: dict[int, list] = defaultdict(list)

    for csp in db.query(CSP).filter(working_clause()).all():
        state = evaluate(db, csp, today)
        needed = state.needs_upload              # types to ask for (excludes in-review)
        if not needed:
            continue
        docs = [{"type": t, "name": DOC_LABELS[t][0], "status": state.docs[t].status} for t in needed]
        scenario = SCENARIO_BY_COUNT.get(len(needed), "CSP_ALL_PENDING")
        cycle = (db.query(OutreachCycle)
                 .filter(OutreachCycle.csp_id == csp.id, OutreachCycle.closed_at.is_(None))
                 .order_by(OutreachCycle.anchor_date).first())
        reminder_week = ((today - cycle.anchor_date).days // 7 + 1) if cycle else None
        dc = db.get(InternalUser, csp.dc_id) if csp.dc_id else None

        csp_calls.append({
            "role": "CSP", "scenario": scenario,
            "csp_code": csp.current_code, "csp_name": csp.name,
            "to_number": _number(db, csp, "CSP"),
            "documents": docs,
            "reminder_week": reminder_week,
            "upload_deadline": deadline,
            "dc_name": dc.name if dc else None,
            "dc_number": _number(db, csp, "DC"),
            "rm_number": _number(db, csp, "RM"),
        })
        brief = {"csp_code": csp.current_code, "csp_name": csp.name, "documents": docs}
        if csp.dc_id:
            by_dc[csp.dc_id].append((csp, brief))
        if csp.rm_id:
            by_rm[csp.rm_id].append((csp, brief))

    def _staff_calls(groups: dict, kind: str, staff_role: str) -> list[dict]:
        out = []
        for _id, items in groups.items():
            first_csp = items[0][0]
            staff = db.get(InternalUser, _id)
            out.append({
                "role": staff_role, "scenario": f"{staff_role}_FOLLOWUP",
                f"{staff_role.lower()}_name": staff.name if staff else None,
                "to_number": _number(db, first_csp, staff_role),
                "upload_deadline": deadline,
                "csps": [b for (_c, b) in items],
            })
        return out

    out: list[dict] = []
    if role in ("CSP", "ALL"):
        out += csp_calls
    if role in ("DC", "ALL"):
        out += _staff_calls(by_dc, "DC", "DC")
    if role in ("RM", "ALL"):
        out += _staff_calls(by_rm, "RM", "RM")

    out = out[:limit]
    return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "upload_deadline_days": UPLOAD_DEADLINE_DAYS, "count": len(out), "calls": out}


# --------------------------------------------------------------------------- #
# Call-END callback (push model). The partner places the call, then POSTs the
# OUTCOME here. We own the wording: from the outcome we compose the message and
# draft it into the normal review queue (the recipient guard still applies, and
# nothing sends on its own). The WhatsApp key never leaves our side.
#
#   POST /api/voice/call-result   (header: X-Voice-Dispatch-Key)
#
# The call_id makes it idempotent: the same callback twice never double-drafts.
# --------------------------------------------------------------------------- #
dispatch_router = APIRouter(dependencies=[Depends(require_voice_dispatch)])


class CallResult(BaseModel):
    call_id: str                     # the partner's id for the call (idempotency key)
    csp_code: str                    # which CSP the call was about
    outcome: str                     # what happened (see OUTCOMES below)
    role: str = "CSP"                # who was called: CSP | DC | RM
    promised_date: str | None = None  # a date the person committed to, if any
    summary: str | None = None       # free-text of what was said (audit / fallback)
    ended_at: str | None = None      # when the call ended (ISO-8601), optional


# Outcomes that produce a CSP message. refused / wrong_number / no_answer are
# handled separately below. Add to this list as the partner confirms their values.
def _csp_text(outcome: str, name: str, code: str, when: str | None) -> tuple[str, str] | None:
    by = {
        "promised_submission": (
            f"नमस्ते {name} (KO {code}) 🙏\nधन्यवाद! हमने नोट कर लिया है कि आप अपने बाकी डॉक्यूमेंट"
            + (f" {when} तक" if when else " जल्द") + " जमा करेंगे। कृपया समय पर अपलोड करें।",
            f"Thank you, {name}. We've noted that you will submit your pending documents"
            + (f" by {when}" if when else " soon") + ". Please upload them on time."),
        "already_submitted": (
            f"धन्यवाद {name} (KO {code})! आपने बताया कि डॉक्यूमेंट जमा कर दिए हैं। "
            "हम जाँच करके आपका रिकॉर्ड अपडेट करेंगे।",
            f"Thank you, {name}. You mentioned the documents are already submitted — "
            "we'll verify and update your record."),
        "needs_help": (
            f"नमस्ते {name} (KO {code})। अपलोड में मदद के लिए हमारी टीम आपसे संपर्क करेगी।",
            f"Hello {name}. Our team will reach out to help you with the upload."),
        "no_answer": (
            f"नमस्ते {name} (KO {code})। हमने आपके बाकी डॉक्यूमेंट के बारे में कॉल करने की कोशिश की। "
            "कृपया अपने अपलोड लिंक से जमा करें।",
            f"Hello {name}. We tried to reach you about your pending documents. "
            "Please upload them using your link."),
    }
    return by.get(outcome)


@dispatch_router.post("/call-result")
def call_result(body: CallResult, db: Session = Depends(get_db)):
    role = (body.role or "CSP").upper()
    outcome = (body.outcome or "").strip().lower()
    csp = db.query(CSP).filter(CSP.current_code == body.csp_code).first()
    if csp is None:
        raise HTTPException(status_code=404, detail=f"No CSP with code {body.csp_code!r}.")

    key_base = f"voice:{body.call_id}"
    created: list = []
    note: str | None = None

    if role == "CSP":
        text = _csp_text(outcome, csp.name, csp.current_code, body.promised_date)
        if text:
            created += outbound.draft(
                db, csp=csp, role="CSP", template_key="VOICE_MESSAGE", key_base=key_base,
                ctx={"csp_name": csp.name, "csp_code": csp.current_code,
                     "voice_hi": text[0], "voice_en": text[1]})
        if outcome == "refused":
            # No message to the CSP; tell the DC to follow up.
            created += outbound.draft(
                db, csp=csp, role="DC", template_key="VOICE_MESSAGE", key_base=f"{key_base}:dc",
                ctx={"csp_name": csp.name, "csp_code": csp.current_code,
                     "voice_hi": f"CSP {csp.name} (KO {csp.current_code}) ने कॉल पर डॉक्यूमेंट जमा "
                                 "करने से मना किया। कृपया फॉलो-अप करें।",
                     "voice_en": f"CSP {csp.name} (KO {csp.current_code}) declined to submit documents "
                                 "on the call. Please follow up."})
        elif not text:
            note = f"Outcome '{outcome}' recorded; no message to send (e.g. wrong number)."
    else:
        note = f"{role} call recorded. This version sends CSP follow-ups only."

    db.commit()
    queued = [m for m in created if m.status == OutboundStatus.QUEUED_FOR_REVIEW]
    logger.info("voice_call_result call_id=%s role=%s outcome=%s csp=%s queued=%s",
                body.call_id, role, outcome, csp.current_code, len(queued))
    return {
        "status": "accepted",
        "call_id": body.call_id,
        "csp_code": csp.current_code,
        "role": role,
        "outcome": outcome,
        "messages_queued": len(queued),
        "message_ids": [m.id for m in created],
        "note": note,
    }
