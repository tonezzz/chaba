// Gold reference for rust-a-blocked-by-collect (board-invariants-rs.rs
// pending_bb collect port — OWNED Values, borrow-checker case).
use serde_yaml::Value;

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

pub fn pending_blocked_by(cards: &[serde_yaml::Value]) -> Vec<(String, serde_yaml::Value)> {
    let mut out = Vec::new();
    for card in cards {
        if !card.is_mapping() {
            continue;
        }
        let col = s(card.get("column"));
        if col != "backlog" && col != "doing" {
            continue;
        }
        let bid = card.get("blocked_by").unwrap_or(&Value::Null);
        if bid.is_null() {
            continue;
        }
        let cid = {
            let i = s(card.get("id"));
            if i.is_empty() { "?".to_string() } else { i }
        };
        out.push((cid, bid.clone()));
    }
    out
}
