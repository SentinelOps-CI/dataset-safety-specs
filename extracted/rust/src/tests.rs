// Rust tests for generated guards (single module)

use super::*;
use std::fs;
use std::path::PathBuf;

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
}

#[test]
fn test_phi_guard() {
    let row = Row::new()
        .with_phi(vec!["SSN: 123-45-6789".to_string()]);
    assert!(phi_guard(&row));
}

#[test]
fn test_phi_guard_clean() {
    let row = Row::new().with_age(25);
    assert!(!phi_guard(&row));
}

#[test]
fn test_coppa_guard() {
    let row = Row::new().with_age(12);
    assert!(coppa_guard(&row));
}

#[test]
fn test_coppa_guard_clean() {
    let row = Row::new().with_age(25);
    assert!(!coppa_guard(&row));
}

#[test]
fn test_gdpr_guard() {
    let row = Row::new()
        .with_gdpr_special(vec!["health".to_string()]);
    assert!(gdpr_guard(&row));
}

#[test]
fn test_gdpr_guard_clean() {
    let row = Row::new().with_age(25);
    assert!(!gdpr_guard(&row));
}

#[test]
fn phi_corpus_parity() {
    let corpus_path = repo_root().join("tests/fixtures/phi_corpus.json");
    let raw = fs::read_to_string(&corpus_path)
        .unwrap_or_else(|err| panic!("failed to read {}: {err}", corpus_path.display()));
    let corpus: serde_json::Value =
        serde_json::from_str(&raw).expect("corpus JSON must parse");

    let mut mismatches: Vec<String> = Vec::new();
    for (section, expect_phi) in [
        ("positive", true),
        ("obfuscated", true),
        ("negative", false),
    ] {
        let cases = corpus[section].as_array().expect("corpus section array");
        for case in cases {
            let text = case["text"].as_str().expect("case text");
            let label = case["label"].as_str().unwrap_or("unknown");
            let got = contains_phi(text);
            if got != expect_phi {
                mismatches.push(format!(
                    "{section}/{label}: expected={expect_phi} got={got} text={text}"
                ));
            }
        }
    }

    assert!(
        mismatches.is_empty(),
        "Rust PHI corpus mismatches:\n{}",
        mismatches.join("\n")
    );
}
