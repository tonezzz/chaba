// Gold reference for rust-g-is-terminal (ref-dup-audit-rs.rs port).
pub fn is_terminal(column: &str, rel: &str) -> bool {
    column == "done" || rel.contains("/archive/") || rel.starts_with("card-archive/")
}
