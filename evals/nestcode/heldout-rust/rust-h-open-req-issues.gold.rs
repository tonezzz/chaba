// Gold reference for rust-h-open-req-issues (board-invariants-rs.rs
// open-request lint port — spec signatures).
use serde_yaml::Value;

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

/// options is the request's "options" value (Sequence expected).
pub fn opt_labels(options: &serde_yaml::Value) -> Vec<String> {
    let mut out = Vec::new();
    if let Value::Sequence(opts) = options {
        for o in opts {
            match o {
                Value::String(s) => out.push(s.clone()),
                Value::Mapping(_) => {
                    let label = s(o.get("id"));
                    let label =
                        if label.is_empty() { s(o.get("label")) } else { label };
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

pub fn open_request_issues(card: &serde_yaml::Value) -> Vec<String> {
    let mut out = Vec::new();
    let cid = s(card.get("id"));
    let Value::Sequence(reqs) = card.get("requests").unwrap_or(&Value::Null)
    else {
        return out;
    };
    for r in reqs {
        if !r.is_mapping() {
            continue;
        }
        let st = s(r.get("status"));
        let open = (st.is_empty() || st == "open") && s(r.get("answer")).is_empty();
        if !open {
            continue;
        }
        let rid = s(r.get("id"));
        let opts = opt_labels(r.get("options").unwrap_or(&Value::Null));
        if opts.len() < 2 {
            out.push(format!(
                "{}: open request {} has {} option(s)",
                cid,
                rid,
                opts.len()
            ));
        }
        let sug = s(r.get("suggested"));
        if !sug.is_empty() && !opts.contains(&sug) {
            out.push(format!(
                "{}: suggested '{}' not in options of {}",
                cid, sug, rid
            ));
        }
    }
    out
}
