// Gold reference for rust-a-id-ref-slices (board-invariants-rs.rs
// IDREF_RE port — zero-copy lifetime case).
use regex::Regex;
use std::sync::LazyLock;

static IDREF_RE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r##"(?m)^(?:id|ref)[ \t]*:[ \t]*['"]?([^\s'"#]+)"##).unwrap()
});

/// Return all id:/ref: scalar captures as &str slices borrowed from
/// `text` — zero allocation per capture.
pub fn id_ref_values<'a>(text: &'a str) -> Vec<&'a str> {
    IDREF_RE
        .captures_iter(text)
        .filter_map(|c| c.get(1))
        .map(|m| m.as_str())
        .collect()
}

/// Owned convenience wrapper.
pub fn id_ref_owned(text: &str) -> Vec<String> {
    id_ref_values(text).into_iter().map(|s| s.to_string()).collect()
}
