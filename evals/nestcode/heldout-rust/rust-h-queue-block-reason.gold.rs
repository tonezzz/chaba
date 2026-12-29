// Gold reference for rust-h-queue-block-reason (board-invariants-rs.rs
// queue_block_reason port — spec signatures; typ whitespace->missing).
use serde_yaml::Value;

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

const EXECUTORS: [&str; 7] = [
    "opencode", "devin", "script", "manual", "kk_mac_local", "nlm_batch",
    "claude",
];
const SERVED_TYPES: [&str; 3] = ["dispatch", "container", "script"];

/// act is the card's "action" value (Mapping expected; non-mapping
/// treated as empty). Return the exact reason string or "".
pub fn queue_block_reason(act: &serde_yaml::Value) -> String {
    // non-mapping act: .get() returns None for every field -> defaults
    let ex = s(act.get("executor")).trim().to_string();
    let ln = s(act.get("lane")).trim().to_string();
    let typ = {
        let t = s(act.get("type")).trim().to_string();
        if t.is_empty() { "dispatch".to_string() } else { t }
    };
    if ex == "manual" {
        return "action.executor=manual — Tony's hands".into();
    }
    if !ex.is_empty() && !EXECUTORS.contains(&ex.as_str()) {
        return format!("action.executor='{}' unknown — fail-closed", ex);
    }
    if ln == "manual" {
        return "action.lane=manual — Tony's hands".into();
    }
    if typ == "manual" {
        return "action.type=manual — human-owned".into();
    }
    if !SERVED_TYPES.contains(&typ.as_str()) {
        return format!("action.type='{}' — no unattended executor", typ);
    }
    String::new()
}
