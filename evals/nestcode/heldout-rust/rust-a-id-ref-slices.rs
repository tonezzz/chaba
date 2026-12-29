
#[cfg(test)]
mod heldout_ref {
    use super::*;

    #[test]
    fn test_basic_id_and_ref() {
        let text = "id: foo\nref: OPS-9\n";
        let results = id_ref_values(text);
        assert_eq!(results, vec!["foo", "OPS-9"]);

        let owned = id_ref_owned(text);
        assert_eq!(owned, vec!["foo", "OPS-9"]);
    }

    #[test]
    fn test_anchoring_and_indentation() {
        // Indented lines should fail the '^' anchor
        let text = "  - id: nested\n\tref: indented\nid: valid\n";
        let results = id_ref_values(text);
        assert_eq!(results, vec!["valid"]);
    }

    #[test]
    fn test_quoted_values() {
        // The regex skips a leading quote via ['"]? and the capture class
        // excludes quotes/spaces/hashes, effectively stripping matching quotes.
        let text = "ref: 'quoted-val'\nid: \"double-quoted\"\n";
        let results = id_ref_values(text);
        assert_eq!(results, vec!["quoted-val", "double-quoted"]);
    }

    #[test]
    fn test_comments_and_spaces() {
        let text = "id: a # comment\nref: b\nid    :    spaced    # comment\n";
        let results = id_ref_values(text);
        assert_eq!(results, vec!["a", "b", "spaced"]);
    }

    #[test]
    fn test_empty_and_whitespace_only() {
        assert!(id_ref_values("").is_empty());
        assert!(id_ref_values("   \n\t\n").is_empty());
        assert!(id_ref_owned("").is_empty());
    }

    #[test]
    fn test_lifetime_borrow_guarantee() {
        // Verify that the returned &str borrows directly from the input text
        // and remains valid as long as the input text is alive.
        let input = String::from("id: dynamic-lifetime-test");
        let borrowed_slice: Vec<&str> = id_ref_values(&input);
        assert_eq!(borrowed_slice.len(), 1);
        
        // Ensure the pointer of the captured slice points inside the input string's buffer
        let input_ptr = input.as_ptr() as usize;
        let slice_ptr = borrowed_slice[0].as_ptr() as usize;
        assert!(slice_ptr >= input_ptr);
        assert!(slice_ptr < input_ptr + input.len());
    }

    #[test]
    fn test_multiline_behavior() {
        let text = "\
# Header comment
id: first-id
some random text line
ref: second-ref
  id: ignored-nested
id:third-id
";
        let results = id_ref_values(text);
        assert_eq!(results, vec!["first-id", "second-ref", "third-id"]);
    }

    #[test]
    fn test_unmatched_prefixes() {
        let text = "ident: not-an-id\nreference: not-a-ref\nide: wrong\nre: also-wrong\n";
        let results = id_ref_values(text);
        assert!(results.is_empty());
    }
}
