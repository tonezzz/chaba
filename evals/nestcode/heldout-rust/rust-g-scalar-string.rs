
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_is_iso_t_valid() {
        // Valid ISO timestamp with 'T' at index 10 and ascii digit at 0
        assert!(is_iso_t("2026-12-29T16:00:00"));
        assert!(is_iso_t("0000-00-00T00:00:00Z"));
    }

    #[test]
    fn test_is_iso_t_edge_cases() {
        // Too short (len <= 10)
        assert!(!is_iso_t("2026-12-29"));
        assert!(!is_iso_t("2026-12-2"));

        // Wrong byte at index 4 or 7 (not '-')
        assert!(!is_iso_t("2026/12-29T16:00:00"));
        assert!(!is_iso_t("2026-12/29T16:00:00"));

        // Wrong byte at index 10 (not 'T')
        assert!(!is_iso_t("2026-12-29 16:00:00"));
        assert!(!is_iso_t("2026-12-29X16:00:00"));

        // First byte not an ascii digit
        assert!(!is_iso_t("a26-12-29T16:00:00"));
        assert!(!is_iso_t("-026-12-29T16:00:00"));
    }

    #[test]
    fn test_scalar_string_ts_keys_conversion() {
        let val = Value::String("2026-12-29T16:00:00".to_string());

        // Test every key in TS_KEYS
        for key in &TS_KEYS {
            let res = scalar_string(&val, Some(key));
            assert_eq!(res, "2026-12-29 16:00:00", "Failed for key: {}", key);
        }
    }

    #[test]
    fn test_scalar_string_non_ts_keys() {
        let val = Value::String("2026-12-29T16:00:00".to_string());

        // Under non-TS_KEYS (e.g. "text", "at" misspelled, None), should remain unchanged
        assert_eq!(scalar_string(&val, Some("text")), "2026-12-29T16:00:00");
        assert_eq!(scalar_string(&val, Some("timestamp")), "2026-12-29T16:00:00");
        assert_eq!(scalar_string(&val, None), "2026-12-29T16:00:00");
    }

    #[test]
    fn test_scalar_string_already_spaced() {
        let val = Value::String("2026-12-29 16:00:00".to_string());
        // Even under a TS_KEY, if it doesn't match is_iso_t (index 10 is ' ' not 'T'), it stays unchanged
        assert_eq!(scalar_string(&val, Some("at")), "2026-12-29 16:00:00");
    }

    #[test]
    fn test_scalar_string_short_string() {
        let val = Value::String("2026-12-29".to_string());
        assert_eq!(scalar_string(&val, Some("at")), "2026-12-29");
    }

    #[test]
    fn test_scalar_string_other_types() {
        // Value::Number
        let num_val = Value::from(42);
        assert_eq!(scalar_string(&num_val, Some("at")), "42");

        let float_val = Value::from(3.14);
        assert_eq!(scalar_string(&float_val, None), "3.14");

        // Value::Bool
        let bool_true = Value::Bool(true);
        assert_eq!(scalar_string(&bool_true, Some("created")), "true");

        let bool_false = Value::Bool(false);
        assert_eq!(scalar_string(&bool_false, None), "false");

        // Value::Null
        let null_val = Value::Null;
        assert_eq!(scalar_string(&null_val, Some("at")), "");
        assert_eq!(scalar_string(&null_val, None), "");

        // Other variants like Sequence or Mapping should return String::new()
        let seq_val = Value::Sequence(vec![Value::from(1)]);
        assert_eq!(scalar_string(&seq_val, Some("at")), "");

        let map_val = Value::Mapping(serde_yaml::Mapping::new());
        assert_eq!(scalar_string(&map_val, None), "");
    }
}
