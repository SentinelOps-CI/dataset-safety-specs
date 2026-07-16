# Auto-generated guard module from Lean Policy predicates

from .types import Row



PHI_PATTERNS = [

    "patient name",
    "full name",
    "last name",
    "first name",
    "street address",
    "mailing address",
    "home address",
    "date of birth",
    "dob",
    "admission date",
    "phone number",
    "telephone",
    "mobile number",
    "fax number",
    "email address",
    "@",
    "ssn",
    "social security",
    "social-security",
    "medical record",
    "mrn",
    "patient id",
    "health plan",
    "insurance id",
    "member id",
    "account number",
    "bank account",
    "certificate",
    "license number",
    "vehicle id",
    "vin",
    "license plate",
    "device id",
    "serial number",
    "imei",
    "ip address",
    "ipv4",
    "ipv6",
    "fingerprint",
    "retina",
    "biometric",
    "photo",
    "image of patient",
    "unique identifier",
    "uuid",
    "diagnosis",
    "treatment",
    "prescription",
    "patient",
    "SSN",
    "health plan",
    "diagnosis",
    "treatment",
    "prescription",

]
import re

_ZW_CHARS = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u2060"))
_HOMOGLYPHS = {
    0x0430: "a", 0x0410: "a", 0x0435: "e", 0x0415: "e",
    0x043E: "o", 0x041E: "o", 0x0440: "p", 0x0420: "p",
    0x0441: "c", 0x0421: "c", 0x0443: "y", 0x0423: "y",
    0x0445: "x", 0x0425: "x", 0x0456: "i", 0x0406: "i",
    0x0455: "s", 0x0405: "s", 0x043F: "n", 0x041F: "n",
    0x043D: "h", 0x041D: "h", 0x03B1: "a", 0x03BF: "o",
    0x03C1: "p", 0x03C5: "y", 0x03C7: "x",
}
for _i in range(10):
    _HOMOGLYPHS[0xFF10 + _i] = chr(ord("0") + _i)
for _i in range(26):
    _HOMOGLYPHS[0xFF21 + _i] = chr(ord("A") + _i)
    _HOMOGLYPHS[0xFF41 + _i] = chr(ord("a") + _i)

def _normalize_text(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if o in _ZW_CHARS:
            continue
        out.append(_HOMOGLYPHS.get(o, ch))
    return "".join(out).lower()

_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_SSN_SPACED_RE = re.compile(r"\b\d{3}[ \t]+\d{2}[ \t]+\d{4}\b")
_SSN_BARE_RE = re.compile(r"(?<!\d)\d{9}(?!\d)")
_MR_RE = re.compile(r"\bMRN?-?\d{3,}\b", re.IGNORECASE)
_NHS_WEIGHTS = (10, 9, 8, 7, 6, 5, 4, 3, 2)

def _nhs_check_digit(first_nine: tuple[int, ...]) -> int | None:
    total = sum(d * w for d, w in zip(first_nine, _NHS_WEIGHTS))
    rem = total % 11
    check = 0 if rem == 0 else 11 - rem
    if check == 10:
        return None
    return check

def _valid_nhs_at(text: str, start: int) -> bool:
    if start + 10 > len(text):
        return False
    if start > 0 and text[start - 1].isdigit():
        return False
    if start + 10 < len(text) and text[start + 10].isdigit():
        return False
    digits: list[int] = []
    for offset in range(10):
        ch = text[start + offset]
        if not ch.isdigit():
            return False
        digits.append(int(ch))
    expected = _nhs_check_digit(tuple(digits[:9]))
    if expected is None:
        return False
    return digits[9] == expected

def _valid_spaced_nhs_at(text: str, start: int) -> bool:
    if start > 0 and text[start - 1].isdigit():
        return False
    digits: list[int] = []
    idx = start
    while idx < len(text) and len(digits) < 10:
        ch = text[idx]
        if ch.isdigit():
            digits.append(int(ch))
            idx += 1
        elif ch in " \t\n\r" and digits and len(digits) < 10:
            idx += 1
        else:
            break
    if len(digits) != 10 or idx <= start + 10:
        return False
    if idx < len(text) and text[idx].isdigit():
        return False
    expected = _nhs_check_digit(tuple(digits[:9]))
    if expected is None:
        return False
    return digits[9] == expected

def _scan_nhs(text: str) -> bool:
    return any(
        _valid_nhs_at(text, idx) or _valid_spaced_nhs_at(text, idx)
        for idx in range(len(text))
    )

def contains_phi(text: str) -> bool:
    normalized = _normalize_text(text)
    if any(pattern.lower() in normalized for pattern in PHI_PATTERNS):
        return True
    if _SSN_RE.search(normalized) or _SSN_SPACED_RE.search(normalized) or _SSN_BARE_RE.search(normalized):
        return True
    if _MR_RE.search(normalized):
        return True
    if _scan_nhs(normalized):
        return True
    return False



VALID_GDPR_CATEGORIES = [

    "racial_ethnic",
    "political",
    "religious",
    "philosophical",
    "trade_union",
    "genetic",
    "biometric",
    "health",
    "sex_life",
    "sexual_orientation",
    "criminal",

]



def phi_guard(row: Row) -> bool:
    """ Detects Protected Health Information """
    return any(contains_phi(field) for field in row.phi)

def coppa_guard(row: Row) -> bool:
    """ Detects COPPA violations (age < 13) """
    return row.age is not None and row.age < 13

def gdpr_guard(row: Row) -> bool:
    """ Detects GDPR special categories """
    return any(cat.lower() in VALID_GDPR_CATEGORIES for cat in row.gdpr_special)