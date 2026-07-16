/-

# Guard Extractor Module



Auto-generation of Rust and Python guards from Lean predicates.

Implements DSS-5: ETL Guard Extractor.

-/



import DatasetSafetySpecs.Policy

import Mathlib.Data.List.Basic

import Mathlib.Data.String.Basic



open Policy



namespace Guard



/-- Intermediate representation mirroring Policy predicates -/

inductive PredicateKind where

  | containsPhi

  | hasPhi

  | isMinor

  | hasGdprSpecial

  deriving Repr, BEq



/-- Guard specification derived from a Policy predicate -/

structure GuardSpec where

  name : String

  kind : PredicateKind

  leanRef : String

  description : String

  deriving Repr



def joinComma (xs : List String) : String :=

  String.join (xs.intersperse ", ")



def joinNewlineIndent (lines : List String) (indent : String) : String :=
  String.join (lines.map (fun s => indent ++ s) |>.intersperse "\n")



def guardFnName (spec : GuardSpec) : String :=

  spec.name.toLower ++ "_guard"



/-- Evaluate a Policy predicate on a row (for conformance tests) -/

def evalPredicate (kind : PredicateKind) (row : Row) : Bool :=

  match kind with

  | .containsPhi => row.phi.any contains_phi

  | .hasPhi => has_phi row

  | .isMinor => is_minor row

  | .hasGdprSpecial => has_gdpr_special row



def evalContainsPhi (text : String) : Bool :=

  contains_phi text



def escapeForString (s : String) : String :=

  s.replace "\\" "\\\\" |>.replace "\"" "\\\""



def emit_python_phi_patterns : String :=

  let patternLines := phi_patterns.map (fun p => s!"    \"{escapeForString p}\",")

  s!"PHI_PATTERNS = [

{String.join (patternLines.intersperse "\n")}

]"



def emit_rust_phi_patterns : String :=

  let patternLines := phi_patterns.map (fun p => s!"        \"{escapeForString p}\",")

  s!"const PHI_PATTERNS: &[&str] = &[

{String.join (patternLines.intersperse "\n")}

    ];"



def emit_python_contains_phi : String :=
  emit_python_phi_patterns ++ "
import re

_ZW_CHARS = dict.fromkeys(map(ord, \"\\u200b\\u200c\\u200d\\ufeff\\u2060\"))
_HOMOGLYPHS = {
    0x0430: \"a\", 0x0410: \"a\", 0x0435: \"e\", 0x0415: \"e\",
    0x043E: \"o\", 0x041E: \"o\", 0x0440: \"p\", 0x0420: \"p\",
    0x0441: \"c\", 0x0421: \"c\", 0x0443: \"y\", 0x0423: \"y\",
    0x0445: \"x\", 0x0425: \"x\", 0x0456: \"i\", 0x0406: \"i\",
    0x0455: \"s\", 0x0405: \"s\", 0x043F: \"n\", 0x041F: \"n\",
    0x043D: \"h\", 0x041D: \"h\", 0x03B1: \"a\", 0x03BF: \"o\",
    0x03C1: \"p\", 0x03C5: \"y\", 0x03C7: \"x\",
}
for _i in range(10):
    _HOMOGLYPHS[0xFF10 + _i] = chr(ord(\"0\") + _i)
for _i in range(26):
    _HOMOGLYPHS[0xFF21 + _i] = chr(ord(\"A\") + _i)
    _HOMOGLYPHS[0xFF41 + _i] = chr(ord(\"a\") + _i)

def _normalize_text(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if o in _ZW_CHARS:
            continue
        out.append(_HOMOGLYPHS.get(o, ch))
    return \"\".join(out).lower()

_SSN_RE = re.compile(r\"\\b\\d{3}-\\d{2}-\\d{4}\\b\")
_SSN_SPACED_RE = re.compile(r\"\\b\\d{3}[ \\t]+\\d{2}[ \\t]+\\d{4}\\b\")
_SSN_BARE_RE = re.compile(r\"(?<!\\d)\\d{9}(?!\\d)\")
_MR_RE = re.compile(r\"\\bMRN?-?\\d{3,}\\b\", re.IGNORECASE)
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
        elif ch in \" \\t\\n\\r\" and digits and len(digits) < 10:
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
    return False"

def emit_rust_contains_phi : String :=
  emit_rust_phi_patterns ++ "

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
    RE.get_or_init(|| regex::Regex::new(r\"\\b\\d{3}-\\d{2}-\\d{4}\\b\").unwrap())
}
fn ssn_spaced_re() -> &'static regex::Regex {
    static RE: OnceLock<regex::Regex> = OnceLock::new();
    RE.get_or_init(|| regex::Regex::new(r\"\\b\\d{3}[ \\t]+\\d{2}[ \\t]+\\d{4}\\b\").unwrap())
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
    RE.get_or_init(|| regex::Regex::new(r\"(?i)\\bMRN?-?\\d{3,}\\b\").unwrap())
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
        } else if matches!(ch, b' ' | b'\\t' | b'\\n' | b'\\r') && !digits.is_empty() && digits.len() < 10 {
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
}"

def emit_python_gdpr_categories : String :=
  let cats := valid_gdpr_category_strings.map (fun c => s!"    \"{c}\",")

  s!"VALID_GDPR_CATEGORIES = [

{String.join (cats.intersperse "\n")}

]"



def emit_rust_gdpr_categories : String :=

  let cats := valid_gdpr_category_strings.map (fun c => s!"        \"{c}\",")

  s!"const VALID_GDPR_CATEGORIES: &[&str] = &[

{String.join (cats.intersperse "\n")}

    ];"



def emit_rust_body (kind : PredicateKind) : String :=

  match kind with

  | .containsPhi => "contains_phi(text)"

  | .hasPhi => "row.phi.iter().any(|field| contains_phi(field))"

  | .isMinor => "row.age.map_or(false, |age| age < 13)"

  | .hasGdprSpecial =>

    "row.gdpr_special.iter().any(|cat| VALID_GDPR_CATEGORIES.contains(&cat.to_lowercase().as_str()))"



def emit_python_body (kind : PredicateKind) : String :=

  match kind with

  | .containsPhi => "contains_phi(text)"

  | .hasPhi => "any(contains_phi(field) for field in row.phi)"

  | .isMinor => "row.age is not None and row.age < 13"

  | .hasGdprSpecial =>

    "any(cat.lower() in VALID_GDPR_CATEGORIES for cat in row.gdpr_special)"



def emit_rust_guard (spec : GuardSpec) : String :=
  "#[inline]\n" ++
  "pub fn " ++ guardFnName spec ++ "(row: &Row) -> bool {\n" ++
  "    " ++ emit_rust_body spec.kind ++ "\n" ++
  "}"

def emit_python_guard (spec : GuardSpec) : String :=
  "def " ++ guardFnName spec ++ "(row: Row) -> bool:\n" ++
  "    \"\"\" " ++ spec.description ++ " \"\"\"\n" ++
  "    return " ++ emit_python_body spec.kind



def phi_guard_spec : GuardSpec :=

  { name := "phi"

    kind := .hasPhi

    leanRef := "Policy.has_phi"

    description := "Detects Protected Health Information" }



def coppa_guard_spec : GuardSpec :=

  { name := "coppa"

    kind := .isMinor

    leanRef := "Policy.is_minor"

    description := "Detects COPPA violations (age < 13)" }



def gdpr_guard_spec : GuardSpec :=

  { name := "gdpr"

    kind := .hasGdprSpecial

    leanRef := "Policy.has_gdpr_special"

    description := "Detects GDPR special categories" }



def default_guard_specs : List GuardSpec :=

  [phi_guard_spec, coppa_guard_spec, gdpr_guard_spec]



def generate_rust_guards (specs : List GuardSpec) : String :=

  let guard_functions := specs.map emit_rust_guard

  String.join (guard_functions.intersperse "\n\n")



def generate_python_guards (specs : List GuardSpec) : String :=

  let guard_functions := specs.map emit_python_guard

  String.join (guard_functions.intersperse "\n\n")



def generate_rust_module (specs : List GuardSpec) : String :=

  let guards := generate_rust_guards specs

  s!"// Auto-generated guard module from Lean Policy predicates

mod types;



pub use types::Row;



{emit_rust_contains_phi}



{emit_rust_gdpr_categories}



{guards}



#[cfg(test)]

mod tests;"



def generate_python_core (specs : List GuardSpec) : String :=

  let guards := generate_python_guards specs

  s!"# Auto-generated guard module from Lean Policy predicates

from .types import Row



{emit_python_contains_phi}



{emit_python_gdpr_categories}



{guards}"



def generate_python_init (specs : List GuardSpec) : String :=

  let guardNames := specs.map (fun s => guardFnName s)

  let guardExports := joinComma guardNames

  let guardAllQuoted := joinComma (guardNames.map (fun n => s!"\"{n}\""))

  s!"\"\"\"Dataset Safety Guards - generated from Lean Policy predicates.\"\"\"



from .types import Row

from .core import contains_phi, {guardExports}

from .runtime import lean_guarded

from . import data_integration



safe_etl_transform = data_integration.safe_etl_transform_dataframe



__all__ = [

    \"Row\",

    \"contains_phi\",

    {guardAllQuoted},

    \"lean_guarded\",

    \"safe_etl_transform\",

    \"ProofHashMetadata\",

    \"save_with_proofhash\",

    \"load_with_proofhash\",

    \"dataframe_to_rows\",

    \"rows_to_dataframe\",

    \"safe_etl_transform_dataframe\",

    \"create_proofhash_metadata\",

    \"verify_proofhash_metadata\",

    \"verify_proofhash_against_dataframe\",

]



ProofHashMetadata = data_integration.ProofHashMetadata

save_with_proofhash = data_integration.save_with_proofhash

load_with_proofhash = data_integration.load_with_proofhash

dataframe_to_rows = data_integration.dataframe_to_rows

rows_to_dataframe = data_integration.rows_to_dataframe

safe_etl_transform_dataframe = data_integration.safe_etl_transform_dataframe

create_proofhash_metadata = data_integration.create_proofhash_metadata

verify_proofhash_metadata = data_integration.verify_proofhash_metadata

verify_proofhash_against_dataframe = data_integration.verify_proofhash_against_dataframe"



def generate_cargo_toml : String :=

  "[package]

name = \"ds-guard\"

version = \"0.1.0\"

edition = \"2021\"

description = \"Dataset safety guards generated from Lean predicates\"

license = \"MIT\"

authors = [\"Dataset Safety Specs\"]



[dependencies]

serde = { version = \"1.0\", features = [\"derive\"] }

serde_json = \"1.0\"

regex = \"1.10\"



[lib]

name = \"ds_guard\"

path = \"src/lib.rs\"



[[bin]]

name = \"ds_guard\"

path = \"src/main.rs\""



def generate_setup_py : String :=

  "from setuptools import setup, find_packages



setup(

    name=\"ds-guard\",

    version=\"0.1.0\",

    description=\"Dataset safety guards generated from Lean predicates\",

    author=\"Dataset Safety Specs\",

    license=\"MIT\",

    packages=find_packages(),

    python_requires=\">=3.9\",

    install_requires=[

        \"typing-extensions>=4.0\",

        \"pandas>=2.0.0\",

        \"pyarrow>=10.0.0\",

    ],

)"



structure GuardBundle where

  specs : List GuardSpec

  rust_module : String

  python_core : String

  python_init : String

  cargo_toml : String

  setup_py : String



def create_guard_bundle : GuardBundle :=

  let specs := default_guard_specs

  { specs := specs

    rust_module := generate_rust_module specs

    python_core := generate_python_core specs

    python_init := generate_python_init specs

    cargo_toml := generate_cargo_toml

    setup_py := generate_setup_py }



def extract_all_guards : GuardBundle :=

  create_guard_bundle



structure ConformanceFixture where

  label : String

  row : Row

  expectPhi : Bool

  expectCoppa : Bool

  expectGdpr : Bool



def conformance_fixtures : List ConformanceFixture := [

  { label := "phi_ssn"

    row := { phi := ["123-45-6789"], age := none, gdpr_special := [], custom_fields := [] }

    expectPhi := true, expectCoppa := false, expectGdpr := false },

  { label := "phi_ssn_labeled"

    row := { phi := ["SSN: 123-45-6789"], age := none, gdpr_special := [], custom_fields := [] }

    expectPhi := true, expectCoppa := false, expectGdpr := false },

  { label := "coppa_minor"

    row := { phi := [], age := some 12, gdpr_special := [], custom_fields := [] }

    expectPhi := false, expectCoppa := true, expectGdpr := false },

  { label := "gdpr_health"

    row := { phi := [], age := none, gdpr_special := ["health"], custom_fields := [] }

    expectPhi := false, expectCoppa := false, expectGdpr := true },

  { label := "clean_adult"

    row := { phi := [], age := some 25, gdpr_special := [], custom_fields := [] }

    expectPhi := false, expectCoppa := false, expectGdpr := false }

]



def verify_conformance : Bool :=

  conformance_fixtures.all fun fx =>

    evalPredicate .hasPhi fx.row == fx.expectPhi &&

    evalPredicate .isMinor fx.row == fx.expectCoppa &&

    evalPredicate .hasGdprSpecial fx.row == fx.expectGdpr



end Guard

