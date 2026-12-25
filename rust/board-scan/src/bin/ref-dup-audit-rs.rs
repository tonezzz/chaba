// Rust port of scripts/board/ref-dup-audit.py (read-only).
use rayon::prelude::*;
use serde_yaml::Value;
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

fn s(v: Option<&Value>) -> String {
    match v {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

#[derive(Clone)]
struct Entry { refr: String, column: String, id: String }

fn load(p: &Path) -> Option<Value> {
    let text = fs::read_to_string(p).ok()?;
    let d = serde_yaml::from_str::<Value>(&text).ok()?;
    if !d.is_mapping() { return None; }
    if s(d.get("kind")) == "card-history-archive" { return None; }
    if d.get("id").is_none() && d.get("title").is_none() { return None; }
    Some(d)
}

fn scan(dir: &Path, prefix: &str) -> BTreeMap<String, Entry> {
    let mut out = BTreeMap::new();
    let Ok(rd) = fs::read_dir(dir) else { return out };
    let mut files: Vec<PathBuf> = rd.flatten().map(|e| e.path())
        .filter(|p| p.extension().map(|x| x == "yml").unwrap_or(false))
        .collect();
    files.sort();
    let parsed: Vec<Option<(String, Entry)>> = files.par_iter().map(|f| {
        let d = load(f)?;
        let refr = s(d.get("ref"));
        if refr.is_empty() { return None; }
        let stem = f.file_stem().unwrap().to_string_lossy().to_string();
        Some((format!("{}{}", prefix, f.file_name().unwrap().to_string_lossy()), Entry {
            refr,
            column: s(d.get("column")),
            id: {
                let i = s(d.get("id"));
                if i.is_empty() { stem } else { i }
            },
        }))
    }).collect();
    for item in parsed.into_iter().flatten() {
        out.insert(item.0, item.1);
    }
    out
}

fn is_terminal(e: &Entry, rel: &str) -> bool {
    e.column == "done" || rel.contains("/archive/") || rel.starts_with("card-archive/")
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let json = args.iter().any(|a| a == "--json");
    let archive = args.iter().any(|a| a == "--archive");
    let repo = args.iter().position(|a| a == "--repo")
        .and_then(|i| args.get(i + 1)).cloned()
        .unwrap_or_else(|| "/home/tony/CascadeProjects/chaba-tony-dell".into());
    let kanban = Path::new(&repo).join("docs/ssot/kanban");
    let t0 = std::time::Instant::now();

    let cards = scan(&kanban.join("cards"), "cards/");
    let cardarch = scan(&kanban.join("card-archive"), "card-archive/");
    let mut users = cards.clone();
    users.extend(cardarch.clone()); // Python dict.update: append order
    let mut archived = BTreeMap::new();
    if archive {
        archived = scan(&kanban.join("cards/archive"), "cards/archive/");
    }
    let mut merged = users.clone();
    merged.extend(archived.clone());
    // Python {**users, **archived} iteration order: cards, card-archive,
    // then archive — each internally filename-sorted. BTreeMap would
    // interleave card-archive before cards; keep explicit order.
    let mut order: Vec<String> = Vec::new();
    order.extend(cards.keys().cloned());
    order.extend(cardarch.keys().cloned());
    order.extend(archived.keys().cloned());

    // group rels by ref
    let mut by_ref: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for rel in &order {
        let e = &merged[rel];
        by_ref.entry(e.refr.clone()).or_default().push(rel.clone());
    }

    let mut groups: Vec<(String, bool, Vec<String>)> = Vec::new();
    for (refr, mut rels) in by_ref {
        if rels.len() < 2 { continue; }
        let live: Vec<String> = rels.iter()
            .filter(|r| !is_terminal(&merged[*r], r)).cloned().collect();
        groups.push((refr, !live.is_empty(), rels));
    }

    let live_groups = groups.iter().filter(|g| g.1).count();
    if json {
        // Full parity with ref-dup-audit.py --json: groups carry ref,
        // live_involved, live rels, and per-user file/id/column/terminal.
        let groups_json: Vec<serde_json::Value> = groups.iter().map(|(refr, live_inv, rels)| {
            let live: Vec<&String> = rels.iter()
                .filter(|r| !is_terminal(&merged[*r], r)).collect();
            let users: Vec<serde_json::Value> = rels.iter().map(|r| {
                let e = &merged[r];
                serde_json::json!({
                    "file": r,
                    "id": e.id,
                    "column": e.column,
                    "terminal": is_terminal(e, r),
                })
            }).collect();
            serde_json::json!({
                "ref": refr,
                "live_involved": *live_inv,
                "live": live,
                "users": users,
            })
        }).collect();
        println!("{}", serde_json::to_string_pretty(&serde_json::json!({
            "dup_groups": groups.len(),
            "live_involved": live_groups,
            "groups": groups_json,
        })).unwrap());
    } else {
        println!("dup groups: {}  live-involved: {}", groups.len(), live_groups);
        for (refr, live_inv, rels) in &groups {
            let tag = if *live_inv { "LIVE " } else { "term " };
            let who: Vec<String> = rels.iter().map(|r| {
                let e = &merged[r];
                format!("{}({})", e.id, if e.column.is_empty() { "?" } else { &e.column })
            }).collect();
            println!("{} {}: {}", tag, refr, who.join(", "));
        }
    }
    eprintln!("elapsed={:?}", t0.elapsed());
}
