"""
Bilingual message templates: Hindi first, English below, in a short
WhatsApp form and a longer email form.

render(key, channel, ctx) -> {"subject": ..., "body": ...}

ctx keys (all optional except csp_name/csp_code):
  csp_name, csp_code, docs (list of {label_en, label_hi, status, issue, expiry,
  days_left}), doc_label_en/hi (the one document a renewal is about),
  expiry, days_left, upload_link, rm_name, rm_phone, dc_name, stage,
  csp_phone, reason, attempt
"""
from typing import Any

SCAN_RULES_HI = (
    "अपलोड के नियम:\n"
    "• स्कैन की हुई PDF ही अपलोड करें (मोबाइल से: Google Drive → Scan, या Adobe Scan ऐप, या कैमरा का 'Document' मोड)।\n"
    "• सारे पेज पूरे और सीधे हों, कोई हिस्सा कटा न हो।\n"
    "• अच्छी रोशनी में, धुंधला (blur) न हो। स्क्रीन की फोटो न लें।"
)
SCAN_RULES_EN = (
    "Upload rules:\n"
    "• Upload a scanned PDF (on your phone: Google Drive → Scan, the Adobe Scan app, or the camera's 'Document' mode).\n"
    "• All pages, complete and straight, nothing cut off.\n"
    "• Good light, not blurry. Do not photograph a screen."
)

STATUS_HI = {"VALID": "ठीक है ✅", "EXPIRED": "रिन्यू करना है (Expired)", "MISSING": "अभी जमा नहीं हुआ",
             "UNREADABLE": "फोटो साफ़ नहीं है", "IN_REVIEW": "जाँच हो रही है 🔍"}
STATUS_EN = {"VALID": "Valid", "EXPIRED": "Expired", "MISSING": "Not received",
             "UNREADABLE": "Not readable (blurry)", "IN_REVIEW": "Being checked"}


def _doc_lines(ctx: dict, lang: str) -> str:
    lines = []
    for d in ctx.get("docs") or []:
        label = d["label_hi"] if lang == "hi" else d["label_en"]
        status = (STATUS_HI if lang == "hi" else STATUS_EN).get(d["status"], d["status"])
        extra = ""
        if d.get("expiry") and d["status"] != "IN_REVIEW":
            if lang != "hi":
                extra = f" (expiry: {d['expiry']})"
            elif d["status"] == "EXPIRED":
                extra = f" (तारीख निकल गई: {d['expiry']})"
            else:
                extra = f" (मान्य: {d['expiry']} तक)"
        lines.append(f"• {label}: {status}{extra}")
    return "\n".join(lines)


def _needed(ctx: dict, lang: str) -> str:
    key = "label_hi" if lang == "hi" else "label_en"
    names = [d[key] for d in ctx.get("docs") or [] if d["status"] != "VALID"]
    return ", ".join(names)


def _contact(ctx: dict, lang: str) -> str:
    """Help line for CSPs: the question box on their upload page. Staff
    names and numbers are never given to CSPs."""
    from .upload_receipt import HELP_EN, HELP_HI
    return HELP_HI if lang == "hi" else HELP_EN


# Documents a CSP gave to the RM earlier may never have reached us.
EARLIER_HI = "अगर आपने ये डॉक्यूमेंट पहले अपने RM को दिए थे, तो हो सकता है वो हमारे रिकॉर्ड में नहीं आए।"
EARLIER_EN = "If you gave them to your RM earlier, they may not have reached our records."
FORM_HI = "फॉर्म में आपकी कोई जानकारी खाली या गलत हो तो सही भर दें। हमारी टीम पूरी जाँच के बाद ही उसे बदलेगी।"
FORM_EN = "If any of your details in the form are missing or wrong, please correct them. Our team checks every change before it is applied."


def _link(ctx: dict, lang: str) -> str:
    if not ctx.get("upload_link"):
        return ""
    return (f"यहाँ अपलोड करें: {ctx['upload_link']}" if lang == "hi"
            else f"Upload here: {ctx['upload_link']}")


# Each builder returns (subject, hindi_block, english_block).
def _renewal_notice(c):
    return (f"Renewal due: {c['doc_label_en']} expires on {c['expiry']} | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}),\n"
            f"आपका {c['doc_label_hi']} {c['expiry']} तक ही मान्य है ({c['days_left']} दिन बाकी)।\n"
            f"कृपया समय रहते इसे रिन्यू करवा लें और नया डॉक्यूमेंट अपलोड करें, ताकि आपका काम बिना रुके चलता रहे।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\n"
            f"Your {c['doc_label_en']} expires on {c['expiry']} ({c['days_left']} days left).\n"
            f"Please renew it in time and upload the new document so your terminal stays active.")


def _renewal_followup(c):
    s, hi, en = _renewal_notice(c)
    return ("Reminder: " + s,
            "रिमाइंडर: " + hi + "\nहमें अभी तक नया डॉक्यूमेंट नहीं मिला है।",
            "Reminder: " + en + "\nWe have not received the renewed document yet.")


def _renewal_final(c):
    return (f"URGENT: {c['doc_label_en']} expires in {c['days_left']} day(s) | KO {c['csp_code']}",
            f"ज़रूरी: {c['csp_name']} (KO {c['csp_code']}):\n"
            f"आपका {c['doc_label_hi']} सिर्फ़ {c['days_left']} दिन और ({c['expiry']} तक) मान्य है। "
            f"इसके बाद आपका टर्मिनल रुक सकता है, इसलिए कृपया जल्दी से नया डॉक्यूमेंट अपलोड करें।",
            f"Urgent notice for {c['csp_name']} (KO {c['csp_code']}):\n"
            f"Your {c['doc_label_en']} expires in {c['days_left']} day(s) ({c['expiry']}). "
            f"Your terminal may be blocked after expiry. Please upload the renewed document now.")


def _upload_missing(c):
    return (f"Documents needed: {_needed(c, 'en')} | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}),\nआपके डॉक्यूमेंट की जानकारी:\n{_doc_lines(c, 'hi')}\n"
            f"{EARLIER_HI}\nये डॉक्यूमेंट जमा करना ज़रूरी है, कृपया अपलोड करें: {_needed(c, 'hi')}।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\nYour document status:\n{_doc_lines(c, 'en')}\n"
            f"{EARLIER_EN}\nThese documents are mandatory, please upload: {_needed(c, 'en')}.")


def _upload_expired(c):
    return (f"Expired documents: please upload renewed copies | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}),\nआपके कुछ डॉक्यूमेंट की तारीख निकल चुकी है:\n{_doc_lines(c, 'hi')}\n"
            f"कृपया इन्हें रिन्यू करवाकर नए डॉक्यूमेंट अपलोड करें: {_needed(c, 'hi')}। "
            f"पुराने डॉक्यूमेंट की वजह से आपका टर्मिनल रुक सकता है।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\nSome of your documents have expired:\n{_doc_lines(c, 'en')}\n"
            f"Please renew and upload: {_needed(c, 'en')}. Your terminal may be blocked while documents are expired.")


def _onboard_all(c):
    return (f"Please upload your CSP documents | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}),\nहमारे रिकॉर्ड में अभी आपके सीएसपी डॉक्यूमेंट जमा नहीं हैं। {EARLIER_HI}\n"
            f"ये तीनों डॉक्यूमेंट जमा करना ज़रूरी है: सीएसपी एग्रीमेंट, पुलिस वेरिफिकेशन / चरित्र प्रमाण पत्र, और आईआईबीएफ सर्टिफिकेट।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\nWe don't have your CSP documents on record yet. {EARLIER_EN}\n"
            f"All three are mandatory: CSP Agreement, Police Verification / Character Certificate, and IIBF Certificate.")


def _unreadable_reupload(c):
    return (f"Document not readable: please upload a scanned PDF | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}),\nआपका {c.get('doc_label_hi', 'डॉक्यूमेंट')} जो हमें मिला था "
            f"(आपसे या आपके RM से), वो साफ़ पढ़ा नहीं जा सका (फोटो धुंधली है या पूरी नहीं है), इसलिए वो हमारे रिकॉर्ड में नहीं आ पाया।\n"
            f"ये डॉक्यूमेंट जमा करना ज़रूरी है। कृपया स्कैन की हुई साफ़ PDF फिर से अपलोड करें।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\nThe {c.get('doc_label_en', 'document')} we received "
            f"(from you or your RM) could not be read (the photo is blurry or incomplete), so it is not on our records.\n"
            f"This document is mandatory. Please upload a clear scanned PDF again.")


def _link_request(c):
    # The CSP asked for their link on the public page (app/api/portal.py).
    return (f"Your document upload link | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}),\nआपने डॉक्यूमेंट अपलोड करने का लिंक माँगा था। "
            f"यह लिंक सिर्फ़ आपके लिए है, इसे किसी और को न भेजें।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\nYou asked for your document upload link. "
            f"It is only for you, please don't share it.")


def _escalation(role):
    def build(c):
        who = c.get("rm_name") if role == "RM" else c.get("dc_name")
        return (f"[{role} action] KO {c['csp_code']} {c['csp_name']}: documents pending",
                f"{who or role} जी,\nKO {c['csp_code']} ({c['csp_name']}, मोबाइल {c.get('csp_phone') or 'नहीं है'}) ने "
                f"कई बार याद दिलाने के बाद भी डॉक्यूमेंट अपलोड नहीं किए हैं।\n{_doc_lines(c, 'hi')}\n"
                f"कृपया CSP से बात करके अपलोड करवा दें।",
                f"Dear {who or role},\nKO {c['csp_code']} ({c['csp_name']}, mobile {c.get('csp_phone') or 'not available'}) has not "
                f"uploaded documents despite {c.get('attempt') or 'several'} reminders.\n{_doc_lines(c, 'en')}\n"
                f"Please contact the CSP and help them upload. Their upload link: {c.get('upload_link') or '-'}")
    return build


def _upload_success_all(c):
    return (f"Thank you: your form is submitted | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}) 🙏\n"
            f"फ़ॉर्म भरने के लिए आपका बहुत-बहुत धन्यवाद! 🎉\n"
            f"आपके तीनों डॉक्यूमेंट (सीएसपी एग्रीमेंट, पुलिस वेरिफिकेशन और आईआईबीएफ सर्टिफिकेट) जाँच में सही पाए गए हैं और आपका फ़ॉर्म जमा हो गया है।\n"
            f"अभी आपको कुछ और करने की ज़रूरत नहीं है। किसी डॉक्यूमेंट की तारीख खत्म होने से पहले हम आपको समय पर याद दिला देंगे।\n"
            f"समय पर डॉक्यूमेंट जमा करने के लिए आपका धन्यवाद! 🙏",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\n"
            f"Thank you so much for filling the form! All three of your documents (CSP Agreement, Police Verification, "
            f"IIBF Certificate) have been checked and are valid, and your form is submitted.\n"
            f"Nothing more is needed for now; we will remind you before any document is due to expire. "
            f"Thank you for being on time!")


def _upload_receipt(c):
    return (f"Your documents: what we recorded | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}) 🙏\nआपके भेजे डॉक्यूमेंट की जानकारी:\n"
            f"✅ रिकॉर्ड हो गए: {c.get('ok_hi', 'कोई नहीं')}\n"
            f"🔍 हमारी टीम जाँच रही है: {c.get('check_hi', 'कोई नहीं')}\n"
            f"❌ रिकॉर्ड नहीं हुए: {c.get('bad_hi', 'कोई नहीं')}\n"
            f"जो रिकॉर्ड नहीं हुए, उन्हें ठीक करके इसी लिंक से फिर से अपलोड करें।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\nRecorded: {c.get('ok_en', 'none')}\n"
            f"Being checked by our team: {c.get('check_en', 'none')}\nNot recorded: {c.get('bad_en', 'none')}\n"
            f"Please fix and upload the ones not recorded again, using the same link.")


def _upload_partial_rejected(c):
    reasons_hi = c.get("rejected_reasons_hi", "डॉक्यूमेंट साफ़ नहीं है या सही नहीं है।")
    reasons_en = c.get("rejected_reasons_en", "Document is not clear or incorrect.")
    return (f"Action Required: Upload rejected | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}),\n"
            f"आपके द्वारा अपलोड किए गए दस्तावेज़ स्वीकार नहीं किए जा सके:\n{reasons_hi}\n\n"
            f"⚠️ कृपया ध्यान दें: अपने टर्मिनल को चालू रखने के लिए सही और साफ़ स्कैन किया हुआ दस्तावेज़ नीचे दिए गए लिंक से तुरंत दोबारा अपलोड करें।",
            f"Hello {c['csp_name']} (KO {c['csp_code']}),\n"
            f"The following document(s) uploaded by you could not be accepted:\n{reasons_en}\n\n"
            f"⚠️ Please note: To prevent terminal deactivation, please strictly re-upload a clear scanned copy immediately using the link below.")


def _upload_nudge(c):
    return (f"Reminder: documents still pending | KO {c['csp_code']}",
            f"नमस्ते {c['csp_name']} (KO {c['csp_code']}) 🙏\nरिमाइंडर: आपके ये डॉक्यूमेंट अभी बाकी हैं: "
            f"{c.get('doc_hi', '')}। अपलोड का लिंक ऊपर वाले मैसेज में है।",
            f"Reminder: these documents are still pending: {c.get('doc_en', '')}. "
            "The upload link is in the message above.")


def _final_notice(c):
    """The final notice (app/final_notice.py), as approved on 04-11-2026."""
    return (f"Final notice: documents pending | KO {c['csp_code']}",
            f"⚠️ अंतिम सूचना / FINAL NOTICE – Eko CSP\n\nप्रिय {c['csp_name']} (KO {c['csp_code']}),\n\n"
            f"आपके CSP के ये डॉक्यूमेंट अभी तक जमा नहीं हुए हैं:\n❌ {c['docs_hi']}\n\n"
            f"👉 {c['when_hi']} शाम 6 बजे तक नीचे दिए लिंक पर अपलोड करें:\n{c['common_link']}\n"
            f"(लिंक खोलकर अपना KO कोड {c['csp_code']} और अपने रजिस्टर्ड मोबाइल नंबर के आखिरी 4 अंक डालें)\n\n"
            "समय पर अपलोड न होने पर आपका CSP टर्मिनल बंद कर दिया जाएगा। सेवा बंद होने की पूरी ज़िम्मेदारी आपकी होगी।\n\n"
            f"मदद के लिए अपने DC या RM {c['rm_name']} से संपर्क करें।",
            f"Dear {c['csp_name']} (KO {c['csp_code']}),\n\nThe following documents for your CSP are still pending:\n"
            f"❌ {c['docs_en']}\n\n👉 Upload them by 6 PM {c['when_en']}, using this link:\n{c['common_link']}\n"
            f"(Open the link and enter your KO code {c['csp_code']} and the last 4 digits of your registered mobile number)\n\n"
            "If they are not uploaded in time, your CSP terminal will be closed, and you will be responsible for the "
            f"service being stopped.\n\nFor help, contact your DC or RM {c['rm_name']}.")


# The 45-day plan's messages (app/policy.py, PLAN_WEEKS), agreed 2026-11-04.
# {m} = reminders actually sent, {d} = days since the first one.
PLAN_HI = {
    "PLAN_REMINDED": 'नमस्ते {n} (KO {k}) 🙏\nहमने आपको पिछले {d} दिनों में {m} बार डॉक्यूमेंट जमा करने के लिए याद दिलाया है, लेकिन ये अभी तक नहीं मिले: {doc}।\nकृपया जल्द से जल्द नीचे दिए लिंक पर अपलोड करें, ताकि आपका CSP बिना रुकावट चलता रहे।',
    "PLAN_WARNING": '⚠️ चेतावनी / WARNING\n{n} (KO {k}), {m} बार याद दिलाने के बाद भी आपके ये डॉक्यूमेंट नहीं मिले: {doc}।\nआपके DC को भी इसकी जानकारी दे दी गई है। डॉक्यूमेंट जमा न होने पर आपके CSP पर कार्रवाई होगी। आज ही अपलोड करें।',
    "PLAN_CLOSING_SOON": '🚨 ज़रूरी सूचना / URGENT\n{n} (KO {k}), {d} दिनों में {m} संदेशों के बाद भी आपके डॉक्यूमेंट जमा नहीं हुए: {doc}।\nअगर {date} तक (3 दिन में) अपलोड नहीं किए, तो आपका CSP टर्मिनल बंद कर दिया जाएगा और आपकी revenue line बंद हो जाएगी। इसकी पूरी ज़िम्मेदारी आपकी होगी। आपके RM और DC को भी सूचित कर दिया गया है।',
    "PLAN_CLOSING_NOW": '⛔ अंतिम सूचना / FINAL NOTICE\n{n} (KO {k}), {d} दिनों में {m} संदेशों के बाद भी आपके डॉक्यूमेंट जमा नहीं हुए: {doc}।\nआपका CSP टर्मिनल और revenue line अब बंद की जा रही है। इसे रोकने का यह आखिरी मौका है — तुरंत अपलोड करें।',
}
PLAN_EN = {
    "PLAN_REMINDED": 'Hello {n}, we have reminded you {m} times in the last {d} days, but we still have not received: {doc}. Please upload them soon so your CSP keeps running without interruption.',
    "PLAN_WARNING": '{n}, even after {m} reminders over {d} days, we have not received: {doc}. Your DC has also been informed. If they are not submitted, action will be taken on your CSP. Upload today.',
    "PLAN_CLOSING_SOON": '{n}, after {m} messages over {d} days your documents are still pending: {doc}. If they are not uploaded by {date} (3 days), your CSP terminal will be closed and your revenue line will stop. You will be fully responsible. Your RM and DC have been informed.',
    "PLAN_CLOSING_NOW": '{n}, after {m} messages over {d} days your documents are still not submitted: {doc}. Your CSP terminal and revenue line are now being closed. This is your last chance to stop it: upload immediately.',
}
PLAN_SUBJECT = {
    "PLAN_REMINDED": 'Reminder: documents still pending',
    "PLAN_WARNING": 'Warning: documents still pending',
    "PLAN_CLOSING_SOON": 'Urgent: terminal closes in 3 days',
    "PLAN_CLOSING_NOW": 'Final notice: terminal being closed',
}


def _plan(key):
    def build(c):
        v = {"n": c["csp_name"], "k": c["csp_code"], "m": c.get("reminders", ""), "d": c.get("reminder_days", ""),
             "date": c.get("closing_date", "")}
        link = f"\n📎 {c['upload_link']}" if c.get("upload_link") else ""
        return (f"{PLAN_SUBJECT[key]} | KO {c['csp_code']}",
                PLAN_HI[key].format(**v, doc=c.get("docs_hi", "")),
                PLAN_EN[key].format(**v, doc=c.get("docs_en", "")) + link)
    return build


def plan_list_text(name: str, count: int, rows: str) -> str:
    """The 45-day plan's weekly DC / RM list (app/escalation.py), as it reads on WhatsApp."""
    return (f"नमस्ते {name} 🙏\n\nआपके {count} CSP के डॉक्यूमेंट अभी भी बाकी हैं, जबकि इन्हें कई बार WhatsApp पर याद "
            f"दिलाया जा चुका है (A = एग्रीमेंट, P = पुलिस वेरिफिकेशन, I = IIBF; msgs = भेजे गए संदेश):\n{rows}\n\n"
            "कृपया इन CSP से बात करके इस हफ़्ते डॉक्यूमेंट अपलोड करवाएँ।\n\n"
            f"Hello {name}, {count} of your CSPs still have documents pending despite repeated reminders (list above). "
            "Please get them uploaded this week.\n— Eko")


def staff_list_text(name: str, count: int, codes: str) -> str:
    """The RM / DC list (app/escalation.py), as it reads on WhatsApp."""
    return (f"नमस्ते {name} 🙏\n\nआपके {count} CSP के डॉक्यूमेंट अभी बाकी हैं "
            f"(A = एग्रीमेंट, P = पुलिस वेरिफिकेशन, I = IIBF):\n{codes}\n\n"
            "कृपया इन CSP को कॉल करके जल्दी अपलोड करवाएँ। हर CSP के WhatsApp पर उसका अपलोड लिंक भेजा जा चुका है।\n\n"
            f"Hello {name}, {count} of your CSPs still have documents to upload (list above). Please call them and "
            "get the documents uploaded; each CSP has their upload link on WhatsApp.\n— Eko")


def _voice_message(c):
    """A follow-up after an AI voice call. The caller composes the Hindi and
    English text (per call outcome) and passes it as voice_hi / voice_en, so the
    wording stays with us even though the partner placed the call."""
    return (c.get("subject") or f"Follow-up after our call | KO {c['csp_code']}",
            c.get("voice_hi", ""), c.get("voice_en", ""))


TEMPLATES = {
    "RENEWAL_NOTICE": _renewal_notice,
    "RENEWAL_FOLLOWUP": _renewal_followup,
    "RENEWAL_FINAL": _renewal_final,
    "UPLOAD_MISSING": _upload_missing,
    "UPLOAD_EXPIRED": _upload_expired,
    "ONBOARD_ALL": _onboard_all,
    "UNREADABLE_REUPLOAD": _unreadable_reupload,
    "LINK_REQUEST": _link_request,
    "UPLOAD_SUCCESS_ALL": _upload_success_all,
    "UPLOAD_RECEIPT": _upload_receipt,
    "UPLOAD_PARTIAL_REJECTED": _upload_partial_rejected,
    "ESCALATION_RM": _escalation("RM"),
    "ESCALATION_DC": _escalation("DC"),
    "UPLOAD_NUDGE": _upload_nudge,
    "FINAL_NOTICE": _final_notice,
    "VOICE_MESSAGE": _voice_message,
    **{k: _plan(k) for k in ("PLAN_REMINDED", "PLAN_WARNING", "PLAN_CLOSING_SOON", "PLAN_CLOSING_NOW")},
}
CSP_FACING = {"RENEWAL_NOTICE", "RENEWAL_FOLLOWUP", "RENEWAL_FINAL", "UPLOAD_MISSING",
              "UPLOAD_EXPIRED", "ONBOARD_ALL", "UNREADABLE_REUPLOAD", "LINK_REQUEST",
              "UPLOAD_SUCCESS_ALL", "UPLOAD_PARTIAL_REJECTED", "UPLOAD_RECEIPT"}


def render(key: str, channel: str, ctx: dict[str, Any]) -> dict[str, str]:
    if key not in TEMPLATES:
        raise KeyError(f"unknown template {key}")
    subject, hi, en = TEMPLATES[key](ctx)
    csp_facing = key in CSP_FACING
    form = csp_facing and bool(ctx.get("upload_link"))
    hi_parts = [hi, _link(ctx, "hi") if csp_facing else "", FORM_HI if form else "",
                _contact(ctx, "hi") if csp_facing else ""]
    en_parts = [en, _link(ctx, "en") if csp_facing else "", FORM_EN if form else "",
                _contact(ctx, "en") if csp_facing else ""]
    upload_tips = csp_facing and key != "UPLOAD_SUCCESS_ALL"     # nothing left to upload: no scan tips
    if upload_tips and channel == "EMAIL":
        hi_parts.append(SCAN_RULES_HI)
        en_parts.append(SCAN_RULES_EN)
    elif upload_tips:
        hi_parts.append("कृपया स्कैन की हुई साफ़ PDF ही अपलोड करें।")
        en_parts.append("Please upload a clear scanned PDF.")
    hindi = "\n".join(p for p in hi_parts if p)
    english = "\n".join(p for p in en_parts if p)
    sep = "\n\n———\n\n" if channel == "EMAIL" else "\n\n"
    footer = "\n\n— Eko CSP Support / ईको सीएसपी हेल्प" if channel == "EMAIL" else "\n— Eko"
    return {"subject": subject, "body": hindi + sep + english + footer}
