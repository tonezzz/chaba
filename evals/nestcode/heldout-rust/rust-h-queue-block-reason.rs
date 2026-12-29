
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_spec_empty_input() {
        let act = Value::Null;
        assert_eq!(queue_block_reason(&act), "");
    }

    #[test]
    fn test_spec_devin_dispatch() {
        let yaml = "type: dispatch\nexecutor: devin";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(queue_block_reason(&act), "");
    }

    #[test]
    fn test_spec_executor_manual() {
        let yaml = "executor: manual";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.executor=manual — Tony's hands"
        );
    }

    #[test]
    fn test_spec_executor_bogus() {
        let yaml = "executor: bogus";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.executor='bogus' unknown — fail-closed"
        );
    }

    #[test]
    fn test_spec_lane_manual() {
        let yaml = "lane: manual";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.lane=manual — Tony's hands"
        );
    }

    #[test]
    fn test_spec_type_manual() {
        let yaml = "type: manual";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.type=manual — human-owned"
        );
    }

    #[test]
    fn test_spec_type_cron() {
        let yaml = "type: cron";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.type='cron' — no unattended executor"
        );
    }

    #[test]
    fn test_spec_whitespace_type_treated_as_missing() {
        let yaml = "type: '   '\nexecutor: devin";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(queue_block_reason(&act), "");
    }

    #[test]
    fn test_all_valid_executors() {
        for ex in &[
            "opencode",
            "devin",
            "script",
            "manual",
            "kk_mac_local",
            "nlm_batch",
            "claude",
        ] {
            let yaml = format!("executor: {}", ex);
            let act: Value = serde_yaml::from_str(&yaml).unwrap();
            if *ex == "manual" {
                assert_eq!(
                    queue_block_reason(&act),
                    "action.executor=manual — Tony's hands"
                );
            } else {
                assert_eq!(queue_block_reason(&act), "");
            }
        }
    }

    #[test]
    fn test_all_valid_types() {
        for t in &["dispatch", "container", "script"] {
            let yaml = format!("type: {}", t);
            let act: Value = serde_yaml::from_str(&yaml).unwrap();
            assert_eq!(queue_block_reason(&act), "");
        }
    }

    #[test]
    fn test_gate_ordering_priority() {
        // Rule 1 (ex == manual) should take precedence over Rule 3 (ln == manual)
        let yaml = "executor: manual\nlane: manual";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.executor=manual — Tony's hands"
        );

        // Rule 2 (unknown executor) should take precedence over Rule 4 (typ == manual)
        let yaml = "executor: unknown_ex\ntype: manual";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.executor='unknown_ex' unknown — fail-closed"
        );

        // Rule 3 (ln == manual) should take precedence over Rule 4 (typ == manual)
        let yaml = "lane: manual\ntype: manual";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        assert_eq!(
            queue_block_reason(&act),
            "action.lane=manual — Tony's hands"
        );
    }

    #[test]
    fn test_non_mapping_types_treated_as_empty() {
        // String instead of Mapping
        let act = Value::String("some string".into());
        assert_eq!(queue_block_reason(&act), "");

        // Sequence instead of Mapping
        let act = Value::Sequence(vec![]);
        assert_eq!(queue_block_reason(&act), "");

        // Number instead of Mapping
        let act = Value::Number(42.into());
        assert_eq!(queue_block_reason(&act), "");
    }

    #[test]
    fn type_trimming_and_scalar_coercion() {
        // Number scalar for executor/lane/type converted via helper s()
        let yaml = "type: 123\nexecutor: 456";
        let act: Value = serde_yaml::from_str(yaml).unwrap();
        // type 123 -> not in served types
        assert_eq!(
            queue_block_reason(&act),
            "action.executor='456' unknown — fail-closed"
        );
    }
}
