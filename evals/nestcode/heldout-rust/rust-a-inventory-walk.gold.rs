// Gold reference for rust-a-inventory-walk (board-invariants-rs.rs
// inventory_host_names port — recursive &mut walk borrow case;
// spec takes the parsed doc Value, not a file path).
use regex::Regex;
use serde_yaml::Value;
use std::sync::LazyLock;

static HOSTNAME_OK: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$").unwrap());

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

pub fn inventory_host_names(doc: &serde_yaml::Value) -> Vec<String> {
    let mut names = Vec::new();
    fn walk(v: &Value, names: &mut Vec<String>) {
        match v {
            Value::Mapping(m) => {
                for (k, val) in m {
                    if s(Some(k)) == "hosts" {
                        if let Value::Mapping(hm) = val {
                            for hk in hm.keys() {
                                let n = s(Some(hk));
                                if !n.is_empty() {
                                    names.push(n);
                                }
                            }
                            // host config values may nest further hosts
                            for hv in hm.values() {
                                walk(hv, names);
                            }
                        } else {
                            walk(val, names);
                        }
                    } else {
                        walk(val, names);
                    }
                }
            }
            Value::Sequence(seq) => {
                for x in seq {
                    walk(x, names);
                }
            }
            _ => {}
        }
    }
    walk(doc, &mut names);
    names.sort();
    names.dedup();
    names.into_iter().filter(|n| HOSTNAME_OK.is_match(n)).collect()
}
