// Gold reference for rust-g-opt-labels-normask (board-invariants-rs.rs port).
// NOTE: spec signature takes the options SEQUENCE value directly
// (not the request mapping) — differs from the gold bin's opt_labels
// which does req.get("options") internally.
use regex::Regex;
use serde_yaml::Value;
use std::sync::LazyLock;

static NONWORD_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\W+").unwrap());

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

pub fn opt_labels(options: &serde_yaml::Value) -> Vec<String> {
    let mut out = Vec::new();
    if let Value::Sequence(opts) = options {
        for o in opts {
            match o {
                Value::String(s) => out.push(s.clone()),
                Value::Mapping(_) => {
                    let label = s(o.get("id"));
                    let label = if label.is_empty() { s(o.get("label")) } else { label };
                    if !label.is_empty() {
                        out.push(label);
                    }
                }
                _ => {}
            }
        }
    }
    out.into_iter().filter(|o| !o.is_empty()).collect()
}

pub fn norm_ask(s: &str) -> String {
    NONWORD_RE.replace_all(&s.to_lowercase(), " ").trim().to_string()
}
