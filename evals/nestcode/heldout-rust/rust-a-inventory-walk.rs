
#[cfg(test)]
mod heldout_ref {
    use super::*;
    use serde_yaml::Value;

    #[test]
    fn test_basic_hosts_mapping() {
        let yaml = "all:\n  hosts:\n    web1:\n    db-01:\n  vars: {}";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        // Should be sorted and deduplicated
        assert_eq!(names, vec!["db-01", "web1"]);
    }

    #[test]
    fn test_nested_hosts_and_children() {
        let yaml = "group:\n  hosts:\n    h1: {}\n  children:\n    hosts:\n      h2: {}";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        assert_eq!(names, vec!["h1", "h2"]);
    }

    #[test]
    fn test_hostname_regex_filtering() {
        // Space, exclamation mark, and starting with a dot or dash should fail HOSTNAME_OK.
        let yaml = "hosts:\n  bad name!:\n  ok_host:\n  .invalid_start:\n  -invalid_start:\n  valid_01-a.b:\n";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        // "bad name!" has spaces/punctuation, ".invalid_start" starts with dot, "-invalid_start" starts with dash.
        // Allowed: "ok_host", "valid_01-a.b"
        assert_eq!(names, vec!["ok_host", "valid_01-a.b"]);
    }

    #[test]
    fn test_non_mapping_hosts_value() {
        // "- hosts:\n    - a" -> hosts value is a Sequence not Mapping -> contributes nothing, but 'a' inside isn't a host either
        let yaml = "- hosts:\n    - a";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        assert!(names.is_empty());
    }

    #[test]
    fn test_scalar_host_keys_coercion() {
        // Numbers and booleans as keys should be converted to string form correctly
        let yaml = "hosts:\n  123:\n  true:\n  false:\n";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        // "123", "false", "true" all match HOSTNAME_OK regex ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$
        assert_eq!(names, vec!["123", "false", "true"]);
    }

    #[test]
    fn test_empty_host_names_dropped() {
        let yaml = "hosts:\n  valid_host:\n";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        assert_eq!(names, vec!["valid_host"]);
    }

    #[test]
    fn test_sequence_recursion() {
        let yaml = "seq:\n  - hosts:\n      host_in_seq:\n";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        assert_eq!(names, vec!["host_in_seq"]);
    }

    #[test]
    fn test_nested_hosts_inside_hosts_values() {
        // host config values may nest further hosts
        let yaml = "hosts:\n  outer_host:\n    hosts:\n      inner_host:\n";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        assert_eq!(names, vec!["inner_host", "outer_host"]);
    }

    #[test]
    fn test_non_mapping_document() {
        let yaml = "- item1\n- item2";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        assert!(names.is_empty());
    }

    #[test]
    fn test_empty_document() {
        let yaml = "";
        let doc: Value = serde_yaml::from_str(yaml).unwrap_or(Value::Null);
        let names = inventory_host_names(&doc);
        assert!(names.is_empty());
    }

    #[test]
    fn test_sorting_and_deduplication() {
        // Use distinct valid keys to avoid YAML mapping parser errors on duplicate keys
        let yaml = "hosts:\n  zeta:\n  alpha:\n  beta:\n";
        let doc: Value = serde_yaml::from_str(yaml).unwrap();
        let names = inventory_host_names(&doc);
        assert_eq!(names, vec!["alpha", "beta", "zeta"]);
    }
}
