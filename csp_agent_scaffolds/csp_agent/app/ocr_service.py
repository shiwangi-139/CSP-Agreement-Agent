"""
app/ocr_service.py
Robust Multi-Tier OCR & Allowlist Pre-Filtering Engine.
- Strictly allows ONLY 3 document types:
  1. CSP Agreement
  2. Police Verification / Character Certificate (English & Hindi)
  3. IIBF Certificate
- Immediately rejects unauthorized documents (Aadhaar, PAN, Bank Statements, Photos).
- Supports digital text extraction via PyMuPDF with seamless OCR fallback.
- Provides interactive side-by-side OCR engine benchmarking.
"""

import io
import os
import re
import time
import logging
from typing import Tuple, Dict, Any, Optional
import fitz  # PyMuPDF
from PIL import Image

# Ensure custom Hindi tessdata model is recognized if present
TESSDATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "tessdata"))
if os.path.exists(TESSDATA_DIR) and "TESSDATA_PREFIX" not in os.environ:
    os.environ["TESSDATA_PREFIX"] = TESSDATA_DIR

logger = logging.getLogger(__name__)


# Permitted document keywords
AGREEMENT_SIGNATURES = [
    "customer service point agreement", "csp agreement", "service point agreement",
    "india non judicial", "non-judicial stamp", "agreement for customer service point",
    "kiosk banking agreement", "business correspondent agreement", "stamp duty",
    "memorandum of an agreement", "appointment of csp of eko", "eko india financial services",
    "eko bharat vantures", "article 5 agreement"
]

PVR_SIGNATURES = [
    "police verification", "character certificate", "character & antecedent",
    "police clearance", "pvr", "pcc", "cctns", "superintendent of police",
    "चरित्र प्रमाण पत्र", "पुलिस सत्यापन", "पुलिस अधीक्षक", "निर्गत तिथि"
]

IIBF_SIGNATURES = [
    "indian institute of banking and finance", "indian institute of banking & finance",
    "iibf", "bc/bf", "bcbf", "business correspondents", "bc / bf examination",
    "certificate examination for business correspondents"
]

# Strict Disallowlist Signatures (Zero Storage for standalone unauthorized docs)
UNAUTHORIZED_SIGNATURES = [
    "unique identification authority of india", "मेरा आधार",
    "income tax department", "permanent account number card",
    "account statement", "bank statement", "passbook", "statement of account",
    "curriculum vitae", "resume", "offer letter", "appointment letter", "salary slip"
]


def page_text_layer(pdf_page) -> str:
    """A PDF page's text layer. On a filled-in PDF form the typed values live
    in form boxes, which get_text() leaves out or puts after everything else
    ("Valid from ____ to ____" ... "16/10/2025 15/10/2027"): here each value
    is put back where it stands on its line, the blanks under it dropped."""
    widgets = [w for w in (pdf_page.widgets() or []) if str(w.field_value or "").strip()]
    if not widgets:
        return pdf_page.get_text() or ""
    boxes = [w.rect for w in widgets]
    inside = lambda x0, y0, x1, y1: any(b.contains(fitz.Point((x0 + x1) / 2, (y0 + y1) / 2)) for b in boxes)
    words = [(x0, y0, x1, y1, t) for x0, y0, x1, y1, t, *_ in pdf_page.get_text("words")
             if not inside(x0, y0, x1, y1) and t.strip("_.,:;-")]
    words += [(w.rect.x0, w.rect.y0, w.rect.x1, w.rect.y1, " ".join(str(w.field_value).split())) for w in widgets]
    lines: list[list] = []
    for wd in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        mid, height = (wd[1] + wd[3]) / 2, max(wd[3] - wd[1], 1)
        if lines and abs(mid - lines[-1][0]) <= height * 0.6:
            lines[-1][1].append(wd)
        else:
            lines.append([mid, [wd]])
    return "\n".join(" ".join(w[4] for w in sorted(ws, key=lambda w: w[0])) for _, ws in lines)


def extract_pdf_pages_text(pdf_bytes: bytes, max_pages: int = 5) -> str:
    """Extracts text using PyMuPDF embedded text layer."""
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        text = ""
        for idx in range(min(len(doc), max_pages)):
            text += page_text_layer(doc[idx]) + "\n"
        return text.strip()
    except Exception as e:
        logger.warning(f"PyMuPDF text extraction failed: {e}")
        return ""


def run_tesseract_ocr(pdf_bytes: bytes, lang: str = "eng+hin", max_pages: int = 3, dpi: int = 200) -> Tuple[str, float]:
    """Runs image rendering and Tesseract OCR on scanned pages."""
    start_time = time.time()
    ocr_text = ""
    try:
        import pytesseract
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        # Check available tesseract languages
        try:
            installed_langs = pytesseract.get_languages()
            use_lang = lang if ("hin" in installed_langs or "+" not in lang) else "eng"
        except Exception:
            use_lang = "eng"

        for page_idx in range(min(len(doc), max_pages)):
            page = doc[page_idx]
            pix = page.get_pixmap(dpi=dpi)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            # Image preprocessing: Convert to grayscale for cleaner contrast
            img_gray = img.convert("L")
            page_text = pytesseract.image_to_string(img_gray, lang=use_lang)
            ocr_text += f"\n--- Page {page_idx + 1} ---\n" + page_text

        duration = time.time() - start_time
        return ocr_text.strip(), duration
    except Exception as e:
        logger.warning(f"Tesseract OCR failed: {e}")
        return "", time.time() - start_time


_easyocr_reader = None


def get_easyocr_reader():
    """Lazily initializes and caches EasyOCR reader, storing models on the large DATA disk if available."""
    global _easyocr_reader
    if _easyocr_reader is None:
        try:
            import easyocr
            model_dir = os.getenv("EASYOCR_MODEL_DIR")
            if not model_dir and os.path.exists("/run/media/shiwangis-sinha/DATA"):
                model_dir = "/run/media/shiwangis-sinha/DATA/easyocr_models"
            if model_dir:
                os.makedirs(model_dir, exist_ok=True)
                _easyocr_reader = easyocr.Reader(['en', 'hi'], model_storage_directory=model_dir, user_network_directory=model_dir, gpu=False)
            else:
                _easyocr_reader = easyocr.Reader(['en', 'hi'], gpu=False)
        except Exception as e:
            logger.debug(f"EasyOCR not available: {e}")
            return None
    return _easyocr_reader


def run_easyocr(pdf_bytes: bytes, max_pages: int = 3, dpi: int = 150) -> Tuple[str, float]:
    """Runs EasyOCR text extraction on rendered PDF pages."""
    start_time = time.time()
    reader = get_easyocr_reader()
    if not reader:
        return "", time.time() - start_time

    ocr_text = ""
    try:
        import numpy as np
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page_idx in range(min(len(doc), max_pages)):
            page = doc[page_idx]
            pix = page.get_pixmap(dpi=dpi)
            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
            img_np = np.array(img)
            results = reader.readtext(img_np, detail=0)
            page_text = "\n".join(results)
            ocr_text += f"\n--- Page {page_idx + 1} ---\n" + page_text
        return ocr_text.strip(), time.time() - start_time
    except Exception as e:
        logger.warning(f"EasyOCR execution failed: {e}")
        return "", time.time() - start_time


def extract_document_text(pdf_bytes: bytes) -> Tuple[str, str, float]:
    """
    Tiered extraction:
    1. PyMuPDF Digital text layer.
    2. If text < 100 characters:
       - Uses EasyOCR if OCR_ENGINE=easyocr and package is installed.
       - Otherwise uses bilingual Tesseract OCR (eng+hin).
    Returns (extracted_text, method_used, duration_seconds).
    """
    start = time.time()
    digital_text = extract_pdf_pages_text(pdf_bytes)
    if len(digital_text) >= 100:
        return digital_text, "DIGITAL_PYMUPDF", time.time() - start

    ocr_engine = os.getenv("OCR_ENGINE", "tesseract").lower()
    if ocr_engine == "easyocr":
        easy_text, easy_time = run_easyocr(pdf_bytes)
        if len(easy_text) > 0:
            return easy_text, "EASYOCR", easy_time

    # Fallback to local OCR for scans
    ocr_text, ocr_time = run_tesseract_ocr(pdf_bytes)
    if len(ocr_text) > 0:
        return ocr_text, "BILINGUAL_TESSERACT_OCR", ocr_time

    # Secondary fallback to EasyOCR if installed
    if ocr_engine != "easyocr":
        easy_text, easy_time = run_easyocr(pdf_bytes)
        if len(easy_text) > 0:
            return easy_text, "EASYOCR_FALLBACK", easy_time

    return digital_text, "EMPTY_FALLBACK", time.time() - start


# Phrases that identify the document by themselves. Company names, "stamp
# duty" etc. appear on many other Eko papers (e.g. the Business Continuity
# Plan) and are NOT enough on their own.
STRONG_AGREEMENT = [
    r"customer\s*service\s*point\s*agreement", r"\bcsp\s+agreement", r"service\s+point\s+agreement",
    r"kiosk\s+banking\s+agreement", r"business\s+correspondent\s+agreement",
    r"agreement\s+for\s+customer\s+service\s+point", r"article\s*[5§]\s*agreement",
    r"memorandum\s+of\s+an?\s+agreement", r"appointment\s+of\s+csp\s+of\s+eko",
    r"customer\s*service\s*point", r"kiosk\s*banking", r"appointment\s+of\s+csp",
    r"eko\s+india\s+financial", r"eko\s+bharat",
]
STRONG_PVR = [
    r"police\s+verification", r"character\s+certificate", r"character\s*(?:&|and)\s*antecedent",
    r"character\s+verification",
    r"character\s+certif\w*", r"character\s+cerlificale",
    r"police\s+clearance", r"\bpvr\b", r"\bpcc\b", r"\bcctns\b",
    r"superintendent\s+of\s+p[os]li[ec]e", r"sr\.?\s*superintendent",
    r"office\s+of\s+superintendent", r"sp\s+office",
    r"serviceonline(?:\.bihar)?", r"grahak\s+sewa\s+kendra",
    r"charaeter\s+verilicaticn",
    r"चरित्र\s*प्रमाण\s*पत्र", r"पुलिस\s*सत्यापन", r"चरित्र\s*सत्यापन",
    # variants seen on CSP uploads: hyphenated / OCR-split Hindi, other names
    r"चरित्र\s*[-–—]?\s*प्रमाण\s*[-–—]?\s*पत्र", r"आचरण\s*[-–—]?\s*प्रमाण\s*[-–—]?\s*पत्र",
    r"चाल\s*चलन", r"पुलिस\s*[-–—]?\s*(?:वेरिफिकेशन|सत्यापन)", r"antecedents?\s+verification",
    r"conduct\s+certificate", r"character\s*(?:&|and)\s*conduct", r"police\s+character",
    r"police\s+records?",
    # issued-certificate body wording (the heading is often cut off or garbled):
    # UP "Local Intelligence Unit ... District Crime Record Bureau", Jharkhand
    # "चरित्र और पूर्ववृत्त का सत्यापन ... कोई प्रतिकूल बात नहीं पाई गई", Bihar "आचरन".
    r"local\s+intelligence\s+unit", r"district\s+crime\s+records?\s+bureau",
    r"चरित्र\s*(?:और|एवं|व)\s*पूर्ववृत्त", r"पूर्ववृत्त\s*का\s*सत्यापन", r"कोई\s*प्रतिकूल",
    r"थान[ेा]\s*के\s*अभिलेख", r"आचरन\s*[-–—]?\s*प्रमाण",
]
# A PVR / character certificate / PCC *application or fee receipt*, not the
# certificate: UP Police "Service Request Receipt" (Request Type, Current
# Status, Date of Submission), UP Police "Character Certificate Challan
# Receipt" (Challan No., Bank Transaction), Haryana Police "CHARACTER
# VERIFICATION REQUEST" (the application form). None has the wording of an
# issued certificate.
PVR_APPLICATION = [
    r"service\s+request\s+receipt", r"request\s+type\s*:", r"date\s+of\s+submission",
    r"current\s+status\s*:", r"acknowledge?ment\s+(?:slip|receipt)", r"application\s+status",
    r"application\s+(?:has\s+been\s+)?(?:received|submitted|registered)", r"track\s+your\s+application",
    r"आवेदन\s*(?:की\s*)?(?:स्थिति|पावती)", r"पावती",
    # fee payment: UP Police "Character Certificate Challan Receipt"
    r"challan", r"bank\s+transaction", r"head\s+of\s+account", r"payment\s+receipt",
    r"service\s+request(?:ed)?\s+(?:no|for)",
    # the application form itself: Haryana "CHARACTER VERIFICATION REQUEST"
    r"verification\s+request", r"purpose\s+(?:for|of)\s+applying", r"applicant\s+name", r"आवेदक\s*का\s*नाम",
    # more application forms / receipts seen in CSP mail (Delhi PCC, Haryana,
    # UP, Maharashtra): "PCC APPLICATION FORM ... STATUS: UNDER", "Character
    # Certificate APPLICATION RECEIPE" (sic), "Receiving Receipt ... REQUEST
    # Form No. ... Apply Date", "Application cum Personal Particulars Form"
    r"application\s+form", r"application\s+rece\w*", r"receiving\s+receipt", r"request\s+form",
    r"apply\s+date", r"reason\s+for\s+application", r"personal\s+particulars\s+form",
    r"status\s*:?\s*under\b",
    # Bihar RTPS "आवेदन का विवरण ... सेवा प्रदान करने की प्रस्तावित तिथि"
    r"आवेदन\s*का\s*विवरण", r"प्रस्तावित\s*तिथि",
    # Jharkhand Police "सेवा निवेदन रसीद": अनुरोध का प्रकार - चरित्र प्रमाण पत्र का अनुरोध,
    # अनुरोध संख्या, आवेदन स्थिति Registered (Jaynarayn Prasad Yadav 1A850583)
    r"सेवा\s*निवेदन", r"निवेदन\s*रसीद", r"अनुरोध\s*(?:का\s*प्रकार|संख्या)", r"प्रमाण\s*पत्र\s*का\s*अनुरोध",
    r"रसीद", r"(?:status|स्थिति)\s*:?\s*registered\b", r"(?m)^\s*registered\s*$",
]
# Forms that are not a police verification at all (but mention one). A bank
# Due Diligence / KYC / "Engagement of CSP/Sub Agent" form carries a photo and
# a bank stamp that make it look like a police verification; these labels are
# specific to that form and do not appear on a real PVR or on the agreement.
NOT_A_PVR = [
    r"due\s+diligence\s+report", r"kyc\s+verification\s+engagement", r"format\s+for\s+due\s+diligence",
    r"engagement\s+of\s+csp", r"name\s+of\s+proposed\s+csp", r"national\s+bc\s+name",
    r"details\s+of\s+csp\s+applicant",
]
# The agreement's structure. Its clauses mention "police verification" (of the
# CSP's staff), and OCR often garbles the heading on stamp paper, so 3 or more
# of these mean AGREEMENT whatever else the text mentions.
AGREEMENT_MARKERS = [
    r"non\s*-?\s*judicial", r"e\s*-?\s*stamp", r"stamp\s+duty", r"on\s+this\s+day\s+of", r"effective\s+date",
    r"hereby\s+appoints", r"initials\s+of\s+(?:eko|csp)", r"relationship\s+definition", r"security\s+deposit",
    r"annexure\s*[123]", r"witness\s+whereof", r"customer\s+service\s+point", r"terms\s+of\s+their\s+relationship",
]
PVR_ISSUED = [
    r"(?:it\s+is|is\s+hereby|this\s+is\s+to)\s+certif", r"no\s+adverse", r"nothing\s+adverse",
    r"no\s+adverse\s+entry", r"has\s+been\s+issued", r"character\s+certificate\s+(?:grahak|has)",
    r"not\s+(?:been\s+)?found\s+involved", r"police\s+records?\s+(?:show|reveal)", r"valid\s+(?:only\s+)?for",
    r"प्रमाणित\s*किया\s*जाता", r"कोई\s*प्रतिकूल",
]
STRONG_IIBF = [
    r"indian\s+institute\s+of\s+banking", r"institute\s+of\s+banking\s*(?:&|and)\s*finance",
    r"\biibf\b", r"\bbc\s*/\s*bf\b", r"\bbcbf\b", r"business\s+correspondents?",
    r"certificate\s+examination\s+for\s+business\s+correspondents",
    r"certificate\s+examination", r"bc\s*[/&]\s*bf", r"banking\s*(?:&|and)\s*finance",
]

# IIBF papers that are not the certificate: the exam-fee "TAX INVOICE CUM
# RECEIPT" ("Conduction of Exam", "Invoice Number"), the admit letter, the
# registration acknowledgement. The certificate itself says the candidate passed.
IIBF_NOT_CERTIFICATE = [
    r"tax\s+invoice", r"invoice\s+n[uo]\w*", r"conduction\s+of\s+exa\w*", r"cum\s+receipt",
    r"admit\s+(?:letter|card)", r"hall\s+ticket", r"fee\s+receipt", r"gstin",
]
IIBF_ISSUED = [
    r"\bpassed\b", r"has\s+(?:successfully\s+)?(?:passed|completed)", r"this\s+is\s+to\s+certify",
    r"is\s+hereby\s+certif", r"certificate\s+(?:no|number)\b",
]


def _matches(patterns, text):
    return [p for p in patterns if re.search(p, text)]


def classify_allowlist_gate(text: str, filename: str = "", expected_type: Optional[str] = None) -> Tuple[bool, str, str, float]:
    """
    Is this one of the three permitted documents?
    Returns (is_allowed, document_type, reason, confidence).
    Permitted types are checked first so an agreement that mentions PAN or
    Aadhaar in its clauses is not rejected.
    """
    combined = f"{filename} {text}".lower()
    body = (text or "").lower()

    structure = _matches(AGREEMENT_MARKERS, body)
    # A bank Due Diligence / KYC / "Engagement of CSP/Sub Agent" form is never
    # one of the three documents, even though its photo and bank stamp make it
    # look like a police verification. Checked before the PVR phrases below so a
    # "Verification Details: police verification done" line can't rescue it.
    # Agreements (3+ structure markers) are decided on their own terms below.
    if _matches(NOT_A_PVR, body) and len(structure) < 3:
        return (False, "NOT_A_PVR", "This is a bank due-diligence / KYC / CSP-engagement "
                "form, not a police verification or character certificate.", 0.9)
    # An issued police certificate addressed "To, BANK BC CUSTOMER SERVICE POINT,
    # EKO BHARAT VENTURE" (Maharashtra PCC, Bhushan Nandre) names Eko and the
    # CSP but is not the agreement.
    if _matches(STRONG_PVR, body) and _matches(PVR_ISSUED, body) and len(structure) < 3 \
            and not re.search(r"service\s*point\s*agreement|csp\s+agreement|hereby\s+appoints|on\s+this\s+day\s+of", body) \
            and not (_matches(PVR_APPLICATION, body) and not _matches(PVR_ISSUED, body)):
        return True, "POLICE_VERIFICATION", "Matched POLICE_VERIFICATION phrases of an issued certificate", 0.9
    if len(structure) >= 3:
        return True, "AGREEMENT", f"Agreement structure: {len(structure)} markers", 0.9
    for doc_type, patterns in (("AGREEMENT", STRONG_AGREEMENT), ("POLICE_VERIFICATION", STRONG_PVR),
                               ("IIBF_CERTIFICATE", STRONG_IIBF)):
        hits = _matches(patterns, body)
        if hits and doc_type == "POLICE_VERIFICATION" and _matches(NOT_A_PVR, body):
            return (False, "NOT_A_PVR", "This is a bank due-diligence / KYC form, not a police verification "
                    "or character certificate.", 0.9)
        if hits and doc_type == "IIBF_CERTIFICATE" and len(_matches(IIBF_NOT_CERTIFICATE, body)) >= 2 \
                and not _matches(IIBF_ISSUED, body):
            return (False, "IIBF_RECEIPT_ONLY",
                    "This is an IIBF exam fee receipt / admit letter, not the IIBF certificate.", 0.9)
        if hits and doc_type == "POLICE_VERIFICATION" and _matches(PVR_APPLICATION, body) \
                and not _matches(PVR_ISSUED, body):
            return (False, "PVR_APPLICATION_ONLY",
                    "This is the application/receipt for a police verification or character certificate, "
                    "not the certificate itself.", 0.9)
        if hits:
            conf = 0.95 if len(hits) >= 2 else 0.9
            return True, doc_type, f"Matched {doc_type} phrases: {hits[:3]}", conf

    # Filename hints: useful for photos or scans OCR couldn't read cleanly.
    fn = (filename or "").lower()
    for doc_type, words in (("AGREEMENT", ("agreement", "agrmnt", "csp_agr", "magriment", "agrement")),
                            ("POLICE_VERIFICATION", ("pvr", "police", "character", "charitra", "verification")),
                            ("IIBF_CERTIFICATE", ("iibf", "bcbf", "bc_bf"))):
        if any(w in fn for w in words):
            # Check unauthorized before accepting filename match
            if not any(unauth in combined for unauth in UNAUTHORIZED_SIGNATURES) and not any(k in fn for k in ["pan", "aadhaar", "adhar", "passbook", "statement", "resume"]):
                if expected_type == doc_type or len(body.strip()) < 500 or not body.strip():
                    return True, doc_type, f"Filename suggests {doc_type}.", 0.75

    for unauth in UNAUTHORIZED_SIGNATURES:
        if unauth in combined:
            return False, "REJECTED_UNAUTHORIZED", f"Contains unauthorized document pattern: '{unauth}'", 0.99
    if any(k in fn for k in ["pan", "aadhaar", "adhar", "passbook", "statement", "resume"]):
        return False, "REJECTED_UNAUTHORIZED", f"Filename indicates unauthorized document: '{filename}'", 0.99

    # If the user uploaded to a specific expected section and it's not unauthorized, give benefit of the doubt
    if expected_type in ("AGREEMENT", "POLICE_VERIFICATION", "IIBF_CERTIFICATE"):
        return True, expected_type, f"Uploaded in {expected_type} section; wording needs manual review.", 0.6

    return False, "UNKNOWN", "Document did not match any permitted document types (Agreement, PVR, IIBF)", 0.0


def wrong_document_signal(text: str) -> Optional[Tuple[str, str]]:
    """A positive "this is a different document" signal, safe to run on OCR
    text OR on what the vision model read (its title / evidence). Returns
    (type, reason) when the text clearly belongs to another document, else
    None. Used so a form that only looks like a PVR (a photo and a bank stamp)
    is not accepted as one when OCR missed its printed heading and the vision
    model guessed a permitted type."""
    if _matches(NOT_A_PVR, (text or "").lower()):
        return ("NOT_A_PVR", "This is a bank due-diligence / KYC / CSP-engagement form, "
                "not a police verification or character certificate.")
    return None


def check_explicit_3year_clause(text: str) -> bool:
    """
    Deterministically determines if an agreement explicitly specifies 3-year validity.
    Examples:
    - "This agreement shall remain valid for 3 years"
    - "valid for a period of three (3) years"
    - "period of 3 years from the date"
    """
    text_clean = re.sub(r'\s+', ' ', text.lower())
    patterns = [
        r'valid\s+for\s+(?:a\s+period\s+of\s+)?(?:three|3)\s*(?:\([0-9]\)\s*)?years?',
        r'period\s+of\s+(?:three|3)\s*(?:\([0-9]\)\s*)?years?',
        r'validity\s*(?:is|shall\s+be|of)\s*(?:three|3)\s*(?:\([0-9]\)\s*)?years?',
        r'shall\s+remain\s+(?:in\s+force|valid)\s+for\s+(?:three|3)\s*years?',
        r'duration\s+of\s+(?:three|3)\s*years?'
    ]
    return any(re.search(pat, text_clean) for pat in patterns)


def benchmark_ocr_engines(pdf_bytes: bytes) -> Dict[str, Any]:
    """Runs a side-by-side comparison on an uploaded PDF for diagnostic evaluation."""
    results = {}

    # Engine 1: PyMuPDF Text Layer
    t0 = time.time()
    pymupdf_text = extract_pdf_pages_text(pdf_bytes)
    t1 = time.time()
    results["PyMuPDF"] = {
        "text_snippet": pymupdf_text[:300] if pymupdf_text else "[No selectable text]",
        "chars_extracted": len(pymupdf_text),
        "duration_ms": round((t1 - t0) * 1000, 2),
        "is_scanned": len(pymupdf_text) < 100
    }

    # Engine 2: Tesseract OCR (eng)
    t2 = time.time()
    tess_eng_text, _ = run_tesseract_ocr(pdf_bytes, lang="eng", max_pages=2)
    t3 = time.time()
    results["Tesseract_ENG"] = {
        "text_snippet": tess_eng_text[:300] if tess_eng_text else "[OCR produced no text]",
        "chars_extracted": len(tess_eng_text),
        "duration_ms": round((t3 - t2) * 1000, 2)
    }

    # Engine 3: Tesseract OCR (eng+hin)
    t4 = time.time()
    tess_hin_text, _ = run_tesseract_ocr(pdf_bytes, lang="eng+hin", max_pages=2)
    t5 = time.time()
    results["Tesseract_Bilingual"] = {
        "text_snippet": tess_hin_text[:300] if tess_hin_text else "[OCR produced no text]",
        "chars_extracted": len(tess_hin_text),
        "duration_ms": round((t5 - t4) * 1000, 2)
    }

    return results



# =============================================================================
# Page-level scanning: every page, photos too, with real blur and OCR
# confidence measurements. This is what the extractor uses; the helpers above
# are kept for the benchmark endpoint and older scripts.
# =============================================================================
from dataclasses import dataclass, field
from typing import Callable, List

from .config import OCR_MAX_PAGES, OCR_DPI, BLUR_THRESHOLD, MIN_IMAGE_SIDE_PX

MIN_PAGE_TEXT_LAYER = 200   # below this, a PDF page is treated as scanned
# A text layer shorter than this may be just a stamp or signature over an
# image (IIBF certificates), so the page image is OCR'd as well.
SHORT_TEXT_LAYER = 700
# Many CSP scans are PDFs whose text layer was made by the scanner's own
# OCR and is mostly garbage ("Character Certif icate", "On ths day of").
# A page with an image whose layer has fewer real words than this is
# treated as scanned: the agent reads the image itself. Clean PDFs score
# about 0.7-0.8; the bad scanner layers seen were 0.1-0.5.
TEXT_LAYER_MIN_QUALITY = 0.6


def text_layer_quality(text: str) -> float:
    """Share of tokens that look like real words or numbers (0-1)."""
    toks = re.findall(r"\S+", text or "")
    if not toks:
        return 0.0
    good = sum(1 for w in toks if re.fullmatch(
        r"[A-Za-z][a-z]{2,}[.,;:)]?|[A-Z]{3,}[.,;:)]?|[\u0900-\u097F]{2,}[।,]?|\d[\d/.\-:,]*", w))
    return good / len(toks)
MIN_READABLE_CHARS = 60
MIN_OCR_CONFIDENCE = 45.0   # mean Tesseract word confidence, 0-100


@dataclass
class PageScan:
    index: int
    text: str
    source: str                   # DIGITAL or OCR
    ocr_confidence: Optional[float] = None
    blur_score: Optional[float] = None
    width: int = 0
    height: int = 0
    image_png: Optional[bytes] = field(default=None, repr=False)

    @property
    def is_blurry(self) -> bool:
        return self.source == "OCR" and self.blur_score is not None and self.blur_score < BLUR_THRESHOLD

    @property
    def is_readable(self) -> bool:
        if len(self.text.strip()) < MIN_READABLE_CHARS:
            return False
        if self.source == "DIGITAL":
            return True
        return (self.ocr_confidence or 0) >= MIN_OCR_CONFIDENCE and not self.is_blurry


@dataclass
class DocumentScan:
    mime_type: Optional[str]
    pages: List[PageScan]
    page_count: int
    source_bytes: Optional[bytes] = field(default=None, repr=False)

    def page_image(self, index: int) -> Optional[bytes]:
        """The page as PNG/JPEG for the vision model (rendered only now)."""
        for p in self.pages:
            if p.index == index and p.image_png:
                return p.image_png
        return page_png(self.source_bytes, index) if self.source_bytes else None

    @property
    def text(self) -> str:
        return "\n".join(f"\n--- Page {p.index + 1} ---\n{p.text}" for p in self.pages).strip()

    @property
    def method(self) -> str:
        sources = {p.source for p in self.pages}
        if sources == {"DIGITAL"}:
            return "DIGITAL_PYMUPDF"
        if sources == {"OCR"}:
            return "BILINGUAL_TESSERACT_OCR"
        return "HYBRID_TEXT_LAYER_PLUS_OCR" if sources else "EMPTY"

    @property
    def readable_pages(self) -> int:
        return sum(1 for p in self.pages if p.is_readable)

    def readability(self) -> tuple[bool, str]:
        if not self.pages:
            return False, "No pages could be opened."
        if self.readable_pages == 0:
            if any(p.is_blurry for p in self.pages):
                return False, "Image is too blurry to read."
            return False, "No readable text found on any page."
        return True, f"{self.readable_pages}/{len(self.pages)} pages readable."


def detect_mime(data: bytes) -> Optional[str]:
    """File type from the bytes themselves, never from the filename or the
    client's Content-Type header."""
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def photo_problem(file_bytes: bytes) -> Optional[str]:
    """Quick check of a PHOTO before any OCR, so the CSP can retake it at
    once: "too_small", "too_dark", "washed_out" or "blurry" (clearly, not
    borderline: borderline photos still go through OCR). None for PDFs and
    usable photos. The same limits are checked in the portal page's browser
    code (app/web/portal.html) before uploading."""
    if detect_mime(file_bytes) not in ("image/jpeg", "image/png"):
        return None
    gray = _gray_from_png(file_bytes)
    if gray is None:
        return None
    h, w = gray.shape[:2]
    if min(h, w) < PHOTO_MIN_SIDE_PX:
        return "too_small"
    mean, std = float(gray.mean()), float(gray.std())
    if mean < PHOTO_MIN_BRIGHTNESS:
        return "too_dark"
    if mean > PHOTO_MAX_BRIGHTNESS and std < PHOTO_MIN_CONTRAST:
        return "washed_out"
    import cv2
    small = cv2.resize(gray, (1000, int(1000 * h / w))) if w > 1000 else gray
    if _blur_score(small) < PHOTO_MIN_SHARPNESS:
        return "blurry"
    return None


PHOTO_MIN_SIDE_PX = 500          # shorter side; smallest photo read correctly so far: 508 px (2026-10-01)
PHOTO_MIN_BRIGHTNESS = 55        # mean grey level 0-255
PHOTO_MAX_BRIGHTNESS = 235
PHOTO_MIN_CONTRAST = 20          # std of grey levels (blank / overexposed page)
PHOTO_MIN_SHARPNESS = 25         # Laplacian variance at 1000 px wide (BLUR_THRESHOLD is 60)


def _blur_score(gray) -> float:
    import cv2
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _prepare_for_ocr(gray):
    """Upscale small images, boost contrast and straighten slight skew."""
    import cv2
    import numpy as np

    h, w = gray.shape[:2]
    if max(h, w) < 1600:
        scale = 1600 / max(h, w)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)

    try:
        inv = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
        coords = np.column_stack(np.where(inv > 0))
        if len(coords) > 500:
            angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
            angle = angle - 90 if angle > 45 else angle
            if 0.5 < abs(angle) < 10:
                hh, ww = gray.shape[:2]
                m = cv2.getRotationMatrix2D((ww / 2, hh / 2), angle, 1.0)
                gray = cv2.warpAffine(gray, m, (ww, hh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    except Exception as e:  # deskew is best-effort
        logger.debug(f"deskew skipped: {e}")
    return gray


# ---------------------------------------------------------------- speed
# Tesseract runs as its own process, so plain threads give real parallelism.
# One shared limit covers pages AND attachments, so the CPU is never
# oversubscribed however the work is split.
import hashlib
import json
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import OCR_WORKERS, OCR_CACHE, OCR_SECOND_ENGINE, OCR_SECOND_ENGINE_BELOW

_TESS_SLOTS = threading.BoundedSemaphore(OCR_WORKERS)
if OCR_WORKERS > 1:
    # Several Tesseract runs share the CPU; one thread each is fastest.
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
# Seconds spent per stage in this process (read by scripts/benchmark_pipeline.py).
TIMINGS: Counter = Counter()
_timings_lock = threading.Lock()
# Pages 1-3 are read one at a time (the fields are usually there); the rest
# in parallel batches, stopping after the first batch that completes them.
SEQUENTIAL_PAGES = 3
# An English page read this well needs no Hindi pass.
ENGLISH_CONFIDENT = 75.0
ENGLISH_MAX_LOW_WORDS = 0.10
CACHE_VERSION = "ocr-v4"   # v3: garbage text layers of scanned PDFs are OCR'd again; v4: photos get the second engine
_cache_on = OCR_CACHE


def _timed(stage: str, t0: float) -> None:
    with _timings_lock:
        TIMINGS[stage] += time.perf_counter() - t0


def set_cache_enabled(on: bool) -> None:
    global _cache_on
    _cache_on = bool(on)


def _ocr_one(gray, lang: str) -> tuple[str, float, float]:
    """Text, mean word confidence, and the share of words read with low
    confidence (high when the page is in another script)."""
    import pytesseract

    t0 = time.perf_counter()
    with _TESS_SLOTS:
        data = pytesseract.image_to_data(gray, lang=lang, config="--psm 3", output_type=pytesseract.Output.DICT)
    _timed(f"ocr_{lang}", t0)
    confs = []
    lines: dict = {}
    for i, word in enumerate(data["text"]):
        word = (word or "").strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        confs.append(conf)
    text = "\n".join(" ".join(ws) for ws in lines.values())
    low = sum(1 for c in confs if c < 40) / len(confs) if confs else 1.0
    return text, (sum(confs) / len(confs) if confs else 0.0), low


_LANGS: Optional[list] = None


def _languages() -> list:
    global _LANGS
    if _LANGS is None:
        import pytesseract
        try:
            _LANGS = list(pytesseract.get_languages())
        except Exception:
            _LANGS = []
    return _LANGS


def english_is_enough(text: str, conf: float, low_share: float) -> bool:
    """A clean English page: confident words and hardly any garbage (Hindi
    read as English comes out as many low-confidence fragments)."""
    return (conf >= ENGLISH_CONFIDENT and low_share < ENGLISH_MAX_LOW_WORDS
            and len(re.findall(r"[A-Za-z]{3,}", text)) >= 20)


def _ocr_image(gray) -> tuple[str, float]:
    """English pass, then a Hindi pass only if the page isn't clearly
    English. Tesseract's combined "eng+hin" mode is ~15x slower than running
    the two models one after the other, so we run them separately and keep
    the Hindi text only when it is genuinely readable (a Hindi certificate),
    so garbage from reading an English page as Hindi can't inject false dates."""
    eng_text, eng_conf, eng_low = _ocr_one(gray, "eng")
    if "hin" not in _languages() or english_is_enough(eng_text, eng_conf, eng_low):
        return eng_text, eng_conf
    hin_text, hin_conf, _ = _ocr_one(gray, "hin")
    if hin_conf >= 60 or hin_conf > eng_conf - 10:
        return f"{eng_text}\n{hin_text}", max(eng_conf, hin_conf)
    return eng_text, eng_conf


_second = None
_second_lock = threading.Lock()


def _second_engine():
    """The RapidOCR engine, created once; None when off or not installed."""
    global _second
    if _second is None:
        if OCR_SECOND_ENGINE != "rapidocr":
            _second = False
        else:
            try:
                from rapidocr import RapidOCR
                _second = RapidOCR()
            except Exception as e:
                logger.info(f"second OCR engine not available: {e}")
                _second = False
    return _second or None


def _ocr_second(gray) -> Optional[tuple[str, float]]:
    """RapidOCR on the unprocessed page: (text, confidence 0-100)."""
    engine = _second_engine()
    if engine is None:
        return None
    t0 = time.perf_counter()
    try:
        with _second_lock:
            res = engine(gray)
    except Exception as e:
        logger.warning(f"second OCR engine failed: {e}")
        return None
    finally:
        _timed("ocr_second", t0)
    txts, scores = list(res.txts or []), list(res.scores or [])
    if not txts:
        return None
    return "\n".join(txts), 100.0 * sum(scores) / len(scores)


def _gray_from_png(png: bytes):
    import cv2
    import numpy as np
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)


def _render_gray(pdf_page, dpi: int):
    import numpy as np
    t0 = time.perf_counter()
    pix = pdf_page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False)
    gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].copy()
    _timed("render", t0)
    return gray


def _ocr_page(gray, layer: str) -> tuple[str, float, float, str]:
    """OCR one rendered page: (text, confidence, blur, source). A garbage
    text layer (scanner OCR) counts as no layer: it's appended last, never
    trusted."""
    if text_layer_quality(layer) < TEXT_LAYER_MIN_QUALITY and len(layer.strip()) >= MIN_PAGE_TEXT_LAYER:
        layer_trusted, short_layer = False, ""
    else:
        layer_trusted, short_layer = len(layer.strip()) >= MIN_PAGE_TEXT_LAYER, layer
    t0 = time.perf_counter()
    blur = _blur_score(gray)
    prepared = _prepare_for_ocr(gray)
    _timed("prepare", t0)
    text, conf = _ocr_image(prepared)
    if conf < OCR_SECOND_ENGINE_BELOW and not layer_trusted:
        second = _ocr_second(gray)
        if second is not None:
            # Keep both readings, the more confident one first (the rules
            # take the first match): each engine catches what the other misses.
            s_text, s_conf = second
            text = f"{s_text}\n{text}" if s_conf > conf else f"{text}\n{s_text}"
            conf = max(conf, s_conf)
    # Keep any small text layer too (e.g. the IIBF digital signature); a
    # garbage scanner layer is dropped (its stray "dates" would mislead).
    if short_layer.strip():
        text = f"{text}\n{short_layer}"
    source = "OCR"
    if layer_trusted:
        source, conf = "DIGITAL", max(conf, 90.0)  # the text layer alone is trustworthy
    return text, conf, blur, source


# ---------------------------------------------------------------- cache
def _cache_file(sha256: str) -> Path:
    from . import vault
    return vault.ROOT.parent / "ocr_cache" / sha256[:2] / f"{sha256}.json"


def _cache_key() -> str:
    second = f":{OCR_SECOND_ENGINE}" if _second_engine() is not None else ""
    return f"{CACHE_VERSION}:dpi{OCR_DPI}{second}"


def _cache_load(sha256: str) -> dict:
    if not _cache_on:
        return {}
    try:
        data = json.loads(_cache_file(sha256).read_text())
        return data.get("pages", {}) if data.get("key") == _cache_key() else {}
    except (OSError, ValueError):
        return {}


def _cache_save(sha256: str, pages: List["PageScan"]) -> None:
    if not _cache_on or not pages:
        return
    try:
        f = _cache_file(sha256)
        f.parent.mkdir(parents=True, exist_ok=True)
        old = _cache_load(sha256)
        old.update({str(p.index): {"text": p.text, "source": p.source, "conf": p.ocr_confidence,
                                   "blur": p.blur_score, "w": p.width, "h": p.height} for p in pages})
        tmp = f.with_suffix(".part")
        tmp.write_text(json.dumps({"key": _cache_key(), "pages": old}))
        tmp.replace(f)
    except OSError as e:
        logger.debug(f"ocr cache not written: {e}")


def _from_cache(idx: int, c: dict) -> "PageScan":
    return PageScan(idx, c["text"], c["source"], c.get("conf"), c.get("blur"), c.get("w", 0), c.get("h", 0))


# ---------------------------------------------------------------- scanning
def page_png(file_bytes: bytes, index: int, dpi: int = 150) -> Optional[bytes]:
    """One page as PNG, rendered only when the vision model needs it."""
    if detect_mime(file_bytes) != "application/pdf":
        return file_bytes
    try:
        with fitz.open(stream=file_bytes, filetype="pdf") as doc:
            return doc[index].get_pixmap(dpi=dpi).tobytes("png")
    except Exception as e:
        logger.warning(f"page render failed: {e}")
        return None


def _has_form_values(pdf_bytes: bytes) -> bool:
    try:
        return any(str(w.field_value or "").strip() for p in fitz.open(stream=pdf_bytes, filetype="pdf")
                   for w in (p.widgets() or []))
    except Exception:
        return False


def scan_document(file_bytes: bytes,
                  stop_when: Optional[Callable[[str], bool]] = None,
                  max_pages: int = OCR_MAX_PAGES) -> DocumentScan:
    """Read every page (up to max_pages) of a PDF or photo.

    PDF pages with a real text layer use it (and are never rendered); pages
    without one (scans, or IIBF certificates whose body is an image) are
    rendered in grayscale and OCR'd. `stop_when(text_so_far)` lets the caller
    stop early once the fields it needs are found. OCR results are cached by
    the file's SHA-256, so the same file is never OCR'd twice.
    """
    mime = detect_mime(file_bytes)
    if mime is None:
        return DocumentScan(None, [], 0)
    sha = hashlib.sha256(file_bytes).hexdigest()
    cached = _cache_load(sha)
    new_pages: List[PageScan] = []
    if cached and mime == "application/pdf" and _has_form_values(file_bytes):
        cached = {}             # read before form values were placed (page_text_layer): read again

    if mime.startswith("image/"):
        if "0" in cached:
            page = _from_cache(0, cached["0"])
        else:
            gray = _gray_from_png(file_bytes)  # imdecode reads JPEG too
            if gray is None:
                return DocumentScan(mime, [], 0, file_bytes)
            h, w = gray.shape[:2]
            # Same reading as a scanned PDF page, including the second engine,
            # which reads digits (dates) that Tesseract's Hindi model drops.
            text, conf, blur, _ = _ocr_page(gray, "")
            page = PageScan(0, text, "OCR", conf, blur, w, h)
            if max(h, w) < MIN_IMAGE_SIDE_PX:
                page.ocr_confidence = min(conf, MIN_OCR_CONFIDENCE - 1)  # too small to trust
            new_pages.append(page)
        page.image_png = file_bytes
        _cache_save(sha, new_pages)
        return DocumentScan(mime, [page], 1, file_bytes)

    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as e:
        logger.warning(f"PDF could not be opened: {e}")
        return DocumentScan(mime, [], 0, file_bytes)

    page_count = len(doc)
    last = min(page_count, max_pages)
    pages: List[PageScan] = []

    def prepare(idx: int):
        """Main thread (PyMuPDF isn't thread-safe): a finished PageScan, or
        the rendered image still to OCR."""
        if str(idx) in cached:
            return _from_cache(idx, cached[str(idx)]), None, None
        pdf_page = doc[idx]
        layer = page_text_layer(pdf_page)
        has_images = bool(pdf_page.get_images(full=False))
        w, h = int(pdf_page.rect.width * OCR_DPI / 72), int(pdf_page.rect.height * OCR_DPI / 72)
        poor_layer = has_images and text_layer_quality(layer) < TEXT_LAYER_MIN_QUALITY
        if not poor_layer and (len(layer.strip()) >= SHORT_TEXT_LAYER
                               or (len(layer.strip()) >= MIN_PAGE_TEXT_LAYER and not has_images)):
            ps = PageScan(idx, layer, "DIGITAL", None, None, w, h)
            new_pages.append(ps)
            return ps, None, None
        return None, _render_gray(pdf_page, OCR_DPI), layer

    def finish(idx: int, gray, layer: str) -> PageScan:
        text, conf, blur, source = _ocr_page(gray, layer)
        ps = PageScan(idx, text, source, conf, blur, gray.shape[1], gray.shape[0])
        new_pages.append(ps)
        return ps

    def stop() -> bool:
        if stop_when is None:
            return False
        try:
            return bool(stop_when("\n".join(p.text for p in pages)))
        except Exception:
            return False

    try:
        idx = 0
        while idx < min(last, SEQUENTIAL_PAGES):
            ps, gray, layer = prepare(idx)
            pages.append(ps if ps is not None else finish(idx, gray, layer))
            idx += 1
            if stop():
                return DocumentScan(mime, pages, page_count, file_bytes)
        with ThreadPoolExecutor(max_workers=OCR_WORKERS) as pool:
            while idx < last:
                batch = list(range(idx, min(last, idx + OCR_WORKERS)))
                prepared = [(i, *prepare(i)) for i in batch]
                futures = {i: pool.submit(finish, i, gray, layer) for i, ps, gray, layer in prepared if ps is None}
                for i, ps, _, _ in prepared:
                    pages.append(ps if ps is not None else futures[i].result())
                idx = batch[-1] + 1
                if stop():
                    break
    finally:
        doc.close()
        _cache_save(sha, new_pages)
    return DocumentScan(mime, pages, page_count, file_bytes)


# ------------------------------------------------------- focused re-read
# When the normal read leaves the issue date or the validity unknown (a stamp
# over the line, a faint handwritten date), the lines around the words that
# matter are cut out, enlarged and read again three ways: as they are, with
# coloured stamp ink whitened, and high-contrast; by Tesseract and RapidOCR.
# Blue-pen handwriting is coloured too, so the as-is version is always kept.
FOCUS_ANCHORS = {
    "AGREEMENT": r"valid|period|commenc|ending|end\s*(?:and|&)?\s*close|expir|effective|th[il1]s\s+d[aeo][yv]|\bterm\b",
    "POLICE_VERIFICATION": r"valid|issue|dated?\b|month|year|वैध|तिथि|माह|महीन|दिनांक|निर्गत|जारी",
    "IIBF_CERTIFICATE": r"dated?\b|passed|examination|certif",
}
FOCUS_MAX_PAGES = 4
FOCUS_MAX_BANDS = 6
FOCUS_VERSION = "focus-v1"


def _stamp_free_gray(bgr):
    """Grey page with strongly coloured ink (stamps, seals) turned white."""
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = (hsv[:, :, 1] > 90) & (hsv[:, :, 2] > 60)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    out = gray.copy()
    out[mask] = 255
    return out


def _ocr_lines(gray, lang: str) -> list[tuple[str, int, int]]:
    """Each OCR line with its top and bottom pixel rows."""
    import pytesseract
    with _TESS_SLOTS:
        data = pytesseract.image_to_data(gray, lang=lang, config="--psm 3", output_type=pytesseract.Output.DICT)
    lines: dict = {}
    for i, word in enumerate(data["text"]):
        if not (word or "").strip() or float(data["conf"][i]) < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        t, b = data["top"][i], data["top"][i] + data["height"][i]
        words, top, bottom = lines.get(key, ([], t, b))
        lines[key] = (words + [word], min(top, t), max(bottom, b))
    return [(" ".join(w), t, b) for w, t, b in lines.values()]


def _ocr_psm6(gray, lang: str) -> str:
    import pytesseract
    with _TESS_SLOTS:
        return pytesseract.image_to_string(gray, lang=lang, config="--psm 6")


def _focus_bands(scan: "DocumentScan", doc_type: str, up: float = 1.5, down: float = 3.0, limit: int = FOCUS_MAX_BANDS):
    """(page index, colour band, grey band, stamp-free band, hindi) around
    each line holding one of the words that matter, at most `limit`."""
    import cv2
    import numpy as np
    # A line with a date counts too: the stamp may have destroyed the word next to it.
    pat = re.compile(FOCUS_ANCHORS.get(doc_type, FOCUS_ANCHORS["AGREEMENT"]) + r"|\d{1,2}\s?[./-]\s?\d{1,2}\s?[./-]\s?\d{2,4}"
                     r"|\d{1,2}\S{0,3}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)
    langs = ["eng"] + (["hin"] if doc_type == "POLICE_VERIFICATION" and "hin" in _languages() else [])
    found = 0
    for p in scan.pages[:FOCUS_MAX_PAGES]:
        if p.source == "DIGITAL":
            continue
        png = page_png(scan.source_bytes, p.index, dpi=OCR_DPI) if scan.source_bytes else p.image_png
        bgr = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR) if png else None
        if bgr is None:
            continue
        h, w = bgr.shape[:2]
        if max(h, w) < 2000:
            s = 2000 / max(h, w)
            bgr = cv2.resize(bgr, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
            h, w = bgr.shape[:2]
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        clean = _stamp_free_gray(bgr)
        taken: list[tuple[int, int]] = []
        # Key words are looked for on both versions: whitening a stamp can
        # also cut letters where it crosses them.
        for lang, img in [(l, x) for l in langs for x in (clean, gray)]:
            for text, top, bottom in _ocr_lines(img, lang):
                if not pat.search(text):
                    continue
                lh = max(bottom - top, 12)
                y0, y1 = max(0, int(top - up * lh)), min(h, int(bottom + down * lh))
                if any(a <= (y0 + y1) / 2 <= b for a, b in taken):
                    continue
                taken.append((y0, y1))
                yield p.index, bgr[y0:y1], gray[y0:y1], clean[y0:y1], lang == "hin"
                found += 1
                if found >= limit:
                    return


def _focus_cache(sha: str, doc_type: str, value: Optional[str] = None) -> Optional[str]:
    if not _cache_on:
        return None
    f = _cache_file(sha).with_suffix(f".{doc_type}.focus.json")
    try:
        if value is None:
            data = json.loads(f.read_text())
            return data["text"] if data.get("key") == f"{FOCUS_VERSION}:{_cache_key()}" else None
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"key": f"{FOCUS_VERSION}:{_cache_key()}", "text": value}))
    except (OSError, ValueError, KeyError):
        return None
    return value


def focused_reread(scan: "DocumentScan", doc_type: str) -> str:
    """Text read again from the regions around the words that matter (see
    above), or "" when there is nothing to re-read. Cached per file."""
    if not scan.source_bytes and not any(p.image_png for p in scan.pages):
        return ""
    sha = hashlib.sha256(scan.source_bytes).hexdigest() if scan.source_bytes else None
    if sha:
        hit = _focus_cache(sha, doc_type)
        if hit is not None:
            return hit
    import cv2
    t0 = time.perf_counter()
    parts = []
    try:
        for _, bgr, gray, clean, hindi in _focus_bands(scan, doc_type):
            big = [cv2.resize(x, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC) for x in (gray, clean)]
            adaptive = cv2.adaptiveThreshold(big[1], 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15)
            texts = [_ocr_psm6(x, "hin" if hindi else "eng") for x in (*big, adaptive)]
            second = _ocr_second(big[0])
            if second:
                texts.append(second[0])
            parts.append("\n".join(t.strip() for t in texts if t and t.strip()))
    except Exception as e:                       # best effort: the normal read stands
        logger.warning(f"focused re-read failed: {e}")
    finally:
        _timed("focused_reread", t0)
    text = "\n".join(parts)
    if sha:
        _focus_cache(sha, doc_type, text)
    return text


SECOND_VERSION = "second-v1"


def second_engine_pages(scan: "DocumentScan", max_pages: int = FOCUS_MAX_PAGES) -> str:
    """The second engine (RapidOCR) on the first scanned pages, whole, or ""
    when it is off. For a key line Tesseract left out altogether (a stamp
    beside it, a grey lined background): with no line to anchor on, the
    focused re-read finds nothing to re-read (Devendra Kumar Daulat 1A850456:
    "On this day of, 30th December 2023 to 29th December 2026" lost by
    Tesseract, read by RapidOCR). Cached per file."""
    if _second_engine() is None:
        return ""
    sha = hashlib.sha256(scan.source_bytes).hexdigest() if scan.source_bytes else None
    f = _cache_file(sha).with_suffix(".second.json") if sha and _cache_on else None
    key = f"{SECOND_VERSION}:{_cache_key()}"
    if f is not None:
        try:
            data = json.loads(f.read_text())
            if data.get("key") == key:
                return data["text"]
        except (OSError, ValueError, KeyError):
            pass
    t0 = time.perf_counter()
    parts = []
    try:
        for p in [p for p in scan.pages if p.source == "OCR"][:max_pages]:
            png = page_png(scan.source_bytes, p.index, dpi=OCR_DPI) if scan.source_bytes else p.image_png
            gray = _gray_from_png(png) if png else None
            if gray is None:
                continue
            got = _ocr_second(gray)
            if got:
                parts.append(f"--- Page {p.index + 1} ---\n{got[0]}")
    except Exception as e:                       # best effort: the normal read stands
        logger.warning(f"second engine pages failed: {e}")
    finally:
        _timed("second_engine_pages", t0)
    text = "\n".join(parts)
    if f is not None:
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"key": key, "text": text}))
        except OSError:
            pass
    return text


def focus_image(scan: "DocumentScan", doc_type: str) -> Optional[bytes]:
    """The region around the first line that matters, a little larger, as
    JPEG: what the review helper shows the AI model (smaller than a page)."""
    import cv2
    for _, bgr, _, _, _ in _focus_bands(scan, doc_type, up=4, down=10, limit=1):
        ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return buf.tobytes() if ok else None
    return None
