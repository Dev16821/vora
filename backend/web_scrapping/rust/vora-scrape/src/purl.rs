//! Python-compatible `urllib.parse` behavior for the parts VORA uses.
//!
//! The original Python implementation validates and normalizes URLs with
//! `urlsplit`/`urlparse`. These helpers reproduce the same observable
//! behavior (including its quirks) so the Rust engine is a drop-in
//! replacement for the recorded compatibility cases.

use crate::error::{OpError, OpResult};

#[derive(Debug, Clone, Default)]
pub struct PyUrl {
    pub scheme: String,
    pub netloc: String,
    pub path: String,
    pub params: String,
    pub query: String,
}

fn split_once_char(text: &str, needle: char) -> (&str, &str) {
    match text.find(needle) {
        Some(index) => (&text[..index], &text[index + 1..]),
        None => (text, ""),
    }
}

fn is_scheme_char(ch: char) -> bool {
    ch.is_ascii_alphanumeric() || matches!(ch, '+' | '-' | '.')
}

impl PyUrl {
    pub fn parse(input: &str) -> OpResult<Self> {
        // urlsplit strips leading C0 controls and spaces, then drops ASCII
        // newlines and tabs.
        let cleaned: String = input
            .trim_start_matches(|ch: char| ch <= ' ')
            .chars()
            .filter(|ch| !matches!(ch, '\n' | '\r' | '\t'))
            .collect();
        let mut rest = cleaned.as_str();
        let mut scheme = String::new();
        if let Some(index) = rest.find(':') {
            let candidate = &rest[..index];
            if index > 0 && candidate.chars().all(is_scheme_char) {
                scheme = candidate.to_ascii_lowercase();
                rest = &rest[index + 1..];
            }
        }
        let (netloc, rest) = match rest.strip_prefix("//") {
            Some(tail) => {
                let end = tail.find(['/', '?', '#']).unwrap_or(tail.len());
                (tail[..end].to_string(), &tail[end..])
            }
            None => (String::new(), rest),
        };
        // urlsplit rejects unbalanced IPv6 brackets.
        if (netloc.contains('[') && !netloc.contains(']'))
            || (netloc.contains(']') && !netloc.contains('['))
        {
            return Err(OpError::value("Invalid IPv6 URL"));
        }
        let (rest, _fragment) = split_once_char(rest, '#');
        let (rest, query) = split_once_char(rest, '?');
        // urlparse takes params only from the last path segment.
        let params_at = rest.rfind('/').map_or_else(
            || rest.find(';'),
            |slash| rest[slash..].find(';').map(|offset| slash + offset),
        );
        let (path, params) = match params_at {
            Some(index) => (&rest[..index], &rest[index + 1..]),
            None => (rest, ""),
        };
        Ok(Self {
            scheme,
            netloc,
            path: path.to_string(),
            params: params.to_string(),
            query: query.to_string(),
        })
    }

    /// `(hostname, port string)` as `urllib.parse` computes them.
    fn host_info(&self) -> (String, Option<&str>) {
        let hostinfo = self
            .netloc
            .rsplit_once('@')
            .map_or(self.netloc.as_str(), |(_, host)| host);
        if let Some(open) = hostinfo.find('[') {
            let bracketed = &hostinfo[open + 1..];
            let (hostname, after) = split_once_char(bracketed, ']');
            let (_, port) = split_once_char(after, ':');
            (hostname.to_string(), (!port.is_empty()).then_some(port))
        } else {
            let (hostname, port) = split_once_char(hostinfo, ':');
            (hostname.to_string(), (!port.is_empty()).then_some(port))
        }
    }

    pub fn hostname(&self) -> String {
        self.host_info().0.to_lowercase()
    }

    pub fn port(&self) -> OpResult<Option<i64>> {
        let Some(text) = self.host_info().1 else {
            return Ok(None);
        };
        // CPython 3.12: only ASCII digits reach int(); anything else is the cast error.
        if !text.chars().all(|ch| ch.is_ascii_digit()) {
            return Err(OpError::value(format!(
                "Port could not be cast to integer value as '{text}'"
            )));
        }
        let magnitude = text.trim_start_matches('0');
        if magnitude.len() > 5 || (magnitude.len() == 5 && magnitude > "65535") {
            return Err(OpError::value("Port out of range 0-65535"));
        }
        Ok(Some(magnitude.parse().unwrap_or(0)))
    }
}

/// `int(text, 10) > limit`, with Python's arbitrary-precision int; `None`
/// when the text is not an integer.
pub fn py_int_exceeds(text: &str, limit: u64) -> Option<bool> {
    let trimmed = text.trim_matches(|ch: char| ch.is_ascii_whitespace());
    let (negative, digits) = match trimmed.strip_prefix('-') {
        Some(rest) => (true, rest),
        None => (false, trimmed.strip_prefix('+').unwrap_or(trimmed)),
    };
    if digits.is_empty()
        || digits.starts_with('_')
        || digits.ends_with('_')
        || digits.contains("__")
        || digits.chars().any(|ch| !ch.is_ascii_digit() && ch != '_')
    {
        return None;
    }
    if negative {
        return Some(false);
    }
    let digits = digits.replace('_', "");
    let magnitude = digits.trim_start_matches('0');
    Some(
        !magnitude.is_empty()
            && magnitude.parse::<u128>().map_or(true, |value| value > limit as u128),
    )
}
