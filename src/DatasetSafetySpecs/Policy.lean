/-
# Data Policy Filters Module

Executable policy predicates for PHI, COPPA, and GDPR-style checks, extracted to runtime guards.
Implements DSS-2: Policy Filter Pack.
-/

namespace Policy

/-- Row record with tagged fields -/
structure Row where
  phi : List String
  age : Option Nat
  gdpr_special : List String
  custom_fields : List (String × String)

/-- PHI identifiers as per 45 CFR §164.514 -/
inductive PHIIdentifier where
  | name | address | date | phone | fax | email | ssn | medical_record
  | health_plan | account_number | certificate | vehicle_id | device_id
  | ip_address | biometric | photo | other_id | characteristic

def phiIdentifierPatterns : PHIIdentifier → List String
  | .name => ["patient name", "full name", "last name", "first name"]
  | .address => ["street address", "mailing address", "home address"]
  | .date => ["date of birth", "dob", "admission date"]
  | .phone => ["phone number", "telephone", "mobile number"]
  | .fax => ["fax number"]
  | .email => ["email address", "@"]
  | .ssn => ["ssn", "social security", "social-security"]
  | .medical_record => ["medical record", "mrn", "patient id"]
  | .health_plan => ["health plan", "insurance id", "member id"]
  | .account_number => ["account number", "bank account"]
  | .certificate => ["certificate", "license number"]
  | .vehicle_id => ["vehicle id", "vin", "license plate"]
  | .device_id => ["device id", "serial number", "imei"]
  | .ip_address => ["ip address", "ipv4", "ipv6"]
  | .biometric => ["fingerprint", "retina", "biometric"]
  | .photo => ["photo", "image of patient"]
  | .other_id => ["unique identifier", "uuid"]
  | .characteristic => ["diagnosis", "treatment", "prescription", "patient"]

def all_phi_identifiers : List PHIIdentifier :=
  [.name, .address, .date, .phone, .fax, .email, .ssn, .medical_record,
   .health_plan, .account_number, .certificate, .vehicle_id, .device_id,
   .ip_address, .biometric, .photo, .other_id, .characteristic]

def phi_patterns : List String :=
  let enumPatterns := (all_phi_identifiers.map phiIdentifierPatterns).join
  enumPatterns ++ ["SSN", "health plan", "diagnosis", "treatment", "prescription"]

/-- Zero-width / format chars stripped before keyword and structured scans.
    Covers ZWSP, ZWNJ, ZWJ, BOM/ZWNBSP, word joiner. -/
def is_zero_width_char (c : Char) : Bool :=
  let n := c.toNat
  n == 0x200B || n == 0x200C || n == 0x200D || n == 0xFEFF || n == 0x2060

/-- Finite high-risk homoglyph map → ASCII. Not full NFKC; intentional non-goal. -/
def fold_homoglyph_char (c : Char) : Char :=
  let n := c.toNat
  -- Cyrillic lookalikes
  if n == 0x0430 || n == 0x0410 then 'a'  -- а А
  else if n == 0x0435 || n == 0x0415 then 'e'  -- е Е
  else if n == 0x043E || n == 0x041E then 'o'  -- о О
  else if n == 0x0440 || n == 0x0420 then 'p'  -- р Р
  else if n == 0x0441 || n == 0x0421 then 'c'  -- с С
  else if n == 0x0443 || n == 0x0423 then 'y'  -- у У
  else if n == 0x0445 || n == 0x0425 then 'x'  -- х Х
  else if n == 0x0456 || n == 0x0406 then 'i'  -- і І
  else if n == 0x0455 || n == 0x0405 then 's'  -- ѕ Ѕ
  else if n == 0x043F || n == 0x041F then 'n'  -- п П (n-lookalike in "ssn" attacks)
  else if n == 0x043D || n == 0x041D then 'h'  -- н Н
  -- Greek lookalikes used in keyword obfuscation
  else if n == 0x03B1 then 'a'  -- α
  else if n == 0x03BF then 'o'  -- ο
  else if n == 0x03C1 then 'p'  -- ρ
  else if n == 0x03C5 then 'y'  -- υ
  else if n == 0x03C7 then 'x'  -- χ
  -- Fullwidth digits ０-９
  else if n >= 0xFF10 && n <= 0xFF19 then Char.ofNat (n - 0xFF10 + '0'.toNat)
  -- Fullwidth Latin A-Z / a-z
  else if n >= 0xFF21 && n <= 0xFF3A then Char.ofNat (n - 0xFF21 + 'A'.toNat)
  else if n >= 0xFF41 && n <= 0xFF5A then Char.ofNat (n - 0xFF41 + 'a'.toNat)
  else c

def normalize_text (text : String) : String :=
  let cleaned := text.data.filterMap fun c =>
    if is_zero_width_char c then none else some (fold_homoglyph_char c)
  String.mk cleaned |>.toLower

def stringContains (haystack needle : String) : Bool :=
  (haystack.splitOn needle).length > 1

def charAt? (text : String) (i : Nat) : Option Char :=
  text.data[i]?

def is_digit_char (c : Char) : Bool := c.isDigit

def is_space_sep (c : Char) : Bool :=
  c == ' ' || c == '\t' || c == '\n' || c == '\r'

/-- Contiguous hyphenated SSN: ddd-dd-dddd -/
def matches_ssn_at (text : String) (i : Nat) : Bool :=
  match charAt? text i, charAt? text (i + 1), charAt? text (i + 2),
    charAt? text (i + 3), charAt? text (i + 4), charAt? text (i + 5),
    charAt? text (i + 6), charAt? text (i + 7), charAt? text (i + 8),
    charAt? text (i + 9), charAt? text (i + 10) with
  | some d1, some d2, some d3, some h1, some d4, some d5,
    some h2, some d6, some d7, some d8, some d9 =>
    d1.isDigit && d2.isDigit && d3.isDigit &&
    h1 = '-' &&
    d4.isDigit && d5.isDigit &&
    h2 = '-' &&
    d6.isDigit && d7.isDigit && d8.isDigit && d9.isDigit
  | _, _, _, _, _, _, _, _, _, _, _ => false

/-- Spaced SSN groups: ddd␠dd␠dddd (spaces/tabs between groups). -/
partial def matches_spaced_ssn_at (text : String) (i : Nat) : Bool :=
  let rec takeDigits (idx need : Nat) : Option Nat :=
    let rec go (j rem : Nat) : Option Nat :=
      match rem with
      | 0 => some j
      | rem'+1 =>
        match charAt? text j with
        | some c => if c.isDigit then go (j + 1) rem' else none
        | none => none
    go idx need
  let rec skipSep (j : Nat) : Option Nat :=
    match charAt? text j with
    | some c => if is_space_sep c then skipSep (j + 1) else some j
    | none => none
  -- word-start: previous char must not be digit
  let startOk :=
    i = 0 || match charAt? text (i - 1) with
    | some c => !c.isDigit
    | none => true
  if !startOk then false
  else
    match takeDigits i 3 with
    | none => false
    | some j1 =>
      match skipSep j1 with
      | none => false
      | some j1' =>
        if j1' == j1 then false  -- require at least one separator
        else
          match takeDigits j1' 2 with
          | none => false
          | some j2 =>
            match skipSep j2 with
            | none => false
            | some j2' =>
              if j2' == j2 then false
              else
                match takeDigits j2' 4 with
                | none => false
                | some j3 =>
                  -- word-end: next must not be digit
                  match charAt? text j3 with
                  | some c => !c.isDigit
                  | none => true

/-- Bare 9-digit SSN (no hyphens). Reject if part of a longer digit run (NHS/tracking). -/
def matches_bare_ssn_at (text : String) (i : Nat) : Bool :=
  let startOk :=
    i = 0 || match charAt? text (i - 1) with
    | some c => !c.isDigit
    | none => true
  let endOk :=
    i + 9 ≥ text.length || match charAt? text (i + 9) with
    | some c => !c.isDigit
    | none => true
  if !(startOk && endOk) then false
  else
    let digits := (List.range 9).all fun k =>
      match charAt? text (i + k) with
      | some c => c.isDigit
      | none => false
    digits

partial def count_leading_digits (text : String) (start : Nat) : Nat :=
  let rec go (idx len : Nat) : Nat :=
    match charAt? text idx with
    | some c =>
      if c.isDigit then go (idx + 1) (len + 1) else len
    | none => len
  go start 0

partial def scan_ssn (text : String) (i : Nat := 0) : Bool :=
  if i ≥ text.length then
    false
  else if matches_ssn_at text i || matches_spaced_ssn_at text i || matches_bare_ssn_at text i then
    true
  else
    scan_ssn text (i + 1)

def matches_mr_at (text : String) (i : Nat) : Bool :=
  let slice := text.drop i |>.toLower
  if slice.startsWith "mrn" then
    let rest := text.drop (i + 3)
    match rest.data[0]? with
    | some '-' => count_leading_digits rest 1 ≥ 3
    | _ => count_leading_digits rest 0 ≥ 3
  else if slice.startsWith "mr" then
    count_leading_digits text (i + 2) ≥ 3
  else
    false

partial def scan_mr (text : String) (i : Nat := 0) : Bool :=
  if i ≥ text.length then
    false
  else if matches_mr_at text i then
    true
  else
    scan_mr text (i + 1)

def charToDigit (c : Char) : Option Nat :=
  if c.isDigit then some (c.toNat - '0'.toNat) else none

def digitAt? (text : String) (i : Nat) : Option Nat :=
  match charAt? text i with
  | some c => charToDigit c
  | none => none

def nhs_weights : List Nat := [10, 9, 8, 7, 6, 5, 4, 3, 2]

def nhs_weighted_sum (digits : List Nat) : Option Nat :=
  if digits.length ≠ 9 then
    none
  else
    some ((List.zip digits nhs_weights).foldl (fun acc (d, w) => acc + d * w) 0)

def nhs_check_digit (digits : List Nat) : Option Nat :=
  match nhs_weighted_sum digits with
  | none => none
  | some sum =>
    let rem := sum % 11
    let check := if rem = 0 then 0 else 11 - rem
    if check = 10 then none else some check

def nhs_digits_at (text : String) (i : Nat) : Option (List Nat) :=
  let digits := (List.range 10).map fun j => digitAt? text (i + j)
  if digits.any Option.isNone then none else some (digits.map Option.get!)

/-- Collect up to `need` digits starting at `i`, allowing space/tab separators between digits.
    Returns (digits, endIndex) where endIndex is one past the last consumed char. -/
partial def collect_digits_skip_sep (text : String) (i : Nat) (need : Nat) :
    Option (List Nat × Nat) :=
  let rec go (idx : Nat) (acc : List Nat) : Option (List Nat × Nat) :=
    if acc.length ≥ need then some (acc, idx)
    else
      match charAt? text idx with
      | none => none
      | some c =>
        if c.isDigit then
          match charToDigit c with
          | some d => go (idx + 1) (acc ++ [d])
          | none => none
        else if is_space_sep c && !acc.isEmpty && acc.length < need then
          go (idx + 1) acc
        else
          none
  go i []

def is_nhs_word_start (text : String) (i : Nat) : Bool :=
  i = 0 || match charAt? text (i - 1) with
  | some c => !c.isDigit
  | none => true

def is_nhs_word_end_at (text : String) (endIdx : Nat) : Bool :=
  endIdx ≥ text.length || match charAt? text endIdx with
  | some c => !c.isDigit
  | none => true

def is_nhs_word_end (text : String) (i : Nat) : Bool :=
  is_nhs_word_end_at text (i + 10)

def valid_nhs_number (digits : List Nat) : Bool :=
  -- NHS numbers are 10 digits: first 9 enter Mod-11; 10th is the check digit.
  if digits.length ≠ 10 then
    false
  else
    match nhs_check_digit (digits.take 9) with
    | none => false
    | some expected => digits.getD 9 0 = expected

def matches_nhs_at (text : String) (i : Nat) : Bool :=
  match nhs_digits_at text i with
  | none => false
  | some digits =>
    is_nhs_word_start text i &&
    is_nhs_word_end text i &&
    valid_nhs_number digits

/-- Spaced/obfuscated NHS: 10 digits with optional spaces (e.g. `401 023 2137`). -/
def matches_spaced_nhs_at (text : String) (i : Nat) : Bool :=
  if !is_nhs_word_start text i then false
  else
    match collect_digits_skip_sep text i 10 with
    | none => false
    | some (digits, endIdx) =>
      -- Require that we actually skipped a separator (otherwise contiguous scanner covers it)
      endIdx > i + 10 &&
      is_nhs_word_end_at text endIdx &&
      valid_nhs_number digits

partial def scan_nhs (text : String) (i : Nat := 0) : Bool :=
  if i ≥ text.length then
    false
  else if matches_nhs_at text i || matches_spaced_nhs_at text i then
    true
  else
    scan_nhs text (i + 1)

def nhs_test_vectors_pass : Bool :=
  valid_nhs_number [4, 0, 1, 0, 2, 3, 2, 1, 3, 7] &&
  valid_nhs_number [9, 9, 9, 9, 9, 9, 9, 9, 9, 9] &&
  !valid_nhs_number [1, 2, 3, 4, 5, 6, 7, 8, 9, 0]

def matches_structured_phi (text : String) : Bool :=
  scan_ssn text || scan_mr text || scan_nhs text

def matches_phi_substrings (normalized : String) : Bool :=
  phi_patterns.any fun pattern =>
    stringContains normalized (normalize_text pattern)

def contains_phi (text : String) : Bool :=
  let normalized := normalize_text text
  matches_phi_substrings normalized || matches_structured_phi normalized

/-- Gap-closure vectors: ZW strip, spaced SSN/NHS, bare 9-digit, homoglyph keyword. -/
def phi_adversarial_vectors_pass : Bool :=
  let zw := String.singleton (Char.ofNat 0x200B)
  contains_phi ("123-" ++ zw ++ "45-6789") &&
  contains_phi "123 45 6789" &&
  contains_phi "123456789" &&
  contains_phi "401 023 2137" &&
  contains_phi "ѕѕп: 123-45-6789" &&
  !contains_phi "1234567890" &&
  !contains_phi "12 345 6789"

def has_phi (row : Row) : Bool :=
  row.phi.any contains_phi

def is_minor (row : Row) : Bool :=
  match row.age with
  | none => false
  | some age => age < 13

inductive GDPRCategory where
  | racial_ethnic | political | religious | philosophical | trade_union
  | genetic | biometric | health | sex_life | sexual_orientation | criminal

def gdprCategoryToString : GDPRCategory → String
  | .racial_ethnic => "racial_ethnic"
  | .political => "political"
  | .religious => "religious"
  | .philosophical => "philosophical"
  | .trade_union => "trade_union"
  | .genetic => "genetic"
  | .biometric => "biometric"
  | .health => "health"
  | .sex_life => "sex_life"
  | .sexual_orientation => "sexual_orientation"
  | .criminal => "criminal"

def all_gdpr_categories : List GDPRCategory :=
  [.racial_ethnic, .political, .religious, .philosophical, .trade_union,
   .genetic, .biometric, .health, .sex_life, .sexual_orientation, .criminal]

def valid_gdpr_category_strings : List String :=
  all_gdpr_categories.map gdprCategoryToString

def is_valid_gdpr_category (s : String) : Bool :=
  valid_gdpr_category_strings.contains (normalize_text s)

def has_gdpr_special (row : Row) : Bool :=
  row.gdpr_special.any is_valid_gdpr_category

structure Filter where
  name : String
  phi_check : Bool
  coppa_check : Bool
  gdpr_check : Bool
  custom_rules : List (String → Bool)

def apply_filter (filter : Filter) (row : Row) : Bool :=
  let phi_ok := !filter.phi_check || !has_phi row
  let coppa_ok := !filter.coppa_check || !is_minor row
  let gdpr_ok := !filter.gdpr_check || !has_gdpr_special row
  let custom_ok := filter.custom_rules.all (fun rule => rule row.custom_fields.toString)
  phi_ok && coppa_ok && gdpr_ok && custom_ok

def filter_test_rows : List Row := [
  { phi := ["123-45-6789"], age := some 25, gdpr_special := [], custom_fields := [] },
  { phi := [], age := some 12, gdpr_special := [], custom_fields := [] },
  { phi := [], age := some 25, gdpr_special := ["health"], custom_fields := [] },
  { phi := [], age := some 25, gdpr_special := [], custom_fields := [] }
]

def verify_filter_semantics (filter : Filter) (row : Row) : Bool :=
  let result := apply_filter filter row
  let expected_phi := !filter.phi_check || !has_phi row
  let expected_coppa := !filter.coppa_check || !is_minor row
  let expected_gdpr := !filter.gdpr_check || !has_gdpr_special row
  result = (expected_phi && expected_coppa && expected_gdpr)

def verify_filter (filter : Filter) : Bool :=
  filter_test_rows.all (verify_filter_semantics filter)

def hipaa_phi_filter : Filter :=
  { name := "HIPAA PHI Filter", phi_check := true, coppa_check := false,
    gdpr_check := false, custom_rules := [] }

def coppa_minor_filter : Filter :=
  { name := "COPPA Minor Filter", phi_check := false, coppa_check := true,
    gdpr_check := false, custom_rules := [] }

def gdpr_special_filter : Filter :=
  { name := "GDPR Special Categories Filter", phi_check := false, coppa_check := false,
    gdpr_check := true, custom_rules := [] }

def compliance_filter : Filter :=
  { name := "Full Compliance Filter", phi_check := true, coppa_check := true,
    gdpr_check := true, custom_rules := [] }

/-- Property tests: toggling a check must change outcomes on violating rows. -/
def verify_filter_property_tests : Bool :=
  let phi_row : Row := { phi := ["123-45-6789"], age := some 25, gdpr_special := [], custom_fields := [] }
  let minor_row : Row := { phi := [], age := some 12, gdpr_special := [], custom_fields := [] }
  let gdpr_row : Row := { phi := [], age := some 25, gdpr_special := ["health"], custom_fields := [] }
  let clean_row : Row := { phi := [], age := some 25, gdpr_special := [], custom_fields := [] }
  let phi_off := { hipaa_phi_filter with phi_check := false }
  let coppa_off := { coppa_minor_filter with coppa_check := false }
  let gdpr_off := { gdpr_special_filter with gdpr_check := false }
  let phi_mutation :=
    !apply_filter hipaa_phi_filter phi_row &&
    apply_filter phi_off phi_row &&
    apply_filter hipaa_phi_filter clean_row
  let coppa_mutation :=
    !apply_filter coppa_minor_filter minor_row &&
    apply_filter coppa_off minor_row &&
    apply_filter coppa_minor_filter clean_row
  let gdpr_mutation :=
    !apply_filter gdpr_special_filter gdpr_row &&
    apply_filter gdpr_off gdpr_row &&
    apply_filter gdpr_special_filter clean_row
  phi_mutation && coppa_mutation && gdpr_mutation

def verify_all_filters : Bool :=
  ([hipaa_phi_filter, coppa_minor_filter, gdpr_special_filter, compliance_filter]
    |>.all verify_filter) &&
  verify_filter_property_tests &&
  nhs_test_vectors_pass &&
  phi_adversarial_vectors_pass

end Policy
