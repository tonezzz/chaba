
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_backlog_and_doing_with_blocked_by() {
        let yaml_str = "
- id: 'card-1'
  column: backlog
  blocked_by: ['card-x']
- id: 42
  column: doing
  blocked_by:
    task: 123
- id: 'card-3'
  column: done
  blocked_by: ['card-1']
";
        let cards: Vec<Value> = serde_yaml::from_str(yaml_str).unwrap();
        let result = pending_blocked_by(&cards);

        assert_eq!(result.len(), 2);
        assert_eq!(result[0].0, "card-1");
        assert_eq!(result[0].1, Value::Sequence(vec![Value::String("card-x".to_string())]));

        assert_eq!(result[1].0, "42");
        let mut expected_map = serde_yaml::Mapping::new();
        expected_map.insert(Value::String("task".to_string()), Value::Number(123.into()));
        assert_eq!(result[1].1, Value::Mapping(expected_map));
    }

    #[test]
    fn test_skipped_conditions() {
        let yaml_str = "
- id: 'card-no-bb'
  column: backlog
- id: 'card-null-bb'
  column: doing
  blocked_by: ~
- id: 'card-wrong-col'
  column: review
  blocked_by: 'card-1'
- 'not a mapping'
";
        let cards: Vec<Value> = serde_yaml::from_str(yaml_str).unwrap();
        let result = pending_blocked_by(&cards);

        assert!(result.is_empty());
    }

    #[test]
    fn test_id_edge_cases() {
        let yaml_str = "
- column: backlog
  blocked_by: 'some-blocker'
- id: ''
  column: doing
  blocked_by: 99
- id: true
  column: backlog
  blocked_by: 'b'
";
        let cards: Vec<Value> = serde_yaml::from_str(yaml_str).unwrap();
        let result = pending_blocked_by(&cards);

        assert_eq!(result.len(), 3);
        assert_eq!(result[0].0, "?");
        assert_eq!(result[1].0, "?");
        assert_eq!(result[2].0, "true");
    }

    #[test]
    fn test_value_cloning_and_ownership() {
        let yaml_str = "
- id: 'seq-card'
  column: backlog
  blocked_by:
    - a
    - b
";
        let cards: Vec<Value> = serde_yaml::from_str(yaml_str).unwrap();
        let result = pending_blocked_by(&cards);

        assert_eq!(result.len(), 1);
        let blocked_by_val = &result[0].1;
        
        // Verify it equals the input's blocked_by precisely
        let expected = Value::Sequence(vec![
            Value::String("a".to_string()),
            Value::String("b".to_string()),
        ]);
        assert_eq!(*blocked_by_val, expected);
    }
}
