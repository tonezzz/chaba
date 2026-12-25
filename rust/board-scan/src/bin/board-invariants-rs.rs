// Rust port of scripts/board/board-invariants.py check_cards (read-only
// path; --alert inbox writes not ported — benchmark parity target).
use chrono::NaiveDateTime;
use rayon::prelude::*;
use regex::Regex;
use serde_yaml::Value;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::LazyLock;

static VERIFY_EVIDENCE_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)\[\s*(verify|exp|alpha|beta|smoke|rc|prod)\s*\]").unwrap());
static IDREF_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r##"(?m)^(?:id|ref)[ \t]*:[ \t]*['"]?([^\s'"#]+)"##).unwrap());
static NONWORD_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\W+").unwrap());

// ---- OPS-3150 ansible-disposition predicate (A1/A2) — mirrors
// card_schema.ansible_disposition_gap + infra_re(): base host
// alternation merged with ansible/inventory/hosts.yml hostnames.
static ANSIBLE_EXEMPT_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)^\s*(?:n/?a|none|no|skip|manual|exempt|waived)\s*:\s*\S").unwrap());
static ANSIBLE_BARE_EXEMPT_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)^\s*(?:n/?a|none|no|skip|manual|exempt|waived)\s*:?\s*$").unwrap());
static ANSIBLE_PATH_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"\S*[/.]\S*").unwrap());
static HOSTNAME_OK_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$").unwrap());

const BASE_HOST_ALT: &str =
    "tony-omen|tony-dell|tony-macbook|kk-macbook|kk-mac|\
     michael-ha|mn01|idc0[1-9]|con0[1-9]";

// ansible/inventory/hosts.yml -> every string key under any `hosts:` map
fn inventory_host_names(hosts_file: &Path) -> Vec<String> {
    let Ok(text) = fs::read_to_string(hosts_file) else { return Vec::new() };
    let Ok(doc) = serde_yaml::from_str::<Value>(&text) else { return Vec::new() };
    let mut names = Vec::new();
    fn walk(v: &Value, names: &mut Vec<String>) {
        match v {
            Value::Mapping(m) => {
                for (k, val) in m {
                    if s(Some(k)) == "hosts" {
                        if let Value::Mapping(hm) = val {
                            for hk in hm.keys() {
                                let n = s(Some(hk));
                                if !n.is_empty() { names.push(n); }
                            }
                        }
                    } else {
                        walk(val, names);
                    }
                }
            }
            Value::Sequence(seq) => for x in seq { walk(x, names); },
            _ => {}
        }
    }
    walk(&doc, &mut names);
    names.sort();
    names.dedup();
    names.into_iter()
        .filter(|n| HOSTNAME_OK_RE.is_match(n))
        .collect()
}

fn infra_pattern(repo: &Path) -> Regex {
    let hosts_file = repo.join("ansible/inventory/hosts.yml");
    let mut alt = BASE_HOST_ALT.to_string();
    let inv = inventory_host_names(&hosts_file);
    if !inv.is_empty() {
        alt.push('|');
        alt.push_str(&inv.iter()
            .map(|h| regex::escape(h)).collect::<Vec<_>>().join("|"));
    }
    // NOTE: no `\`-newline continuations inside r"" — raw strings keep
    // them literal and corrupt the pattern.
    let pat = format!(
        "(?:\\b(?:{})\\b|[\\w.-]+\\.taila0626a\\.ts\\.net|\\b[a-zA-Z0-9_.-]+\\.(?:service|timer|socket|path|mount)\\b|\\b(?:sensor|binary_sensor|switch|light|fan|media_player|person|script|automation|input_boolean|input_number|input_select|input_datetime|zone|device_tracker|weather|sun)\\.[a-z0-9_]+\\b)",
        alt);
    Regex::new(&pat).unwrap()
}

// '' when the card carries its disposition, else the gap reason —
// byte-matches card_schema.ansible_disposition_gap's message.
fn ansible_disposition_gap(card: &Value, re: &Regex) -> String {
    if s(card.get("column")) == "done" { return String::new(); }
    let v = s(card.get("ansible")).trim().to_string();
    if !v.is_empty() && !ANSIBLE_BARE_EXEMPT_RE.is_match(&v)
        && (ANSIBLE_EXEMPT_RE.is_match(&v) || ANSIBLE_PATH_RE.is_match(&v)) {
        return String::new();
    }
    let mut parts = vec![s(card.get("spec")), s(card.get("brief"))];
    if let Some(a) = card.get("action").and_then(|x| x.as_mapping()) {
        for key in ["script", "container"] {
            if let Some(blk) = a.get(&Value::String(key.into()))
                .and_then(|x| x.as_mapping()) {
                parts.push(s(blk.get(&Value::String("cmd".into()))));
                parts.push(s(blk.get(&Value::String("image".into()))));
            }
        }
    }
    if !re.is_match(&parts.join("\n")) { return String::new(); }
    "spec/brief/action cites live infra but `ansible:` is missing or not \
     a valid disposition — set ansible: <playbook path> or `na: <reason>` \
     (ansible-first triage; card OPS-3150)".to_string()
}

const DOING_STALE_D: i64 = 7;
const RUNNING_STALE_H: f64 = 24.0;
const QUEUED_STARVE_H: f64 = 24.0;

fn verify_gate_after() -> NaiveDateTime {
    NaiveDateTime::parse_from_str("2026-10-12 00:00:00", "%Y-%m-%d %H:%M:%S").unwrap()
}

const OPTION_ACTIONS: [&str; 5] = ["queue", "retry", "close", "hold", "none"];
const EXECUTORS: [&str; 7] = ["opencode", "devin", "script", "manual",
    "kk_mac_local", "nlm_batch", "claude"];
const SERVED_TYPES: [&str; 3] = ["dispatch", "container", "script"];

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

fn as_map(v: Option<&Value>) -> Option<&serde_yaml::Mapping> {
    v.and_then(|x| x.as_mapping())
}

// mirrors _ts: naive local parse, tz dropped. Formats tried on str[:19]:
// "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d" — plus ISO 'T' forms
// that PyYAML turns into datetime before _ts sees them.
fn parse_ts(v: Option<&Value>) -> Option<NaiveDateTime> {
    let raw = match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => return None,
    };
    let t = &raw[..raw.len().min(19)];
    // chrono::parse_from_str is strict — "2026-12-23 16:00" (minute
    // precision, no seconds) fails every fmt below. Python's
    // strptime("%Y-%m-%d %H:%M") accepts it, so pad missing seconds.
    let padded;
    let t = if t.len() == 16 && (t.as_bytes()[10] == b' ' || t.as_bytes()[10] == b'T')
        && t.as_bytes()[13] == b':' {
        padded = format!("{}:00", t);
        padded.as_str()
    } else { t };
    for fmt in ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"] {
        if let Ok(d) = NaiveDateTime::parse_from_str(t, fmt) {
            return Some(d);
        }
        if let Ok(d) = chrono::NaiveDate::parse_from_str(t, fmt) {
            return d.and_hms_opt(0, 0, 0);
        }
    }
    None
}

fn last_comm_at(card: &Value) -> Option<NaiveDateTime> {
    let mut best: Option<NaiveDateTime> = None;
    if let Some(Value::Sequence(comms)) = card.get("comms") {
        for m in comms {
            if let Some(t) = parse_ts(m.get("at")) {
                if best.map_or(true, |b| t > b) { best = Some(t); }
            }
        }
    }
    best
}

fn opt_labels(req: &Value) -> Vec<String> {
    let mut out = Vec::new();
    if let Some(Value::Sequence(opts)) = req.get("options") {
        for o in opts {
            match o {
                Value::String(s) => out.push(s.clone()),
                Value::Mapping(_) => {
                    let label: String = s(o.get("id"));
                    let label = if label.is_empty() { s(o.get("label")) } else { label };
                    if !label.is_empty() { out.push(label); }
                }
                _ => {}
            }
        }
    }
    out.into_iter().filter(|o| !o.is_empty()).collect()
}

fn norm_ask(v: Option<&Value>) -> String {
    NONWORD_RE.replace_all(&s(v).to_lowercase(), " ").trim().to_string()
}

fn queue_block_reason(act: &Value) -> String {
    let ex = s(act.get("executor")).trim().to_string();
    let ln = s(act.get("lane")).trim().to_string();
    let typ = {
        let t = s(act.get("type"));
        if t.is_empty() { "dispatch".to_string() } else { t }
    };
    if ex == "manual" { return "action.executor=manual — Tony's hands".into(); }
    if !ex.is_empty() && !EXECUTORS.contains(&ex.as_str()) {
        return format!("action.executor='{}' unknown — fail-closed", ex);
    }
    if ln == "manual" { return "action.lane=manual — Tony's hands".into(); }
    if typ == "manual" { return "action.type=manual — human-owned".into(); }
    if !SERVED_TYPES.contains(&typ.as_str()) {
        return format!("action.type='{}' — no unattended executor", typ);
    }
    String::new()
}

#[derive(Default)]
struct Finds { r1: Vec<String>, r2: Vec<String>, r3: Vec<String>,
    r4: Vec<String>, v1: Vec<String>, s1: Vec<String>, s2: Vec<String>,
    q1: Vec<String>, d1: Vec<String>, a1: Vec<String>, a2_count: usize }

fn scan_card(p: &PathBuf, finds: &mut Finds, pending_bb: &mut Vec<(String, Value)>,
             now: NaiveDateTime, infra: &Regex) {
    let text = match fs::read_to_string(p) { Ok(t) => t, Err(_) => return };
    let card = match serde_yaml::from_str::<Value>(&text) {
        Ok(c) => c, Err(_) => {
            finds.r1.push(format!("{}: unreadable yaml", p.file_name().unwrap().to_string_lossy()));
            return;
        }
    };
    let stem = p.file_stem().unwrap().to_string_lossy().to_string();
    let cid = {
        let i = s(card.get("id"));
        if i.is_empty() { stem } else { i }
    };
    let col = s(card.get("column"));

    // open requests
    let mut open_reqs: Vec<&Value> = Vec::new();
    if let Some(Value::Sequence(reqs)) = card.get("requests") {
        for r in reqs {
            let st = s(r.get("status"));
            let st = if st.is_empty() { "open".to_string() } else { st };
            if st == "open" && s(r.get("answer")).is_empty() {
                open_reqs.push(r);
            }
        }
    }
    let mut asks: HashMap<String, Vec<String>> = HashMap::new();
    for r in &open_reqs {
        let rid = s(r.get("id"));
        let opts = opt_labels(r);
        if opts.len() < 2 {
            finds.r1.push(format!("{}: open request {} has {} option(s)",
                cid, rid, opts.len()));
        }
        let sug = s(r.get("suggested"));
        if !sug.is_empty() && !opts.contains(&sug) {
            finds.r2.push(format!("{}: suggested '{}' not in options of {}",
                cid, sug, rid));
        }
        if let Some(Value::Sequence(options)) = r.get("options") {
            for o in options {
                if let Value::String(_) = o { continue; }
                let is_dict = matches!(o, Value::Mapping(_));
                if !is_dict {
                    finds.r4.push(format!("{}: request {} option dict lacks id/label/v/d",
                        cid, rid));
                    continue;
                }
                let has_field = ["id","label","v","d"].iter()
                    .any(|k| !s(o.get(k)).trim().is_empty());
                if !has_field {
                    finds.r4.push(format!("{}: request {} option dict lacks id/label/v/d",
                        cid, rid));
                    continue;
                }
                let act = s(o.get("action")).trim().to_lowercase();
                if !act.is_empty() && !OPTION_ACTIONS.contains(&act.as_str()) {
                    let mut acts: Vec<&str> = OPTION_ACTIONS.to_vec();
                    acts.sort();
                    finds.r4.push(format!("{}: request {} option action '{}' not in [{}]",
                        cid, rid, act,
                        acts.iter().map(|a| format!("'{}'", a)).collect::<Vec<_>>().join(", ")));
                }
            }
        }
        let k = norm_ask(r.get("ask"));
        if !k.is_empty() { asks.entry(k).or_default().push(rid); }
    }
    for (k, ids) in &asks {
        if ids.len() > 1 {
            finds.r3.push(format!("{}: {} dup open requests [{}]", cid, ids.len(),
                ids.iter().map(|i| format!("'{}'", i)).collect::<Vec<_>>().join(", ")));
        }
        let _ = k;
    }

    // V1
    if col == "done" && !s(card.get("verify")).trim().is_empty() {
        if let Some(upd) = parse_ts(card.get("updated")) {
            if upd >= verify_gate_after() {
                let mut found = false;
                if let Some(Value::Sequence(comms)) = card.get("comms") {
                    for m in comms {
                        let t = match m {
                            Value::Mapping(_) => s(m.get("text")),
                            other => other.as_str().unwrap_or("").to_string(),
                        };
                        if VERIFY_EVIDENCE_RE.is_match(&t) { found = true; break; }
                    }
                }
                if !found {
                    finds.v1.push(format!("{}: done+verify:, no evidence-tagged comm — lifecycle will bounce", cid));
                }
            }
        }
    }

    // action
    let act = as_map(card.get("action")).map(|m| Value::Mapping(m.clone()));
    let act = act.unwrap_or(Value::Null);
    let last = last_comm_at(&card);

    if s(act.get("status")) == "running" {
        if let Some(l) = last {
            let age_h = (now - l).num_seconds() as f64 / 3600.0;
            if age_h > RUNNING_STALE_H {
                let runner = s(act.get("runner"));
                finds.s1.push(format!("{}: action running but trail quiet {:.1}d (runner {})",
                    cid, age_h / 24.0, if runner.is_empty() { "?" } else { &runner }));
            }
        }
    }
    if col == "doing" && act.is_null() {
        if let Some(l) = last {
            let age_d = (now - l).num_days();
            if age_d > DOING_STALE_D {
                finds.s2.push(format!("{}: doing, no action, last comm {}d ago", cid, age_d));
            }
        }
    }
    if s(act.get("status")) == "queued" {
        let mut why = queue_block_reason(&act);
        let typ = s(act.get("type"));
        let typ = if typ.is_empty() { "dispatch".to_string() } else { typ };
        if why.is_empty() && typ != "dispatch" {
            why = format!("action.type='{}' — kanban-dispatch claims type=dispatch only", typ);
        }
        if !why.is_empty() {
            let age_h = match parse_ts(card.get("updated")) {
                Some(upd) => (now - upd).num_seconds() as f64 / 3600.0,
                None => QUEUED_STARVE_H + 1.0,
            };
            if age_h > QUEUED_STARVE_H {
                finds.q1.push(format!("{}: queued {:.1}d but {} (starved)",
                    cid, age_h / 24.0, why));
            }
        }
    }

    // A1/A2 (OPS-3150): queued live card citing infra with no valid
    // `ansible:` disposition -> A1; every other live card missing it
    // counts into the A2 backlog-debt summary.
    let agap = ansible_disposition_gap(&card, infra);
    if !agap.is_empty() {
        if std::env::var_os("BI_DUMP_GAPS").is_some() {
            eprintln!("GAP\t{}", cid);
        }
        if (col == "backlog" || col == "doing")
            && s(act.get("status")) == "queued" {
            finds.a1.push(format!("{}: queued — {}", cid, agap));
        } else {
            finds.a2_count += 1;
        }
    }

    if (col == "backlog" || col == "doing") && !card.get("blocked_by").is_none() {
        pending_bb.push((cid, card.get("blocked_by").unwrap().clone()));
    }
}

fn file_id_ref(path: &Path) -> HashSet<String> {
    let mut out = HashSet::new();
    out.insert(path.file_stem().unwrap().to_string_lossy().to_string());
    let Ok(text) = fs::read_to_string(path) else { return out };
    let kv: Vec<String> = IDREF_RE.captures_iter(&text)
        .map(|c| c[1].to_string()).collect();
    if !kv.is_empty() {
        out.extend(kv);
        return out;
    }
    if let Ok(c) = serde_yaml::from_str::<Value>(&text) {
        if let Value::Mapping(_) = c {
            for k in ["id", "ref"] {
                let v = s(c.get(k));
                if !v.is_empty() { out.insert(v); }
            }
        }
    }
    out
}

fn blocked_by_targets(cards_dir: &Path) -> HashSet<String> {
    let mut known = HashSet::new();
    for p in sorted_yml(cards_dir) { known.extend(file_id_ref(&p)); }
    let adir = cards_dir.join("archive");
    if adir.is_dir() {
        for p in sorted_yml(&adir) { known.extend(file_id_ref(&p)); }
    }
    known
}

fn sorted_yml(dir: &Path) -> Vec<PathBuf> {
    let mut v = Vec::new();
    if let Ok(rd) = fs::read_dir(dir) {
        for e in rd.flatten() {
            let p = e.path();
            if p.extension().map(|x| x == "yml").unwrap_or(false) { v.push(p); }
        }
    }
    v.sort();
    v
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let get = |flag: &str| args.iter().position(|a| a == flag)
        .and_then(|i| args.get(i + 1)).cloned();
    let repo = get("--repo")
        .unwrap_or_else(|| "/home/tony/CascadeProjects/chaba-tony-dell".into());
    let repo = PathBuf::from(repo);
    let card_dir = get("--card-dir")
        .map(PathBuf::from)
        .unwrap_or_else(|| repo.join("docs/ssot/kanban/cards"));
    let cards_dir = card_dir;
    let as_json = args.iter().any(|a| a == "--json");
    let t0 = std::time::Instant::now();
    let now = chrono::Local::now().naive_local();
    let infra = infra_pattern(&repo);

    // per-file scan in parallel — order within each class doesn't matter
    // for counts; finding strings are per-card independent.
    let files = sorted_yml(&cards_dir);
    let results: Vec<(Finds, Vec<(String, Value)>)> = files.par_iter()
        .map(|p| {
            let mut f = Finds::default();
            let mut bb = Vec::new();
            scan_card(p, &mut f, &mut bb, now, &infra);
            (f, bb)
        }).collect();

    let mut finds = Finds::default();
    let mut pending_bb: Vec<(String, Value)> = Vec::new();
    for (f, bb) in results {
        finds.r1.extend(f.r1); finds.r2.extend(f.r2); finds.r3.extend(f.r3);
        finds.r4.extend(f.r4); finds.v1.extend(f.v1); finds.s1.extend(f.s1);
        finds.s2.extend(f.s2); finds.q1.extend(f.q1); finds.d1.extend(f.d1);
        finds.a1.extend(f.a1); finds.a2_count += f.a2_count;
        pending_bb.extend(bb);
    }

    if !pending_bb.is_empty() {
        let known = blocked_by_targets(&cards_dir);
        for (cid, bid) in &pending_bb {
            let vals: Vec<Value> = match bid {
                Value::Sequence(s) => s.clone(),
                other => vec![other.clone()],
            };
            let mut missing = Vec::new();
            for v in &vals {
                let s = match v { Value::String(x) => x.clone(),
                    Value::Number(n) => n.to_string(), _ => String::new() };
                let s = s.trim().to_string();
                if !s.is_empty() && !known.contains(&s) { missing.push(s); }
            }
            if !missing.is_empty() {
                finds.d1.push(format!("{}: blocked_by {} resolves to no card (cards/ or archive/)",
                    cid, missing.join(", ")));
            }
        }
    }

    // A2 summary line — appended after D1 resolution like the Python.
    let a2_items: Vec<String> = if finds.a2_count > 0 {
        vec![format!(
            "{} live cards cite infra without an `ansible:` disposition \
             (queued offenders are class A1) — pre-gate backlog debt; each \
             needs ansible: <playbook> or `na: <reason>` before \
             KANBAN_ANSIBLE_GATE=strict", finds.a2_count)]
    } else { Vec::new() };

    let classes: [(&str, &Vec<String>); 9] = [
        ("R1", &finds.r1), ("R2", &finds.r2), ("R3", &finds.r3),
        ("R4", &finds.r4), ("V1", &finds.v1), ("S1", &finds.s1),
        ("S2", &finds.s2), ("Q1", &finds.q1), ("D1", &finds.d1),
    ];
    let total = classes.iter().map(|(_, v)| v.len()).sum::<usize>()
        + finds.a1.len() + a2_items.len();

    if as_json {
        let mut obj = serde_json::Map::new();
        for (code, items) in &classes {
            obj.insert(code.to_string(), serde_json::json!(items));
        }
        obj.insert("A1".into(), serde_json::json!(finds.a1));
        obj.insert("A2".into(), serde_json::json!(a2_items));
        println!("{}", serde_json::to_string(&obj).unwrap());
        return;
    }

    for (code, items) in &classes {
        let mark = if items.is_empty() { "ok" } else { "FAIL" };
        println!("[{}] {}: {}", mark, code, items.len());
        for i in items.iter() { println!("      - {}", i); }
    }
    println!("[{}] A1: {}", if finds.a1.is_empty() { "ok" } else { "FAIL" },
        finds.a1.len());
    for i in &finds.a1 { println!("      - {}", i); }
    println!("[{}] A2: {}", if a2_items.is_empty() { "ok" } else { "FAIL" },
        a2_items.len());
    for i in &a2_items { println!("      - {}", i); }
    println!("board-invariants: {} finding(s)", total);
    eprintln!("elapsed={:?}", t0.elapsed());
}
