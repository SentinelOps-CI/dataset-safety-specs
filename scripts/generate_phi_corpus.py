#!/usr/bin/env python3
"""Generate tests/fixtures/phi_corpus.json with 200+ labeled PHI cases."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "extracted" / "python"))

from ds_guard.core import contains_phi  # noqa: E402

NHS_WEIGHTS = (10, 9, 8, 7, 6, 5, 4, 3, 2)


def nhs_check_digit(first_nine: tuple[int, ...]) -> int | None:
    total = sum(d * w for d, w in zip(first_nine, NHS_WEIGHTS))
    rem = total % 11
    check = 0 if rem == 0 else 11 - rem
    if check == 10:
        return None
    return check


def make_nhs(prefix: tuple[int, ...]) -> str:
    check = nhs_check_digit(prefix)
    if check is None:
        raise ValueError(f"invalid NHS prefix: {prefix}")
    return "".join(str(d) for d in prefix) + str(check)


def make_nhs_from_seed(seed: int) -> str:
    prefix = tuple(int(d) for d in f"{seed:09d}")
    return make_nhs(prefix)


def make_invalid_nhs(counter: int) -> str:
    seed = 200_000_000 + counter
    while seed < 400_000_000:
        try:
            valid = make_nhs_from_seed(seed)
        except ValueError:
            seed += 1
            continue
        for digit in range(10):
            candidate = valid[:-1] + str(digit)
            if not contains_phi(candidate):
                return candidate
        seed += 1
    raise ValueError(f"could not build invalid NHS case for counter {counter}")


def validate_section(cases: list[dict], expect_phi: bool, section: str) -> list[dict]:
    mismatches = [
        case
        for case in cases
        if contains_phi(case["text"]) != expect_phi
    ]
    if mismatches:
        sample = ", ".join(f"{c['label']}:{c['text']!r}" for c in mismatches[:5])
        raise SystemExit(
            f"{section} label/detector mismatch ({len(mismatches)} cases), e.g. {sample}"
        )
    return cases


def main() -> None:
    valid_nhs = []
    seed = 100_000_000
    while len(valid_nhs) < 5:
        try:
            valid_nhs.append(make_nhs_from_seed(seed))
        except ValueError:
            pass
        seed += 1

    positive = [
        {"text": "123-45-6789", "label": "ssn_raw"},
        {"text": "SSN: 123-45-6789", "label": "ssn_labeled"},
        {"text": "MR12345", "label": "medical_record"},
        {"text": "MRN-987654", "label": "mrn_dash"},
        {"text": "Patient diagnosis: diabetes", "label": "diagnosis"},
        {"text": "social security number on file", "label": "ssn_keyword"},
        {"text": "EMAIL ADDRESS: patient@example.com", "label": "email_casefold"},
        {"text": "date of birth 1980-01-01", "label": "dob_phrase"},
        {"text": "phone number 555-0100", "label": "phone_phrase"},
        {"text": "health plan member id 998877", "label": "health_plan"},
        {"text": "prescription for metformin", "label": "prescription"},
        {"text": "treatment plan updated", "label": "treatment"},
        {"text": "patient name John Doe", "label": "patient_name"},
        {"text": "full name: Jane Smith", "label": "full_name"},
        {"text": "home address 123 Main St", "label": "address"},
        {"text": "medical record number on chart", "label": "mr_keyword"},
        {"text": "insurance id ABC123", "label": "insurance"},
        {"text": "fingerprint scan required", "label": "biometric"},
        {"text": "ipv4 192.168.0.1 in note", "label": "ip_address"},
        {"text": "vin 1HGCM82633A004352", "label": "vehicle_id"},
    ]

    for idx, nhs in enumerate(valid_nhs):
        positive.append({"text": nhs, "label": f"nhs_valid_{idx}"})
        positive.append({"text": f"NHS number {nhs}", "label": f"nhs_prefixed_{idx}"})

    for i in range(60):
        positive.append({"text": f"MRN-{1000 + i}", "label": f"mrn_seq_{i}"})
    for i in range(40):
        positive.append(
            {
                "text": f"SSN: {100 + i:03d}-{20 + i:02d}-{1000 + i:04d}",
                "label": f"ssn_seq_{i}",
            }
        )
    for i in range(30):
        positive.append({"text": f"patient id PX-{5000 + i}", "label": f"patient_id_{i}"})
    for i in range(25):
        positive.append({"text": f"diagnosis code DX-{i}", "label": f"diagnosis_{i}"})

    negative = [
        {"text": "order-12345", "label": "order_id"},
        {"text": "age 25", "label": "demographic"},
        {"text": "no sensitive data here", "label": "clean"},
        {"text": "12345", "label": "short_number"},
        {"text": "invoice total $1234.56", "label": "currency"},
        {"text": "room 4010", "label": "room_number"},
        {"text": "batch id BATCH-2024-001", "label": "batch_id"},
        {"text": "timestamp 2024-07-15T12:00:00Z", "label": "timestamp"},
        {"text": "employee count 250", "label": "metric"},
        {"text": "score 98.6 percent", "label": "score"},
        {"text": "reference arxiv preprint", "label": "academic_ref"},
        {"text": "user company internal handle", "label": "internal_handle"},
        {"text": "public dataset description", "label": "generic_text"},
    ]

    for idx, bad in enumerate(["1234567890", "4010232138", "9999999998"]):
        negative.append({"text": bad, "label": f"invalid_nhs_static_{idx}"})

    for i in range(80):
        # 11+ digits: avoids bare-9 SSN and contiguous 10-digit NHS word matches
        negative.append(
            {"text": f"tracking-{10_000_000_000 + i}", "label": f"tracking_{i}"}
        )
    for i in range(40):
        negative.append({"text": f"order number {10000 + i}", "label": f"order_num_{i}"})
    for i in range(30):
        negative.append({"text": f"widget model W-{2000 + i}", "label": f"widget_{i}"})
    for i in range(25):
        negative.append({"text": make_invalid_nhs(i), "label": f"invalid_nhs_{i}"})

    obfuscated = [
        {"text": "S-S-N: 123-45-6789", "label": "ssn_obfuscated"},
        {"text": "mr4567", "label": "mr_compact"},
        {"text": "s s n 123-45-6789", "label": "ssn_spaced_keyword"},
        {"text": "SOCIAL-SECURITY 123-45-6789", "label": "ssn_hyphen_keyword"},
        {"text": "mrn:987654", "label": "mrn_colon"},
        {"text": "mr123456", "label": "mr_compact_long"},
        {"text": "NHS number 4010232137", "label": "nhs_obfuscated"},
        {"text": "date of birth recorded", "label": "dob_phrase_obf"},
        {"text": "Pt diagnosis hypertension", "label": "pt_slang"},
        {"text": "email address on file", "label": "email_variant"},
        # Adversarial / obfuscation cases still caught by current predicates
        {"text": "ssn\t123-45-6789", "label": "ssn_tab_sep"},
        {"text": "SSN=123-45-6789", "label": "ssn_equals"},
        {"text": "social security#123-45-6789", "label": "ssn_hash_sep"},
        {"text": "  987-65-4321  ", "label": "ssn_padded"},
        {"text": "note:987-65-4321.", "label": "ssn_punct_boundary"},
        {"text": "MRN987654321", "label": "mrn_no_sep"},
        {"text": "Mrn-42", "label": "mrn_mixed_case_short"},
        {"text": "mrn 555666", "label": "mrn_space"},
        {"text": "prefix4010232137suffix", "label": "nhs_embedded_no"},
        {"text": f"id={valid_nhs[0]}", "label": "nhs_assignment"},
        {"text": "DIAGNOSIS: asthma", "label": "diagnosis_upper"},
        {"text": "Rx prescription refill", "label": "rx_prescription"},
        {"text": "patient://chart", "label": "patient_uri_like"},
        {"text": "fingerprint=thumb", "label": "biometric_eq"},
        {"text": "ipv4=10.0.0.1", "label": "ipv4_eq"},
        # Gap-closure attacks (Policy normalize + spaced/bare scanners)
        {"text": "123-\u200b45-6789", "label": "ssn_zwsp"},
        {"text": "123\u200d45\u200d6789", "label": "ssn_zwj_digits"},
        {"text": "123 45 6789", "label": "ssn_spaced_groups"},
        {"text": "123456789", "label": "ssn_bare_nine"},
        {"text": "SSN 987654321", "label": "ssn_bare_labeled"},
        {"text": "401 023 2137", "label": "nhs_spaced_groups"},
        {"text": "401\u200b0232137", "label": "nhs_zwsp"},
        {"text": "ѕѕп: 123-45-6789", "label": "ssn_homoglyph_cyrillic"},
        {"text": "ＳＳＮ: 123-45-6789", "label": "ssn_fullwidth_keyword"},
    ]

    for i in range(35):
        obfuscated.append({"text": f"mrn-{7000 + i}", "label": f"mrn_obf_{i}"})
    for i in range(25):
        obfuscated.append(
            {
                "text": f"ssn# {300 + i:03d}-{40 + i:02d}-{2000 + i:04d}",
                "label": f"ssn_obf_{i}",
            }
        )
    for i in range(20):
        obfuscated.append(
            {
                "text": f"SSN::{400 + i:03d}-{10 + (i % 90):02d}-{3000 + i:04d}",
                "label": f"ssn_double_colon_{i}",
            }
        )
    for i in range(15):
        obfuscated.append({"text": f"MR{8000 + i}", "label": f"mr_compact_adv_{i}"})

    # False-positive traps (must stay negative): lookalike IDs without PHI patterns
    negative.extend(
        [
            {"text": "ISBN 978-0-123456-78-9", "label": "isbn_lookalike"},
            {"text": "SKU-9988776655-X", "label": "sku_hyphenated"},
            {"text": "build 1234567890", "label": "build_ten_digits"},
            {"text": "hex deadbeefcafe", "label": "hex_token"},
            {"text": "base64 SGVsbG8=", "label": "base64_hello"},
            {"text": "guid-like a1b2c3d4-e5f6", "label": "partial_uuid"},
            {"text": "hyphen digits wrong 12-345-6789", "label": "bad_ssn_shape"},
            {"text": "MR only two digits MR12", "label": "mr_too_short"},
            {"text": "social club membership", "label": "social_club"},
            {"text": "secure session token", "label": "secure_session"},
            {"text": "12 345 6789", "label": "spaced_wrong_ssn_groups"},
            {"text": "12345678", "label": "eight_digits_not_ssn"},
            {"text": "order-ref 1122334455", "label": "ten_digit_order_ref"},
        ]
    )

    corpus = {
        "description": (
            "PHI detection corpus for precision/recall regression "
            "(positive/negative/obfuscated). Covered: ZW/ZWJ strip, finite "
            "homoglyph fold, spaced SSN/NHS, bare 9-digit SSN. Still not claimed: "
            "spelled-out digits, full Unicode NFKC, NER, encrypted PHI — see "
            "docs/CAPABILITY_TEST_PLAN.md RISK-002."
        ),
        "positive": validate_section(positive, True, "positive"),
        "negative": validate_section(negative, False, "negative"),
        "obfuscated": validate_section(obfuscated, True, "obfuscated"),
    }

    total = len(positive) + len(negative) + len(obfuscated)
    if total < 200:
        raise SystemExit(f"corpus too small: {total}")

    out = REPO_ROOT / "tests" / "fixtures" / "phi_corpus.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(corpus, handle, indent=2)
        handle.write("\n")
    print(f"Wrote {total} cases to {out}")


if __name__ == "__main__":
    main()
