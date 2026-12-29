
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_spec_examples() {
        // "2026-12-23 16:00" -> "2026-12-23 16:00:00"
        let v1 = Value::String("2026-12-23 16:00".to_string());
        assert_eq!(parse_ts(Some(&v1)), Some("2026-12-23 16:00:00".to_string()));

        // "2026-12-23T16:00:00+07:00" -> "2026-12-23 16:00:00" (trailing tz dropped by 19-char cut)
        let v2 = Value::String("2026-12-23T16:00:00+07:00".to_string());
        assert_eq!(parse_ts(Some(&v2)), Some("2026-12-23 16:00:00".to_string()));

        // "2026-12-23" -> "2026-12-23 00:00:00"
        let v3 = Value::String("2026-12-23".to_string());
        assert_eq!(parse_ts(Some(&v3)), Some("2026-12-23 00:00:00".to_string()));

        // "not a date" -> None
        let v4 = Value::String("not a date".to_string());
        assert_eq!(parse_ts(Some(&v4)), None);

        // Value::from(20261223) -> None (no dashes)
        let v5 = Value::from(20261223);
        assert_eq!(parse_ts(Some(&v5)), None);

        // None -> None
        assert_eq!(parse_ts(None), None);
    }

    #[test]
    fn test_type_extractions() {
        // String -> cloned
        let val_str = Value::String("2025-01-01 12:00:00".to_string());
        assert_eq!(parse_ts(Some(&val_str)), Some("2025-01-01 12:00:00".to_string()));

        // Number -> to_string (valid number format with dashes if possible, though numbers don't have dashes)
        let val_num = Value::from(12345);
        assert_eq!(parse_ts(Some(&val_num)), None);

        // Bool -> to_string ("true" / "false")
        let val_bool = Value::Bool(true);
        assert_eq!(parse_ts(Some(&val_bool)), None);

        // Unsupported types (Sequence, Mapping, Null) -> None
        let val_seq = Value::Sequence(vec![]);
        assert_eq!(parse_ts(Some(&val_seq)), None);

        let val_map = Value::Mapping(serde_yaml::Mapping::new());
        assert_eq!(parse_ts(Some(&val_map)), None);

        let val_null = Value::Null;
        assert_eq!(parse_ts(Some(&val_null)), None);
    }

    #[test]
    fn test_accepted_shapes() {
        // "YYYY-MM-DD HH:MM:SS"
        let s1 = Value::String("2024-05-12 08:30:45".to_string());
        assert_eq!(parse_ts(Some(&s1)), Some("2024-05-12 08:30:45".to_string()));

        // "YYYY-MM-DD HH:MM" (minute padding)
        let s2 = Value::String("2024-05-12 08:30".to_string());
        assert_eq!(parse_ts(Some(&s2)), Some("2024-05-12 08:30:00".to_string()));

        // "YYYY-MM-DD" (date-only)
        let s3 = Value::String("2024-05-12".to_string());
        assert_eq!(parse_ts(Some(&s3)), Some("2024-05-12 00:00:00".to_string()));

        // "YYYY-MM-DDTHH:MM:SS" (T separator)
        let s4 = Value::String("2024-05-12T08:30:45".to_string());
        assert_eq!(parse_ts(Some(&s4)), Some("2024-05-12 08:30:45".to_string()));

        // "YYYY-MM-DDTHH:MM" (T separator + minute padding)
        let s5 = Value::String("2024-05-12T08:30".to_string());
        assert_eq!(parse_ts(Some(&s5)), Some("2024-05-12 08:30:00".to_string()));
    }

    #[test]
    fn test_truncation_behavior() {
        // Strings longer than 19 chars should be truncated to first 19 chars before processing
        // "2026-12-23 16:00:00extra" -> truncated to "2026-12-23 16:00:00"
        let s = Value::String("2026-12-23 16:00:00extra_junk_here".to_string());
        assert_eq!(parse_ts(Some(&s)), Some("2026-12-23 16:00:00".to_string()));

        // Truncation from 16 chars with timezone/extra: "2026-12-23 16:00Z" -> len 17, wait:
        // Let's check "2026-12-23 16:00Z" (len 17). Truncated to 19 is itself (len 17).
        // Len 17 is invalid length (not 10, not 19, and not 16 for padding). Should return None.
        let s_len17 = Value::String("2026-12-23 16:00Z".to_string());
        assert_eq!(parse_ts(Some(&s_len17)), None);

        // "2026-12-23T16:00Z" -> len 17, returns None.
        // What about "2026-12-23 16:0" -> len 15, returns None.
    }

    #[test]
    fn test_loose_digit_and_separator_validation() {
        // Bad year digits
        assert_eq!(parse_ts(Some(&Value::String("20A6-12-23 16:00:00".to_string()))), None);
        // Bad month digits
        assert_eq!(parse_ts(Some(&Value::String("2026-1X-23 16:00:00".to_string()))), None);
        // Bad day digits
        assert_eq!(parse_ts(Some(&Value::String("2026-12-2X 16:00:00".to_string()))), None);

        // Missing hyphens at index 4 and 7
        assert_eq!(parse_ts(Some(&Value::String("2026/12/23 16:00:00".to_string()))), None);
        assert_eq!(parse_ts(Some(&Value::String("202612-23 16:00:00".to_string()))), None);

        // Bad time digits or colons when length is 19
        // Bad hour digits
        assert_eq!(parse_ts(Some(&Value::String("2026-12-23 1X:00:00".to_string()))), None);
        // Bad minute digits
        assert_eq!(parse_ts(Some(&Value::String("2026-12-23 16:XX:00".to_string()))), None);
        // Bad second digits
        assert_eq!(parse_ts(Some(&Value::String("2026-12-23 16:00:5X".to_string()))), None);
        // Missing colons in time
        assert_eq!(parse_ts(Some(&Value::String("2026-12-23 16-00:00".to_string()))), None);
        assert_eq!(parse_ts(Some(&Value::String("2026-12-23 16:00-00".to_string()))), None);
    }

    #[test]
    fn test_edge_lengths() {
        // Length 9 (too short for date)
        assert_eq!(parse_ts(Some(&Value::String("2026-12-2".to_string()))), None);
        // Length 11 (invalid length)
        assert_eq!(parse_ts(Some(&Value::String("2026-12-23 1".to_string()))), None);
        // Empty string
        assert_eq!(parse_ts(Some(&Value::String("".to_string()))), None);
    }
}
