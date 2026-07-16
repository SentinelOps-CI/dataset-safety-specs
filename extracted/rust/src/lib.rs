// Auto-generated guard module from Lean Policy predicates

mod types;



pub use types::Row;



const PHI_PATTERNS: &[&str] = &[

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

    ];

use std::sync::OnceLock;

fn normalize_text(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    for ch in text.chars() {
        let n = ch as u32;
        if matches!(n, 0x200B | 0x200C | 0x200D | 0xFEFF | 0x2060) {
            continue;
        }
        let mapped = match n {
            0x0430 | 0x0410 => 'a',
            0x0435 | 0x0415 => 'e',
            0x043E | 0x041E => 'o',
            0x0440 | 0x0420 => 'p',
            0x0441 | 0x0421 => 'c',
            0x0443 | 0x0423 => 'y',
            0x0445 | 0x0425 => 'x',
            0x0456 | 0x0406 => 'i',
            0x0455 | 0x0405 => 's',
            0x043F | 0x041F => 'n',
            0x043D | 0x041D => 'h',
            0x03B1 => 'a',
            0x03BF => 'o',
            0x03C1 => 'p',
            0x03C5 => 'y',
            0x03C7 => 'x',
            n if (0xFF10..=0xFF19).contains(&n) => char::from_u32(n - 0xFF10 + ('0' as u32)).unwrap_or(ch),
            n if (0xFF21..=0xFF3A).contains(&n) => char::from_u32(n - 0xFF21 + ('A' as u32)).unwrap_or(ch),
            n if (0xFF41..=0xFF5A).contains(&n) => char::from_u32(n - 0xFF41 + ('a' as u32)).unwrap_or(ch),
            _ => ch,
        };
        out.push(mapped);
    }
    out.to_lowercase()
}

fn ssn_re() -> &'static regex::Regex {
    static RE: OnceLock<regex::Regex> = OnceLock::new();
    RE.get_or_init(|| regex::Regex::new(r"\b\d{3}-\d{2}-\d{4}\b").unwrap())
}
fn ssn_spaced_re() -> &'static regex::Regex {
    static RE: OnceLock<regex::Regex> = OnceLock::new();
    RE.get_or_init(|| regex::Regex::new(r"\b\d{3}[ \t]+\d{2}[ \t]+\d{4}\b").unwrap())
}
/// Bare 9-digit SSN without lookaround (regex crate lacks look-behind).
fn has_bare_ssn(text: &str) -> bool {
    let bytes = text.as_bytes();
    let mut i = 0usize;
    while i + 9 <= bytes.len() {
        let prev_ok = i == 0 || !bytes[i - 1].is_ascii_digit();
        let next_ok = i + 9 >= bytes.len() || !bytes[i + 9].is_ascii_digit();
        if prev_ok && next_ok && bytes[i..i + 9].iter().all(|b| b.is_ascii_digit()) {
            return true;
        }
        i += 1;
    }
    false
}
fn mr_re() -> &'static regex::Regex {
    static RE: OnceLock<regex::Regex> = OnceLock::new();
    RE.get_or_init(|| regex::Regex::new(r"(?i)\bMRN?-?\d{3,}\b").unwrap())
}

const NHS_WEIGHTS: [u32; 9] = [10, 9, 8, 7, 6, 5, 4, 3, 2];

fn nhs_check_digit(first_nine: &[u8; 9]) -> Option<u8> {
    let total: u32 = first_nine
        .iter()
        .zip(NHS_WEIGHTS.iter())
        .map(|(digit, weight)| u32::from(*digit) * *weight)
        .sum();
    let rem = total % 11;
    let check = if rem == 0 { 0 } else { 11 - rem };
    if check == 10 { None } else { Some(check as u8) }
}

fn valid_nhs_at(text: &str, start: usize) -> bool {
    let bytes = text.as_bytes();
    if start + 10 > bytes.len() {
        return false;
    }
    if start > 0 && bytes[start - 1].is_ascii_digit() {
        return false;
    }
    if start + 10 < bytes.len() && bytes[start + 10].is_ascii_digit() {
        return false;
    }
    let mut digits = [0u8; 10];
    for (offset, slot) in digits.iter_mut().enumerate() {
        let ch = bytes[start + offset];
        if !ch.is_ascii_digit() {
            return false;
        }
        *slot = ch - b'0';
    }
    match nhs_check_digit(&digits[..9].try_into().unwrap()) {
        Some(expected) => digits[9] == expected,
        None => false,
    }
}

fn valid_spaced_nhs_at(text: &str, start: usize) -> bool {
    let bytes = text.as_bytes();
    if start > 0 && bytes[start - 1].is_ascii_digit() {
        return false;
    }
    let mut digits = Vec::with_capacity(10);
    let mut idx = start;
    while idx < bytes.len() && digits.len() < 10 {
        let ch = bytes[idx];
        if ch.is_ascii_digit() {
            digits.push(ch - b'0');
            idx += 1;
        } else if matches!(ch, b' ' | b'\t' | b'\n' | b'\r') && !digits.is_empty() && digits.len() < 10 {
            idx += 1;
        } else {
            break;
        }
    }
    if digits.len() != 10 || idx <= start + 10 {
        return false;
    }
    if idx < bytes.len() && bytes[idx].is_ascii_digit() {
        return false;
    }
    let first_nine: [u8; 9] = digits[..9].try_into().unwrap();
    match nhs_check_digit(&first_nine) {
        Some(expected) => digits[9] == expected,
        None => false,
    }
}

fn scan_nhs(text: &str) -> bool {
    (0..text.len()).any(|idx| valid_nhs_at(text, idx) || valid_spaced_nhs_at(text, idx))
}

fn contains_phi(text: &str) -> bool {
    let normalized = normalize_text(text);
    if PHI_PATTERNS.iter().any(|pattern| normalized.contains(&pattern.to_lowercase())) {
        return true;
    }
    ssn_re().is_match(&normalized)
        || ssn_spaced_re().is_match(&normalized)
        || has_bare_ssn(&normalized)
        || mr_re().is_match(&normalized)
        || scan_nhs(&normalized)
}



const VALID_GDPR_CATEGORIES: &[&str] = &[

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

    ];



#[inline]
pub fn phi_guard(row: &Row) -> bool {
    row.phi.iter().any(|field| contains_phi(field))
}

#[inline]
pub fn coppa_guard(row: &Row) -> bool {
    row.age.map_or(false, |age| age < 13)
}

#[inline]
pub fn gdpr_guard(row: &Row) -> bool {
    row.gdpr_special.iter().any(|cat| VALID_GDPR_CATEGORIES.contains(&cat.to_lowercase().as_str()))
}



#[cfg(test)]

mod tests;