//! CLI for batch stdin JSON scanning with the same predicates as the library.
//!
//! Usage:
//!   echo '{"phi":["123-45-6789"],"age":30}' | ds_guard
//!   echo '{"rows":[{"phi":[],"age":25}]}' | ds_guard
//!
//! Exit codes: 0 = all safe, 1 = violations / bad input, 2 = I/O error.

use ds_guard::{coppa_guard, gdpr_guard, phi_guard, Row};
use serde::Deserialize;
use serde_json::Value;
use std::io::{self, Read};
use std::process;

#[derive(Debug, Deserialize)]
struct RowInput {
    #[serde(default)]
    phi: Vec<String>,
    age: Option<u32>,
    #[serde(default)]
    gdpr_special: Vec<String>,
    #[serde(default)]
    custom_fields: Vec<(String, String)>,
}

impl From<RowInput> for Row {
    fn from(value: RowInput) -> Self {
        Row {
            phi: value.phi,
            age: value.age,
            gdpr_special: value.gdpr_special,
            custom_fields: value.custom_fields,
        }
    }
}

fn parse_rows(value: Value) -> Result<Vec<Row>, String> {
    match value {
        Value::Object(map) if map.contains_key("rows") => {
            let rows = map
                .get("rows")
                .cloned()
                .ok_or_else(|| "missing rows".to_string())?;
            let inputs: Vec<RowInput> = serde_json::from_value(rows)
                .map_err(|e| format!("invalid rows array: {e}"))?;
            Ok(inputs.into_iter().map(Row::from).collect())
        }
        Value::Object(map) => {
            let input: RowInput = serde_json::from_value(Value::Object(map))
                .map_err(|e| format!("invalid row object: {e}"))?;
            Ok(vec![Row::from(input)])
        }
        Value::Array(_) => {
            let inputs: Vec<RowInput> =
                serde_json::from_value(value).map_err(|e| format!("invalid row list: {e}"))?;
            Ok(inputs.into_iter().map(Row::from).collect())
        }
        _ => Err("stdin must be a row object, {rows:[...]}, or a JSON array".into()),
    }
}

fn scan_row(row: &Row) -> Vec<&'static str> {
    let mut hits = Vec::new();
    if phi_guard(row) {
        hits.push("phi");
    }
    if coppa_guard(row) {
        hits.push("coppa");
    }
    if gdpr_guard(row) {
        hits.push("gdpr");
    }
    hits
}

fn main() {
    let mut buf = String::new();
    if let Err(err) = io::stdin().read_to_string(&mut buf) {
        eprintln!("failed to read stdin: {err}");
        process::exit(2);
    }
    let trimmed = buf.trim();
    if trimmed.is_empty() {
        eprintln!("empty stdin");
        process::exit(1);
    }

    let value: Value = match serde_json::from_str(trimmed) {
        Ok(v) => v,
        Err(err) => {
            eprintln!("invalid JSON: {err}");
            process::exit(1);
        }
    };

    let rows = match parse_rows(value) {
        Ok(rows) => rows,
        Err(err) => {
            eprintln!("{err}");
            process::exit(1);
        }
    };

    let mut any_violation = false;
    let mut results = Vec::new();
    for (idx, row) in rows.iter().enumerate() {
        let violations = scan_row(row);
        if !violations.is_empty() {
            any_violation = true;
        }
        results.push(serde_json::json!({
            "index": idx,
            "safe": violations.is_empty(),
            "violations": violations,
        }));
    }

    let output = serde_json::json!({
        "safe": !any_violation,
        "rows_checked": rows.len(),
        "results": results,
    });
    println!("{}", serde_json::to_string_pretty(&output).unwrap());
    process::exit(if any_violation { 1 } else { 0 });
}
