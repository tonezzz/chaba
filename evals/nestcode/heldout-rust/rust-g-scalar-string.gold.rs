// Gold reference for rust-g-scalar-string (cards-dump.rs port).
use serde_yaml::Value;

pub const TS_KEYS: [&str; 12] = [
    "at", "updated", "created", "since", "review_by", "requested_at",
    "answered_at", "escalated_at", "closed_at", "generated_at",
    "completed_at", "started_at",
];

pub fn is_iso_t(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() > 10 && b[4] == b'-' && b[7] == b'-' && b[10] == b'T'
        && b[0].is_ascii_digit()
}

pub fn scalar_string(v: &serde_yaml::Value, key: Option<&str>) -> String {
    match v {
        Value::String(s) => {
            if key.map(|k| TS_KEYS.contains(&k)).unwrap_or(false)
                && is_iso_t(s)
            {
                let mut o = s.clone();
                o.replace_range(10..11, " ");
                o
            } else {
                s.clone()
            }
        }
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        _ => String::new(),
    }
}
