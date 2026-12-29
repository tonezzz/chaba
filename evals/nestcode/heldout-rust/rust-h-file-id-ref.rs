
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use std::fs;
    use std::sync::atomic::{AtomicUsize, Ordering};

    static COUNTER: AtomicUsize = AtomicUsize::new(0);

    fn make_temp_path(prefix: &str) -> std::path::PathBuf {
        let count = COUNTER.fetch_add(1, Ordering::SeqCst);
        let pid = std::process::id();
        let name = format!("test_{}_{}_{}.yml", prefix, pid, count);
        std::env::temp_dir().join(name)
    }

    #[test]
    fn test_file_not_found_returns_stem_only() {
        let path = make_temp_path("missing");
        // Ensure it doesn't exist
        let _ = fs::remove_file(&path);

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();
        
        assert_eq!(result.len(), 1);
        assert!(result.contains(&stem));
    }

    #[test]
    fn test_top_level_regex_match_stops_yaml_parse() {
        let path = make_temp_path("top_level");
        let content = "id: top_level_id\nref: OPS-100\n";
        fs::write(&path, content).unwrap();

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();

        let mut expected = HashSet::new();
        expected.insert(stem);
        expected.insert("top_level_id".to_string());
        expected.insert("OPS-100".to_string());

        assert_eq!(result, expected);

        let _ = fs::remove_file(&path);
    }

    #[test]
    fn test_indented_id_ignored_by_regex_falls_back_to_yaml() {
        let path = make_temp_path("indented");
        let content = "parent:\n  id: indented_id\n  ref: REF-99\n";
        fs::write(&path, content).unwrap();

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();

        let mut expected = HashSet::new();
        expected.insert(stem);

        assert_eq!(result, expected);

        let _ = fs::remove_file(&path);
    }

    #[test]
    fn test_yaml_non_mapping_returns_stem_only() {
        let path = make_temp_path("sequence");
        let content = "- item1\n- item2\n";
        fs::write(&path, content).unwrap();

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();

        let mut expected = HashSet::new();
        expected.insert(stem);

        assert_eq!(result, expected);

        let _ = fs::remove_file(&path);
    }

    #[test]
    fn test_yaml_parse_failure_returns_stem_only() {
        let path = make_temp_path("invalid_yaml");
        let content = "id: [ unclosed bracket\n  - bad yaml";
        fs::write(&path, content).unwrap();

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();

        let mut expected_ref = HashSet::new();
        expected_ref.insert(stem.clone());
        expected_ref.insert("[".to_string());

        assert_eq!(result, expected_ref);

        let _ = fs::remove_file(&path);
    }

    #[test]
    fn test_yaml_mapping_neither_id_nor_ref() {
        let path = make_temp_path("plain_mapping");
        let content = "title: Some Document\nauthor: Jane Doe\n";
        fs::write(&path, content).unwrap();

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();

        let mut expected = HashSet::new();
        expected.insert(stem);

        assert_eq!(result, expected);

        let _ = fs::remove_file(&path);
    }

    #[test]
    fn test_regex_quoted_values_and_comments() {
        let path = make_temp_path("quoted");
        let content = "id: \"quoted_id\"\nref: 'quoted_ref' # with comment\n";
        fs::write(&path, content).unwrap();

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();

        assert!(result.contains(&stem));
        assert!(result.contains("quoted_id") || result.contains("\"quoted_id\""));

        let _ = fs::remove_file(&path);
    }

    #[test]
    fn test_empty_file() {
        let path = make_temp_path("empty");
        fs::write(&path, "").unwrap();

        let result = file_id_ref(&path);
        let stem = path.file_stem().unwrap().to_string_lossy().to_string();

        let mut expected = HashSet::new();
        expected.insert(stem);

        assert_eq!(result, expected);

        let _ = fs::remove_file(&path);
    }
}
