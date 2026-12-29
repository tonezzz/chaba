// Gold reference for rust-a-last-comm-at (board-invariants-rs.rs
// last_comm_at+parse_ts port — spec returns normalized String max).
use serde_yaml::Value;

fn digits(s: &str, positions: &[usize]) -> bool {
    positions.iter().all(|&i| {
        s.as_bytes().get(i).map(|b| b.is_ascii_digit()).unwrap_or(false)
    })
}

/// Normalize one scalar per the parse_ts rules; None when unparseable.
fn norm_ts(v: Option<&Value>) -> Option<String> {
    let raw = match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => return None,
    };
    let mut t = raw[..raw.len().min(19)].to_string();
    let b = t.as_bytes();
    if t.len() == 16 && (b[10] == b' ' || b[10] == b'T') && b[13] == b':' {
        t.push_str(":00");
    }
    let mut by = t.into_bytes();
    if by.len() > 10 && by[10] == b'T' {
        by[10] = b' ';
    }
    let t = String::from_utf8(by).ok()?;
    let bb = t.as_bytes();
    let date_ok = bb.len() >= 10
        && digits(&t, &[0, 1, 2, 3, 5, 6, 8, 9])
        && bb[4] == b'-' && bb[7] == b'-';
    if !date_ok {
        return None;
    }
    match t.len() {
        10 => Some(format!("{} 00:00:00", &t[..10])),
        19 => {
            let time_ok = bb[10] == b' '
                && digits(&t, &[11, 12, 14, 15, 17, 18])
                && bb[13] == b':' && bb[16] == b':';
            if time_ok { Some(t) } else { None }
        }
        _ => None,
    }
}

pub fn last_comm_at(card: &serde_yaml::Value) -> Option<String> {
    let mut best: Option<String> = None;
    if let Some(Value::Sequence(comms)) = card.get("comms") {
        for m in comms {
            if let Some(t) = norm_ts(m.get("at")) {
                if best.as_ref().map_or(true, |b| t > *b) {
                    best = Some(t);
                }
            }
        }
    }
    best
}
