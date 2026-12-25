// rust-bench: Rust port of runner-drift-rearm.py --dry-run path.
// Parse an audit-runner-tools.yml transcript -> findings JSON on stdout.
// Zero dependencies: hand-rolled matching + SHA-256 + JSON writer.
use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::io::{self, Read, Write};

// ---------- SHA-256 (public-domain style compact impl) ----------
const K: [u32; 64] = [
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
];

fn sha256(data: &[u8]) -> [u8; 32] {
    let mut h: [u32; 8] = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                            0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
    let bitlen = (data.len() as u64).wrapping_mul(8);
    let mut msg = data.to_vec();
    msg.push(0x80);
    while msg.len() % 64 != 56 { msg.push(0); }
    msg.extend_from_slice(&bitlen.to_be_bytes());
    for chunk in msg.chunks_exact(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([chunk[4*i],chunk[4*i+1],chunk[4*i+2],chunk[4*i+3]]);
        }
        for i in 16..64 {
            let s0 = w[i-15].rotate_right(7) ^ w[i-15].rotate_right(18) ^ (w[i-15] >> 3);
            let s1 = w[i-2].rotate_right(17) ^ w[i-2].rotate_right(19) ^ (w[i-2] >> 10);
            w[i] = w[i-16].wrapping_add(s0).wrapping_add(w[i-7]).wrapping_add(s1);
        }
        let (mut a,mut b,mut c,mut d,mut e,mut f,mut g,mut hh) =
            (h[0],h[1],h[2],h[3],h[4],h[5],h[6],h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let t1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh=g; g=f; f=e; e=d.wrapping_add(t1);
            d=c; c=b; b=a; a=t1.wrapping_add(t2);
        }
        h[0]=h[0].wrapping_add(a); h[1]=h[1].wrapping_add(b);
        h[2]=h[2].wrapping_add(c); h[3]=h[3].wrapping_add(d);
        h[4]=h[4].wrapping_add(e); h[5]=h[5].wrapping_add(f);
        h[6]=h[6].wrapping_add(g); h[7]=h[7].wrapping_add(hh);
    }
    let mut out = [0u8; 32];
    for i in 0..8 { out[4*i..4*i+4].copy_from_slice(&h[i].to_be_bytes()); }
    out
}

fn sha256_hex16(s: &str) -> String {
    sha256(s.as_bytes()).iter().map(|b| format!("{:02x}", b)).collect::<String>()[..16].to_string()
}

// ---------- audit transcript parsing (mirrors parse_audit) ----------
// HOST_RE: ^ok: \[([^\]]+)\] => \{
fn match_host(line: &str) -> Option<String> {
    let rest = line.strip_prefix("ok: [")?;
    let end = rest.find(']')?;
    if rest[end+1..].starts_with(" => {") {
        Some(rest[..end].to_string())
    } else { None }
}

// generic token finder: "TOKEN" then whitespace+ then capture [^"\s]+
fn find_token<'a>(line: &'a str, token: &str) -> Option<&'a str> {
    let needle = format!("\"{}", token);
    let pos = line.find(&needle)? + needle.len();
    let bytes = line.as_bytes();
    let mut i = pos;
    while i < bytes.len() && (bytes[i] as char).is_whitespace() { i += 1; }
    let start = i;
    while i < bytes.len() {
        let c = bytes[i] as char;
        if c == '"' || c.is_whitespace() { break; }
        i += 1;
    }
    if i > start { Some(&line[start..i]) } else { None }
}

fn parse_audit(text: &str) -> (BTreeMap<String, Vec<String>>, BTreeMap<String, Vec<String>>) {
    let mut actionable: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut report: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut host: Option<String> = None;
    for line in text.lines() {
        if let Some(h) = match_host(line) { host = Some(h); continue; }
        let Some(h) = &host else { continue };
        if let Some(t) = find_token(line, "DRIFT") {
            actionable.entry(h.clone()).or_default().push(format!("DRIFT {}", t));
        }
        if let Some(t) = find_token(line, "MISSING-DEST") {
            actionable.entry(h.clone()).or_default().push(format!("MISSING-DEST {}", t));
        }
        for tok in ["DRIFT-INFO", "MISSING-INFO", "UNJUDGED", "UNCATALOGED"] {
            if let Some(t) = find_token(line, tok) {
                report.entry(h.clone()).or_default().push(format!("{} {}", tok, t));
            }
        }
    }
    (actionable, report)
}

// ---------- JSON writer (minimal, sorted keys like sort_keys=True) ----------
fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

fn findings_json(findings: &BTreeMap<String, Vec<String>>) -> String {
    let mut s = String::from("{");
    for (i, (h, xs)) in findings.iter().enumerate() {
        if i > 0 { s.push(','); }
        s.push_str(&format!("\"{}\":[", json_escape(h)));
        for (j, x) in xs.iter().enumerate() {
            if j > 0 { s.push(','); }
            s.push_str(&format!("\"{}\"", json_escape(x)));
        }
        s.push(']');
    }
    s.push('}');
    s
}

fn main() -> io::Result<()> {
    let args: Vec<String> = env::args().collect();
    // --audit-file <path> --dry-run (only path benchmarked)
    let path = args.iter().position(|a| a == "--audit-file")
        .and_then(|i| args.get(i + 1)).cloned()
        .unwrap_or_else(|| args.get(1).cloned().unwrap_or_default());
    let mut text = String::new();
    fs::File::open(&path)?.read_to_string(&mut text)?;
    let (findings, report) = parse_audit(&text);

    // fingerprint over report findings (post_gaps path) — same as Python
    let fp = if report.is_empty() { String::new() } else {
        let mut flat: Vec<String> = Vec::new();
        for (h, xs) in &report { for x in xs { flat.push(format!("{}:{}", h, x)); } }
        flat.sort();
        sha256_hex16(&flat.join("|"))
    };

    let out = format!(
        "{{\"dry_run\":true,\"verify\":false,\"findings\":{},\"report_findings\":{},\"fingerprint\":\"{}\"}}\n",
        findings_json(&findings), findings_json(&report), fp);
    io::stdout().write_all(out.as_bytes())
}
