// cards-dump — parse every card YAML once, emit normalized JSON.
// Purpose: replace the ~15s PyYAML tax every board sweep pays with a
// ~0.5s Rust scan + ~0.1s json.load. Python consumers get identical
// surface values: YAML timestamps are emitted in the same string form
// str(datetime) would produce (space-separated, offset preserved).
use rayon::prelude::*;
use serde_yaml::Value;
use std::fs;
use std::path::{Path, PathBuf};

fn yaml_files(dir: &Path, out: &mut Vec<PathBuf>) {
    if let Ok(rd) = fs::read_dir(dir) {
        for e in rd.flatten() {
            let p = e.path();
            if p.extension().map(|x| x == "yml").unwrap_or(false) {
                out.push(p);
            }
        }
    }
}

// Keys whose scalar values PyYAML resolves to datetime/date when
// unquoted — for these, an ISO 'T' separator becomes str(datetime)'s
// space form. Quoted scalars under OTHER keys (e.g. comms 'ts') must
// pass through untouched: serde_yaml::Value doesn't record quoting,
// so the transform is key-scoped to machine timestamp fields only.
const TS_KEYS: [&str; 12] = [
    "at", "updated", "created", "since", "review_by", "requested_at",
    "answered_at", "escalated_at", "closed_at", "generated_at",
    "completed_at", "started_at",
];

fn is_iso_t(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() > 10 && b[4] == b'-' && b[7] == b'-' && b[10] == b'T'
        && b[0].is_ascii_digit()
}

fn scalar_string(v: &Value, key: Option<&str>) -> String {
    match v {
        Value::String(s) => {
            if key.map(|k| TS_KEYS.contains(&k)).unwrap_or(false)
                && is_iso_t(s) {
                let mut o = s.clone();
                o.replace_range(10..11, " ");
                o
            } else { s.clone() }
        }
        Value::Number(n) => n.to_string(),
        Value::Bool(b) => b.to_string(),
        Value::Null => String::new(),
        _ => String::new(),
    }
}

fn to_json(v: &Value, key: Option<&str>) -> serde_json::Value {
    match v {
        Value::Null => serde_json::Value::Null,
        Value::Bool(b) => serde_json::Value::Bool(*b),
        Value::Number(n) => {
            if let Some(i) = n.as_i64() { serde_json::json!(i) }
            else if let Some(u) = n.as_u64() { serde_json::json!(u) }
            else { serde_json::json!(n.as_f64().unwrap_or(0.0)) }
        }
        Value::String(_) => serde_json::Value::String(scalar_string(v, key)),
        Value::Sequence(seq) => serde_json::Value::Array(
            seq.iter().map(|x| to_json(x, key)).collect()),
        Value::Mapping(m) => {
            let mut obj = serde_json::Map::new();
            for (k, val) in m {
                let ks = scalar_string(k, None);
                obj.insert(ks.clone(), to_json(val, Some(&ks)));
            }
            serde_json::Value::Object(obj)
        }
        Value::Tagged(t) => to_json(&t.value, key),
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let get = |flag: &str| args.iter().position(|a| a == flag)
        .and_then(|i| args.get(i + 1)).cloned();
    let repo = get("--repo")
        .unwrap_or_else(|| "/home/tony/CascadeProjects/chaba-tony-dell".into());
    let cards_dir = get("--cards-dir")
        .map(PathBuf::from)
        .unwrap_or_else(|| Path::new(&repo).join("docs/ssot/kanban/cards"));
    let out_path = get("--out");
    let include_archive = args.iter().any(|a| a == "--include-archive");

    let mut files = Vec::new();
    yaml_files(&cards_dir, &mut files);
    if include_archive { yaml_files(&cards_dir.join("archive"), &mut files); }
    files.sort();

    let t0 = std::time::Instant::now();
    let rows: Vec<serde_json::Value> = files.par_iter().filter_map(|p| {
        let text = fs::read_to_string(p).ok()?;
        let card = serde_yaml::from_str::<Value>(&text).ok()?;
        let rel = p.strip_prefix(&cards_dir).unwrap_or(p)
            .to_string_lossy().replace('\\', "/");
        let mut obj = serde_json::Map::new();
        obj.insert("file".into(), serde_json::json!(rel));
        obj.insert("card".into(), to_json(&card, None));
        Some(serde_json::Value::Object(obj))
    }).collect();

    let out = serde_json::to_string(&serde_json::json!({
        "generated_by": "cards-dump-rs",
        "cards_dir": cards_dir.to_string_lossy(),
        "count": rows.len(),
        "cards": rows,
    })).unwrap();

    match out_path {
        Some(op) => {
            let tmp = format!("{}.tmp", op);
            fs::write(&tmp, &out).unwrap();
            fs::rename(&tmp, &op).unwrap();
            eprintln!("wrote {} ({} bytes) in {:?}", op, out.len(), t0.elapsed());
        }
        None => println!("{}", out),
    }
}
