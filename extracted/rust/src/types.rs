// Rust type definitions for dataset safety guards

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Row {
    pub phi: Vec<String>,
    pub age: Option<u32>,
    pub gdpr_special: Vec<String>,
    pub custom_fields: Vec<(String, String)>,
}

impl Row {
    pub fn new() -> Self {
        Self {
            phi: Vec::new(),
            age: None,
            gdpr_special: Vec::new(),
            custom_fields: Vec::new(),
        }
    }

    pub fn with_phi(mut self, phi: Vec<String>) -> Self {
        self.phi = phi;
        self
    }

    pub fn with_age(mut self, age: u32) -> Self {
        self.age = Some(age);
        self
    }

    pub fn with_gdpr_special(mut self, gdpr: Vec<String>) -> Self {
        self.gdpr_special = gdpr;
        self
    }

    pub fn with_custom_fields(mut self, fields: Vec<(String, String)>) -> Self {
        self.custom_fields = fields;
        self
    }
}

impl Default for Row {
    fn default() -> Self {
        Self::new()
    }
}
