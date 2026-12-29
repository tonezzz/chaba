// Gold reference for rust-g-parse-ts (board-invariants-rs.rs parse_ts
// port — spec returns normalized String, not NaiveDateTime).
use serde_yaml::Value;

fn digits(s: &str, positions: &[usize]) -> bool {
    positions.iter().all(|&i| {
        s.as_bytes().get(i).map(|b| b.is_ascii_digit()).unwrap_or(false)
    })
}

/// Parse a timestamp scalar to normalized "YYYY-MM-DD HH:MM:SS".
pub fn parse_ts(v: Option<&serde_yaml::Value>) -> Option<String> {
    let raw = match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => return None,
    };
    let mut t = raw[..raw.len().min(19)].to_string();
    // minute-precision padding: "YYYY-MM-DD HH:MM" -> append ":00"
    let b = t.as_bytes();
    if t.len() == 16
        && (b[10] == b' ' || b[10] == b'T')
        && b[13] == b':'
    {
        t.push_str(":00");
    }
    // normalize 'T' separator to ' '
    let mut by = t.into_bytes();
    if by.len() > 10 && (by[10] == b'T') {
        by[10] = b' ';
    }
    let t = String::from_utf8(by).ok()?;

    // validate fixed positions, loosely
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
