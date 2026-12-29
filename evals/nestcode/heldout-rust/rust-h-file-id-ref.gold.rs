// Gold reference for rust-h-file-id-ref (board-invariants-rs.rs
// file_id_ref port — spec signature).
use regex::Regex;
use serde_yaml::Value;
use std::collections::HashSet;
use std::path::Path;
use std::sync::LazyLock;

static IDREF_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r##"(?m)^(?:id|ref)[ \t]*:[ \t]*['"]?([^\s'"#]+)"##).unwrap()
});

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

pub fn file_id_ref(path: &Path) -> HashSet<String> {
    let mut out = HashSet::new();
    out.insert(path.file_stem().unwrap().to_string_lossy().to_string());
    let Ok(text) = std::fs::read_to_string(path) else { return out };
    let kv: Vec<String> = IDREF_RE
        .captures_iter(&text)
        .map(|c| c[1].to_string())
        .collect();
    if !kv.is_empty() {
        out.extend(kv);
        return out;
    }
    if let Ok(c) = serde_yaml::from_str::<Value>(&text) {
        if c.is_mapping() {
            for k in ["id", "ref"] {
                let v = s(c.get(k));
                if !v.is_empty() {
                    out.insert(v);
                }
            }
        }
    }
    out
}
