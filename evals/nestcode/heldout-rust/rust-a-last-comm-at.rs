
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_spec_example_case() {
        let yaml_str = "\
comms:
  - at: \"2026-01-01 10:00\"
  - at: \"2026-01-03T09:30:00\"
  - at: \"garbage\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), Some("2026-01-03 09:30:00".to_string()));
    }

    #[test]
    fn test_all_garbage_returns_none() {
        let yaml_str = "\
comms:
  - at: \"garbage1\"
  - at: \"not-a-date\"
  - at: 12345
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), None);
    }

    #[test]
    fn test_empty_comms_returns_none() {
        let yaml_str = "comms: []";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), None);
    }

    #[test]
    fn test_minute_precision_padding_lexical_winner() {
        // Minute-precision "2026-02-02 08:15" padded to "2026-02-02 08:15:00"
        // beats "2026-02-02 08:14:59" lexically.
        let yaml_str = "\
comms:
  - at: \"2026-02-02 08:14:59\"
  - at: \"2026-02-02 08:15\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), Some("2026-02-02 08:15:00".to_string()));
    }

    #[test]
    fn test_missing_comms_key() {
        let card: Value = serde_yaml::from_str("other_key: value").unwrap();
        assert_eq!(last_comm_at(&card), None);
    }

    #[test]
    fn test_non_sequence_comms() {
        let card: Value = serde_yaml::from_str("comms: \"not a sequence\"").unwrap();
        assert_eq!(last_comm_at(&card), None);
    }

    #[test]
    fn test_non_mapping_comm_elements() {
        let yaml_str = "\
comms:
  - \"just a string comm\"
  - 42
  - at: \"2026-01-01 12:00:00\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), Some("2026-01-01 12:00:00".to_string()));
    }

    #[test]
    fn test_comm_without_at_key() {
        let yaml_str = "\
comms:
  - message: \"hello\"
  - at: \"2026-03-03 03:03:03\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), Some("2026-03-03 03:03:03".to_string()));
    }

    #[test]
    fn test_scalar_types_for_at() {
        // Number and Bool converted to string form, but won't match valid timestamps typically,
        // unless they format nicely (or test rejection).
        let yaml_str = "\
comms:
  - at: true
  - at: 20260101
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        // "true" and "20260101" are unparseable as dates, should return None
        assert_eq!(last_comm_at(&card), None);
    }

    #[test]
    fn test_date_only_normalization() {
        let yaml_str = "\
comms:
  - at: \"2025-12-25\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), Some("2025-12-25 00:00:00".to_string()));
    }

    #[test]
    fn test_t_separator_normalization() {
        let yaml_str = "\
comms:
  - at: \"2026-04-04T14:30:15\"
  - at: \"2026-04-04T14:30\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        // 14:30:15 > 14:30:00
        assert_eq!(last_comm_at(&card), Some("2026-04-04 14:30:15".to_string()));
    }

    #[test]
    fn test_truncation_to_19_chars() {
        // Strings longer than 19 chars get truncated to first 19 chars
        let yaml_str = "\
comms:
  - at: \"2026-05-05 10:20:30extra_stuff\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), Some("2026-05-05 10:20:30".to_string()));
    }

    #[test]
    fn test_invalid_date_formats() {
        let yaml_str = "\
comms:
  - at: \"26-01-01 10:00:00\"
  - at: \"2026/01/01 10:00:00\"
";
        let card: Value = serde_yaml::from_str(yaml_str).unwrap();
        assert_eq!(last_comm_at(&card), None);
    }
}
