"""
app/api/vendor.py
API for the outside AI-calling vendor (X-Vendor-Key). Pull model: at trigger
time the vendor pulls the list of people to call; our own agent still owns the
schedule (week 3-4 CSP+DC, week 5-6 +RM) and still sends every WhatsApp/email
link itself. The vendor only makes the voice call and speaks what we hand it.

GET /api/vendor/calls?role=CSP|DC|RM|ALL&limit=500

Each CSP entry carries only the nine agreed fields - CSP number, CSP name,
document name(s), status (missing/expired), reminder week, DC name, DC number,
RM number - plus a scenario code so the vendor picks the right script. No
document file is ever sent. Numbers come through the recipient guard, so only
a number the calling sheet lists for that CSP/DC/RM is ever returned.

Off until VENDOR_CALLS_ENABLED is on and VENDOR_API_KEY is set (see
app/auth.require_vendor), so nothing leaves before the data-sharing agreement
is in place.
"""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..auth import require_vendor
from ..comms import outbound
from ..compliance import DOC_LABELS, evaluate, working_clause
from ..config import UPLOAD_DEADLINE_DAYS
from ..db import get_db
from ..models import CSP, InternalUser, OutreachCycle

router = APIRouter(dependencies=[Depends(require_vendor)])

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
