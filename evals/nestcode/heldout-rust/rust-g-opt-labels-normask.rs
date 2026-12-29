
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_opt_labels_provided_case() {
        // ["A", {"id":"B","label":"Bee"}, {"label":"C"}, {"id":""}, 42, {"v":1}] -> ["A","B","C"]
        let json_val = serde_json::json!([
            "A",
            {"id": "B", "label": "Bee"},
            {"label": "C"},
            {"id": ""},
            42,
            {"v": 1}
        ]);
        let yaml_val: Value = serde_yaml::from_str(&serde_json::to_string(&json_val).unwrap()).unwrap();
        
        let result = opt_labels(&yaml_val);
        assert_eq!(result, vec!["A", "B", "C"]);
    }

    #[test]
    fn test_opt_labels_null_value() {
        let result = opt_labels(&Value::Null);
        assert_eq!(result, Vec::<String>::new());
    }

    #[test]
    fn test_opt_labels_mapping_priority() {
        // id takes precedence over label if id is non-empty
        let yaml_str = "[{\"id\": \"my_id\", \"label\": \"my_label\"}]";
        let val: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(opt_labels(&val), vec!["my_id"]);
    }

    #[test]
    fn test_opt_labels_fallback_to_label() {
        // if id is empty string or missing, fall back to label
        let yaml_str = "[{\"id\": \"\", \"label\": \"fallback_label\"}, {\"label\": \"only_label\"}]";
        let val: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(opt_labels(&val), vec!["fallback_label", "only_label"]);
    }

    #[test]
    fn test_opt_labels_both_empty_skipped() {
        // both empty -> skipped
        let yaml_str = "[{\"id\": \"\", \"label\": \"\"}, {\"id\": \"\"}, {}]";
        let val: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(opt_labels(&val), Vec::<String>::new());
    }

    #[test]
    fn test_opt_labels_non_sequence_inputs() {
        let val_num = Value::from(123);
        assert_eq!(opt_labels(&val_num), Vec::<String>::new());

        let val_map = serde_yaml::from_str("id: test").unwrap();
        assert_eq!(opt_labels(&val_map), Vec::<String>::new());

        let val_str = Value::from("just a string");
        assert_eq!(opt_labels(&val_str), Vec::<String>::new());
    }

    #[test]
    fn test_norm_ask_provided_cases() {
        assert_eq!(norm_ask("Fix: the BUG!!  Now?"), "fix the bug now");
        assert_eq!(norm_ask("  spaced   out  "), "spaced out");
        assert_eq!(norm_ask(""), "");
        assert_eq!(norm_ask("already_clean"), "already_clean");
    }

    #[test]
    fn test_norm_ask_unicode_and_symbols() {
        // \W+ matches non-word characters (anything except [a-zA-Z0-9_])
        assert_eq!(norm_ask("Hello, World! 123_456."), "hello world 123_456");
        assert_eq!(norm_ask("@#$%^&*()_+"), "_");
        assert_eq!(norm_ask("Café & Résumé?"), "café résumé");
    }

    #[test]
    fn test_norm_ask_multiple_spaces_and_newlines() {
        assert_eq!(norm_ask("line1\n\nline2\t\ttab"), "line1 line2 tab");
    }
}
