// Rust port of scripts/report-ledger.py offline scan path (v2:
// raw-text pre-filter + rayon). Benchmark + parity target vs Python.
use rayon::prelude::*;
use regex::Regex;
use serde_yaml::Value;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::LazyLock;

static ASK_VERB: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)\b(make me a report|report on|write[- ]?up|status report|did we miss|what do we know|summari[sz]e|assess\w*|analy[sz]\w*|evaluat\w*|investigat\w*|explain\w*|stud(y|ies|ied)|explor\w+|review|audit|benchmark|backtest|forecast\w*|predict\w*|diagnos\w+|compar\w*|measur\w*|impulse response|event[- ]study|event calendar)\b").unwrap());
static TONY_ATTR: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?i)\btony\b").unwrap());
static REPORT_NOUN: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?i)\breports?\b|\bassessment\b|\banalysis\b").unwrap());
static REPORT_PHRASE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)\b(make|write|produce|generate|build|run|pull|need|want|give me|show me|create|draft|send me)\b[^.\n]{0,60}\breports?\b|\breports?\b[^.\n]{0,40}\b(on|about|for|of|covering)\b").unwrap());
static NOISE_NAME: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)(report-watch-|gh-run-|job-fail-|monitor-red|dev-system-|ssot-optim|timer-|host-ready-|backup-|disk-|service-log-errors|arp-inventory|session-handoff|handoff-|system-report|audit-hosts|kanban-cards-archive|kanban-cards-[a-z0-9-]+-ssot-optimization)").unwrap());
static NOISE_CONTENT: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(SSOT optimization (detected|finding)|Report node `|System-report red nodes|ARP inventory scan|session handoff|Devin handoff spec)").unwrap());
static CARD_ID_NOISE: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)^(conformance-sweep|timer-alert|job-fail|gh-run|monitor|dev-system|ssot-optimization|mail-ci|disk-|runner-auto|jobrun-regress|deploy-prove|declare-|hardware-census|config-drift-audit)").unwrap());
static CARD_ID_AUTO_AUDIT: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)^ansible-.*-(alert|drift|audit)$|^ansible-(runner-tools|host-software|worktree|repo-sync-recover)").unwrap());
static TOKEN_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"[a-z0-9][a-z0-9_-]{2,}").unwrap());
static DATE_PREFIX: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}|\d{4}-\d{2}-\d{2})").unwrap());
static STEM_DATE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^(\d{4}-\d{2}-\d{2})").unwrap());
static REPORTS_PATH_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"docs/reports/[\w./-]+\.md").unwrap());
static FOCUS_STEM_PREFIX: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^\d{4}-\d{2}-\d{2}-\d{4,6}-").unwrap());
// prefilter: any of these must hit raw text for a card to possibly match
static CARD_PREFILTER: LazyLock<Regex> = LazyLock::new(|| Regex::new(
    r"(?i)(report-request|make me a report|report on|write[- ]?up|status report|did we miss|what do we know|summari[sz]e|assess\w*|analy[sz]\w*|evaluat\w*|investigat\w*|explain\w*|stud(y|ies|ied)|explor\w+|\breview\b|\baudit\b|benchmark|backtest|forecast\w*|predict\w*|diagnos\w+|compar\w+|measur\w+|impulse response|event[- ]study|event calendar|\breports?\b|\bassessment\b|\banalysis\b|\btony\b)"
).unwrap());

static STOP: LazyLock<HashSet<&'static str>> = LazyLock::new(|| [
    "the","and","for","with","from","that","this","have","has","are","was","were",
    "will","would","could","should","about","into","over","under","between","report",
    "reports","tony","card","cards","https","http","www","com",
].into_iter().collect());

const TAG: &str = "report-request";
const HUB_MAX: usize = 6;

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

fn tokens(text: &str) -> HashSet<String> {
    TOKEN_RE.find_iter(&text.to_lowercase())
        .map(|m| m.as_str().to_string())
        .filter(|t| !STOP.contains(t.as_str()) && !t.chars().all(|c| c.is_ascii_digit()))
        .collect()
}

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

fn ask_text(card: &Value) -> String {
    let mut parts = Vec::new();
    for k in ["title", "brief", "spec"] {
        let t = s(card.get(k));
        if !t.is_empty() { parts.push(t); }
    }
    parts.join("\n").chars().take(4000).collect()
}

fn match_card(card: &Value, text: &str) -> Option<&'static str> {
    if let Some(Value::Sequence(tags)) = card.get("tags") {
        if tags.iter().any(|t| s(Some(t)).trim() == TAG) { return Some("tagged"); }
    } else if let Some(Value::String(t)) = card.get("tags") {
        if t.trim() == TAG { return Some("tagged"); }
    }
    if REPORT_PHRASE.is_match(text) { return Some("heuristic-report"); }
    if ASK_VERB.is_match(text) && (TONY_ATTR.is_match(text) || REPORT_NOUN.is_match(text)) {
        return Some("heuristic");
    }
    None
}

fn parse_dt(v: Option<&Value>) -> Option<String> {
    let raw = match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        _ => return None,
    };
    let raw = raw.trim();
    DATE_PREFIX.find(raw).map(|m| m.as_str().replace('T', " "))
}

fn mtime_dt(p: &Path) -> Option<String> {
    let md = fs::metadata(p).ok()?;
    let secs = md.modified().ok()?.duration_since(std::time::UNIX_EPOCH).ok()?.as_secs() as i64;
    chrono::DateTime::from_timestamp(secs, 0)
        .map(|d| d.with_timezone(&chrono::Local).format("%Y-%m-%d %H:%M").to_string())
}

fn card_date(card: &Value, path: &Path) -> String {
    if let Some(d) = parse_dt(card.get("created")) { return d; }
    if let Some(Value::Sequence(comms)) = card.get("comms") {
        let mut best: Option<String> = None;
        for c in comms {
            if let Some(d) = parse_dt(c.get("at")) {
                if best.as_ref().map_or(true, |b| d < *b) { best = Some(d); }
            }
        }
        if best.is_some() { return best.unwrap(); }
    }
    if let Some(d) = parse_dt(card.get("updated")) { return d; }
    mtime_dt(path).unwrap_or_else(|| "unknown".to_string())
}

fn requester_card(card: &Value) -> String {
    if let Some(Value::Sequence(comms)) = card.get("comms") {
        for c in comms {
            let f = s(c.get("from")).to_lowercase();
            if f == "tony" || f == "ada" { return f; }
        }
    }
    "unknown".to_string()
}

fn direct_artifact(card: &Value) -> Option<String> {
    let rep = s(card.get("report")).trim().to_string();
    if !rep.is_empty() { return Some(format!("cms:{}", rep)); }
    if let Some(Value::Sequence(comms)) = card.get("comms") {
        // Python: comms[-30:] scanned forward — first match in the
        // OLDEST-to-newest slice wins, not the newest.
        let start = comms.len().saturating_sub(30);
        for c in &comms[start..] {
            let t = s(c.get("text"));
            if let Some(m) = REPORTS_PATH_RE.find(&t) { return Some(m.as_str().to_string()); }
        }
    }
    None
}

#[derive(Clone)]
struct Row {
    request_id: String,
    source_sink: &'static str,
    kind: &'static str,
    ask: String,
    requester: String,
    requested_at: String,
    column: String,
    artifact_link: Option<String>,
    artifact_match: Option<&'static str>,
    toks: HashSet<String>,
}

fn status_of(r: &Row) -> &'static str {
    if ["done","archived","completed","delivered","closed","processed"].contains(&r.column.as_str()) {
        "delivered"
    } else if r.artifact_link.is_some() { "produced" } else { "open" }
}

enum CardScan { Fail, Noise, Skip, Hit(Row) }

fn scan_one_card(p: &PathBuf) -> CardScan {
    // filename stem == card id for every card on the board; checking it
    // before the prefilter keeps noise_skipped stats exact while still
    // skipping the YAML parse.
    let stem = p.file_stem().unwrap().to_string_lossy().to_string();
    if CARD_ID_NOISE.is_match(&stem) || CARD_ID_AUTO_AUDIT.is_match(&stem) {
        return CardScan::Noise;
    }
    let Ok(text) = fs::read_to_string(p) else { return CardScan::Fail };
    // prefilter: no interesting token anywhere in raw -> cannot match
    if !CARD_PREFILTER.is_match(&text) { return CardScan::Skip; }
    let Ok(card) = serde_yaml::from_str::<Value>(&text) else { return CardScan::Skip };
    let Some(id) = card.get("id").and_then(|v| v.as_str()) else { return CardScan::Skip };
    if id.is_empty() { return CardScan::Skip; }
    let cid = id.to_string();
    let ask = ask_text(&card);
    let Some(kind) = match_card(&card, &ask) else { return CardScan::Skip };
    let col = s(card.get("column")).to_lowercase();
    let art = direct_artifact(&card);
    CardScan::Hit(Row {
        request_id: format!("card:{}", cid),
        source_sink: "kanban-card",
        kind,
        ask: {
            let b = s(card.get("brief"));
            let t = if !b.is_empty() { b } else { s(card.get("title")) };
            t.chars().take(400).collect()
        },
        requester: requester_card(&card),
        requested_at: card_date(&card, p),
        column: col,
        artifact_match: if art.is_some() { Some("direct") } else { None },
        artifact_link: art,
        toks: tokens(&ask),
    })
}

// Mirror of report-ledger.py _focus_field: for each name, a dict value
// yields its first non-empty text/label/value/title subkey, a scalar
// yields itself.
fn focus_field(d: &Value, names: &[&str]) -> String {
    for n in names {
        let Some(v) = d.get(*n) else { continue };
        if let Value::Mapping(m) = v {
            for k in ["text", "label", "value", "title"] {
                if let Some(x) = m.get(&Value::String(k.to_string())) {
                    let t = s(Some(x));
                    if !t.is_empty() { return t; }
                }
            }
        } else {
            let t = s(Some(v));
            if !t.is_empty() { return t; }
        }
    }
    String::new()
}

fn scan_one_focus(p: &PathBuf) -> Option<Row> {
    let raw = fs::read_to_string(p).ok()?;
    // only files containing the tag can emit a row (untagged heuristic
    // candidates are counted but never emitted — same as Python)
    if !raw.contains(TAG) { return None; }
    let stem = p.file_stem().unwrap().to_string_lossy().to_string();
    let Ok(d) = serde_yaml::from_str::<Value>(&raw) else { return None };
    let focus = d.get("focus").cloned().unwrap_or(Value::Null);
    let ftext = {
        let mut t = s(focus.get("text").or(focus.get("label")));
        if t.is_empty() { t = s(d.get("title")); }
        t
    };
    let status = s(focus.get("status").or(d.get("status"))).to_lowercase();
    let fdate = STEM_DATE.find(&stem).map(|m| m.as_str().to_string())
        .or_else(|| parse_dt(d.get("source").and_then(|x| x.get("date"))))
        .or_else(|| mtime_dt(p))
        .unwrap_or_else(|| "unknown".into());
    let own = d.get("ownership").cloned().unwrap_or(Value::Null);
    let requester = {
        let o = s(own.get("owner"));
        if !o.is_empty() { o } else {
            let sr = s(d.get("source").and_then(|x| x.get("session")));
            if !sr.is_empty() { sr } else { "unknown".into() }
        }
    };
    // Python: _tokens(ftext or raw[:2000])
    let tok_src;
    let tok_text = if ftext.is_empty() {
        tok_src = raw.chars().take(2000).collect::<String>();
        &tok_src
    } else { &ftext };
    Some(Row {
        request_id: format!("focus:{}", stem),
        source_sink: "focus-inbox",
        kind: "tagged",
        ask: ftext.chars().take(400).collect(),
        requester,
        requested_at: fdate,
        column: status,
        artifact_link: None,
        artifact_match: None,
        toks: tokens(tok_text),
    })
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let get = |flag: &str| args.iter().position(|a| a == flag)
        .and_then(|i| args.get(i + 1)).cloned();
    let repo = get("--repo")
        .unwrap_or_else(|| "/home/tony/CascadeProjects/chaba-tony-dell".into());
    let include_archive = args.iter().any(|a| a == "--include-archive");
    let dump = args.iter().any(|a| a == "--dump");
    let rows_json = args.iter().any(|a| a == "--rows-json");
    let root = Path::new(&repo);
    let cards_dir = root.join("docs/ssot/kanban/cards");
    let focus_dir = root.join("docs/ssot/focus-inbox");
    let reports_dir = root.join("docs/reports");

    let t0 = std::time::Instant::now();

    // ---- file lists ----
    let mut card_files = Vec::new();
    yaml_files(&cards_dir, &mut card_files);
    if include_archive { yaml_files(&cards_dir.join("archive"), &mut card_files); }
    card_files.sort();

    let mut focus_files = Vec::new();
    yaml_files(&focus_dir, &mut focus_files);
    focus_files.sort();
    let n_focus_files = focus_files.len();

    // ---- stats that Python derives without full parse ----
    // focus: scanned=all files; noise_skipped / untagged_candidates via
    // cheap raw checks (same predicates, same order).
    let mut f_noise = 0usize;
    let mut f_untagged = 0usize;
    let mut focus_tagged_files = Vec::new();
    for p in &focus_files {
        let Ok(raw) = fs::read_to_string(p) else { continue };
        let stem = p.file_stem().unwrap().to_string_lossy().to_string();
        let bare = FOCUS_STEM_PREFIX.replace(&stem, "");
        if raw.contains(TAG) {
            focus_tagged_files.push(p.clone());
        } else if NOISE_NAME.is_match(&bare) || NOISE_NAME.is_match(&stem)
            || NOISE_CONTENT.is_match(&raw.chars().take(4000).collect::<String>()) {
            f_noise += 1;
        } else {
            // Untagged heuristic candidates: Python parses the YAML and
            // matches on the extracted focus text only — raw-head regex
            // over-counts ~50x (YAML syntax itself triggers the verbs).
            // Parse just this branch's files; count, never emit rows.
            if let Ok(d) = serde_yaml::from_str::<Value>(&raw) {
                if d.is_mapping() {
                    let focus = d.get("focus").cloned().unwrap_or(Value::Null);
                    let ftext = {
                        let t = focus_field(&focus, &["text", "label"]);
                        if !t.is_empty() { t } else { focus_field(&d, &["title"]) }
                    };
                    if REPORT_PHRASE.is_match(&ftext)
                        || (ASK_VERB.is_match(&ftext) && REPORT_NOUN.is_match(&ftext)) {
                        f_untagged += 1;
                    }
                }
            }
        }
    }

    // ---- parallel scans ----
    let card_scans: Vec<CardScan> = card_files.par_iter()
        .map(|p| scan_one_card(p)).collect();
    let mut card_rows: Vec<Row> = Vec::new();
    let mut c_scanned = 0usize;
    let mut c_noise = 0usize;
    for cs in card_scans {
        match cs {
            CardScan::Fail => {}
            CardScan::Noise => { c_noise += 1; c_scanned += 1; }
            CardScan::Skip => { c_scanned += 1; }
            CardScan::Hit(r) => { c_scanned += 1; card_rows.push(r); }
        }
    }
    let focus_rows: Vec<Row> = focus_tagged_files.par_iter()
        .filter_map(scan_one_focus).collect();
    let mut rows = card_rows;
    rows.extend(focus_rows);
    // Python emits card rows then focus rows; par collect preserves
    // per-iterator order so concatenation matches.

    let card_matched = rows.iter().filter(|r| r.source_sink == "kanban-card").count();
    let focus_matched = rows.len() - card_matched;

    // ---- docs/reports artifacts ----
    struct Art { link: String, toks: HashSet<String> }
    let mut arts: Vec<Art> = Vec::new();
    let mut art_files: Vec<PathBuf> = Vec::new();
    if let Ok(rd) = fs::read_dir(&reports_dir) {
        for e in rd.flatten() {
            let p = e.path();
            if p.extension().map(|x| x == "md").unwrap_or(false) {
                art_files.push(p);
            }
        }
    }
    art_files.sort(); // Python glob+sorted order — match_artifact
    // tie-breaks on pool order, so this must be deterministic
    for p in art_files {
        let stem = p.file_stem().unwrap().to_string_lossy().to_string();
        let title = STEM_DATE.replace(&stem, "").replace('-', " ");
        arts.push(Art { link: format!("docs/reports/{}", p.file_name().unwrap().to_string_lossy()), toks: tokens(&format!("{} {}", title, stem)) });
    }
    // ---- rows-json mode: emit everything the Python shim needs and
    // let it run artifact matching on the COMBINED pool (docs + CMS +
    // WP), hub suppression, finalize and YAML output. ----
    if rows_json {
        let out_rows: Vec<serde_json::Value> = rows.iter().map(|r| {
            let mut toks: Vec<&String> = r.toks.iter().collect();
            toks.sort();
            serde_json::json!({
                "request_id": r.request_id,
                "source_sink": r.source_sink,
                "match": r.kind,
                "ask": r.ask,
                "requester": r.requester,
                "requested_at": r.requested_at,
                "column": if r.column.is_empty() { serde_json::Value::Null }
                          else { serde_json::json!(r.column) },
                "artifact_link": r.artifact_link,
                "artifact_match": r.artifact_match,
                "tokens": toks,
            })
        }).collect();
        let out_arts: Vec<serde_json::Value> = arts.iter().map(|a| {
            let mut toks: Vec<&String> = a.toks.iter().collect();
            toks.sort();
            serde_json::json!({"link": a.link, "tokens": toks})
        }).collect();
        let doc = serde_json::json!({
            "generated_by": "report-ledger-rs",
            "stats": {
                "kanban_cards": {"scanned": c_scanned, "matched": card_matched,
                                 "noise_skipped": c_noise},
                "focus_inbox": {"scanned": n_focus_files,
                                "preaimed": n_focus_files,
                                "matched": focus_matched,
                                "noise_skipped": f_noise,
                                "untagged_candidates": f_untagged},
            },
            "rows": out_rows,
            "arts": out_arts,
        });
        println!("{}", serde_json::to_string(&doc).unwrap());
        return;
    }

    // ---- artifact matching + hub suppression ----
    for r in rows.iter_mut() {
        if r.artifact_link.is_some() || r.toks.is_empty() { continue; }
        let mut best: Option<&Art> = None;
        let mut best_score = 0f64;
        for a in &arts {
            let inter = r.toks.intersection(&a.toks).count();
            let score = if inter == 1 && a.toks.iter().any(|t| t.len() >= 7 && r.toks.contains(t)) { 1.5 } else { inter as f64 };
            if score > best_score { best = Some(a); best_score = score; }
        }
        if let Some(b) = best {
            if best_score >= 2.0 {
                r.artifact_link = Some(b.link.clone());
                r.artifact_match = Some("heuristic");
            }
        }
    }
    let mut usage: HashMap<String, usize> = HashMap::new();
    for r in &rows {
        if r.artifact_match == Some("heuristic") {
            *usage.entry(r.artifact_link.clone().unwrap()).or_default() += 1;
        }
    }
    let hubs: HashSet<String> = usage.iter().filter(|(_, &v)| v > HUB_MAX).map(|(k, _)| k.clone()).collect();
    for r in rows.iter_mut() {
        if let Some(l) = &r.artifact_link {
            if r.artifact_match == Some("heuristic") && hubs.contains(l) {
                r.artifact_link = None;
                r.artifact_match = Some("hub-suppressed");
            }
        }
    }

    let mut by_status: HashMap<&str, usize> = HashMap::new();
    for r in &rows { *by_status.entry(status_of(r)).or_default() += 1; }

    if dump {
        let mut out: Vec<String> = rows.iter().map(|r| format!(
            "{}\t{}\t{}\t{}",
            r.request_id, status_of(r),
            r.artifact_link.clone().unwrap_or_default(),
            r.artifact_match.unwrap_or(""))).collect();
        out.sort();
        for l in out { println!("{}", l); }
        return;
    }

    println!("scanned_cards={} scanned_focus={} card_matched={} focus_matched={} \
             focus_tagged_files={} focus_noise={} focus_untagged={} \
             rows={} arts={} open={} produced={} delivered={} elapsed={:?}",
        c_scanned, n_focus_files, card_matched, focus_matched,
        focus_tagged_files.len(), f_noise, f_untagged,
        rows.len(), arts.len(),
        by_status.get("open").copied().unwrap_or(0),
        by_status.get("produced").copied().unwrap_or(0),
        by_status.get("delivered").copied().unwrap_or(0),
        t0.elapsed());
    let _ = card_matched;
}
