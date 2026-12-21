//! Python-compatible whitespace helpers (`str.isspace`, `str.strip`, `str.split`).

pub fn py_isspace(ch: char) -> bool {
    ch.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&ch)
}

pub fn py_strip(text: &str) -> &str {
    text.trim_matches(py_isspace)
}

pub fn py_split_whitespace(text: &str) -> Vec<&str> {
    text.split(py_isspace).filter(|part| !part.is_empty()).collect()
}

/// `get_text(" ", strip=True)`-style normalization over collected text nodes.
pub fn join_text(parts: &[String]) -> String {
    py_split_whitespace(&parts.join(" ")).join(" ")
}
