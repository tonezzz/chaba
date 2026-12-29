
#[cfg(test)]
mod heldout_ref {
    use super::*;

    #[test]
    fn test_exact_column_done() {
        assert!(is_terminal("done", "cards/x.yml"));
        assert!(!is_terminal("Done", "cards/x.yml"));
        assert!(!is_terminal("DONE", "cards/x.yml"));
        assert!(!is_terminal("done-soon", "cards/x.yml"));
        assert!(!is_terminal("almost-done", "cards/x.yml"));
        assert!(!is_terminal("", "cards/x.yml"));
    }

    #[test]
    fn test_rel_contains_archive_slash() {
        assert!(is_terminal("backlog", "cards/archive/x.yml"));
        assert!(is_terminal("doing", "sub/folder/archive/file.yml"));
        assert!(is_terminal("todo", "/archive/file.yml"));
        assert!(is_terminal("done", "cards/archive/x.yml")); // archive substring wins
    }

    #[test]
    fn test_rel_no_slash_archive_does_not_match() {
        // "archive-notes" does not match "/archive/" because of missing slashes
        assert!(!is_terminal("review", "docs/archive-notes/x.yml"));
        assert!(!is_terminal("review", "archive-file.yml"));
        assert!(!is_terminal("review", "fooarchive/bar.yml"));
    }

    #[test]
    fn test_rel_starts_with_card_archive() {
        assert!(is_terminal("doing", "card-archive/x.yml"));
        assert!(is_terminal("todo", "card-archive/sub/folder/file.yml"));
        assert!(is_terminal("", "card-archive/x.yml"));
    }

    #[test]
    fn test_rel_card_archive_not_at_start() {
        // Must be starts_with, not just contains
        assert!(!is_terminal("doing", "other/card-archive/x.yml"));
        assert!(!is_terminal("doing", "my-card-archive/x.yml"));
    }

    #[test]
    fn test_explicit_spec_examples() {
        assert!(is_terminal("done", "cards/x.yml"));
        assert!(is_terminal("backlog", "cards/archive/x.yml"));
        assert!(is_terminal("doing", "card-archive/x.yml"));
        assert!(!is_terminal("doing", "cards/x.yml"));
        assert!(!is_terminal("Done", "cards/x.yml"));
        assert!(!is_terminal("", "cards/x.yml"));
        assert!(!is_terminal("review", "docs/archive-notes/x.yml"));
    }

    #[test]
    fn test_edge_cases_empty_strings() {
        assert!(!is_terminal("", ""));
        assert!(is_terminal("done", ""));
        assert!(!is_terminal("", "cards/y.yml"));
        assert!(is_terminal("", "card-archive/y.yml"));
        assert!(is_terminal("", "foo/archive/bar.yml"));
    }
}
