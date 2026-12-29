
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_opt_labels_basic_and_mappings() {
        let yaml_str = r#"
        - "string_opt"
        - id: "id_val"
          label: "label_val"
        - label: "only_label"
        - id: ""
          label: "fallback_label"
        - 123
        - null
        - {}
        "#;
        let val: Value = serde_yaml::from_str(yaml_str).unwrap();
        let labels = opt_labels(&val);
        assert_eq!(
            labels,
            vec![
                "string_opt".to_string(),
                "id_val".to_string(),
                "only_label".to_string(),
                "fallback_label".to_string()
            ]
        );
    }

    #[test]
    fn test_opt_labels_non_sequence() {
        let val = Value::String("not a sequence".into());
        assert!(opt_labels(&val).is_empty());

        let num_val = Value::Number(42.into());
        assert!(opt_labels(&num_val).is_empty());
    }

    #[test]
    fn test_open_request_issues_comprehensive_cases() {
        // Covers:
        // 1. 1-option open request -> R1 line ("{card_id}: open request {rid} has {len} option(s)")
        // 2. suggested not in options -> R2 line ("{card_id}: suggested '{sug}' not in options of {rid}")
        // 3. answered request skipped
        // 4. status:"answered" skipped
        // 5. non-open with 1 option -> no findings
        // 6. dict option {"id":"x"} counts as a label
        // 7. both findings produced for a single request
        // 8. missing card id or request id defaults to empty string formatting
        // 9. missing requests sequence or non-mapping elements handled smoothly
        let card_yaml = r#"
        id: "card-123"
        requests:
          # Case 1 & 2 & 6 & 7: Open request with 1 option (dict with id) and suggested not in options (both R1 and R2)
          - id: "req-1"
            status: "open"
            answer: ""
            options:
              - id: "opt_a"
            suggested: "opt_missing"

          # Case 3: Answered request (should be skipped even if 1 option & bad suggestion)
          - id: "req-2"
            status: "open"
            answer: "some_answer"
            options:
              - "opt_a"
            suggested: "opt_missing"

          # Case 4: status: "answered" skipped
          - id: "req-3"
            status: "answered"
            answer: ""
            options:
              - "opt_a"
            suggested: "opt_missing"

          # Case 5: Non-open (e.g., status: "closed") with 1 option -> no findings
          - id: "req-4"
            status: "closed"
            answer: ""
            options:
              - "opt_a"

          # Valid open request with >= 2 options and matching suggestion -> no findings
          - id: "req-5"
            status: ""
            answer: ""
            options:
              - "opt_a"
              - "opt_b"
            suggested: "opt_a"

          # Not a mapping element in requests sequence -> skipped
          - "just a string instead of mapping"

        "#;

        let card: Value = serde_yaml::from_str(card_yaml).unwrap();
        let issues = open_request_issues(&card);

        assert_eq!(
            issues,
            vec![
                "card-123: open request req-1 has 1 option(s)".to_string(),
                "card-123: suggested 'opt_missing' not in options of req-1".to_string(),
            ]
        );
    }

    #[test]
    fn test_missing_card_id_and_request_id() {
        let card_yaml = r#"
        requests:
          - status: "open"
            answer: ""
            options:
              - "only_one"
            suggested: "bad_sug"
        "#;
        let card: Value = serde_yaml::from_str(card_yaml).unwrap();
        let issues = open_request_issues(&card);

        assert_eq!(
            issues,
            vec![
                ": open request  has 1 option(s)".to_string(),
                ": suggested 'bad_sug' not in options of ".to_string(),
            ]
        );
    }

    #[test]
    fn test_invalid_requests_field_type() {
        let card_yaml = r#"
        id: "card-999"
        requests: "not-a-sequence"
        "#;
        let card: Value = serde_yaml::from_str(card_yaml).unwrap();
        let issues = open_request_issues(&card);
        assert!(issues.is_empty());
    }

    #[test]
    fn test_request_order_preserved() {
        let card_yaml = r#"
        id: "card-order"
        requests:
          - id: "r2"
            status: "open"
            answer: ""
            options:
              - "opt1"
          - id: "r1"
            status: "open"
            answer: ""
            options:
              - "opt1"
        "#;
        let card: Value = serde_yaml::from_str(card_yaml).unwrap();
        let issues = open_request_issues(&card);

        assert_eq!(
            issues,
            vec![
                "card-order: open request r2 has 1 option(s)".to_string(),
                "card-order: open request r1 has 1 option(s)".to_string(),
            ]
        );
    }
}
