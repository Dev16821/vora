//! JSONL scrape storage and URL normalization.

use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

use serde_json::Value;

use crate::error::{OpError, OpResult};
use crate::purl::PyUrl;
use crate::text::py_strip;

pub fn normalize_url(url: &str) -> OpResult<String> {
    let stripped = py_strip(url);
    if stripped.is_empty() {
        return Err(OpError::value("URL cannot be empty."));
    }

    let parsed = PyUrl::parse(stripped)?;
    let scheme = parsed.scheme.to_lowercase();
    let hostname = parsed.hostname().to_lowercase();
    if scheme.is_empty() || hostname.is_empty() {
        return Ok(stripped.to_string());
    }

    let mut port = parsed.port()?;
    if (scheme == "http" && port == Some(80)) || (scheme == "https" && port == Some(443)) {
        port = None;
    }

    let netloc = match port {
        Some(port) => format!("{hostname}:{port}"),
        None => hostname,
    };
    let path = if parsed.path.is_empty() { "/" } else { parsed.path.as_str() };

    let mut out = format!("{scheme}://{netloc}{path}");
    if !parsed.params.is_empty() {
        out.push(';');
        out.push_str(&parsed.params);
    }
    if !parsed.query.is_empty() {
        out.push('?');
        out.push_str(&parsed.query);
    }
    Ok(out)
}

/// Python's `json.loads` also accepts the bare tokens `NaN`, `Infinity` and
/// `-Infinity`; rewrite them as `null` so serde can read the line.
fn sanitize_json_numbers(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut in_string = false;
    let mut escaped = false;
    let mut rest = text;
    while let Some(ch) = rest.chars().next() {
        if in_string {
            out.push(ch);
            if escaped {
                escaped = false;
            } else if ch == '\\' {
                escaped = true;
            } else if ch == '"' {
                in_string = false;
            }
            rest = &rest[ch.len_utf8()..];
            continue;
        }
        if ch == '"' {
            in_string = true;
            out.push(ch);
            rest = &rest[1..];
            continue;
        }
        let token = if rest.starts_with("-Infinity") {
            Some(9)
        } else if rest.starts_with("Infinity") {
            Some(8)
        } else if rest.starts_with("NaN") {
            Some(3)
        } else {
            None
        };
        match token {
            Some(len) => {
                out.push_str("null");
                rest = &rest[len..];
            }
            None => {
                out.push(ch);
                rest = &rest[ch.len_utf8()..];
            }
        }
    }
    out
}

fn parse_line(raw: &str) -> Option<Value> {
    match serde_json::from_str::<Value>(raw) {
        Ok(value) => Some(value),
        Err(_) => serde_json::from_str::<Value>(&sanitize_json_numbers(raw)).ok(),
    }
}

/// Read every JSON entry line by line; missing file means empty, invalid lines are skipped.
fn read_entries(path: &Path) -> OpResult<Vec<Value>> {
    let bytes = match fs::read(path) {
        Ok(bytes) => bytes,
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(err) => return Err(OpError::os(err.to_string())),
    };
    let text = String::from_utf8_lossy(&bytes);
    let mut entries = Vec::new();
    // Python's text mode reads with universal newlines.
    for line in text.replace("\r\n", "\n").split('\n') {
        let raw = py_strip(line);
        if raw.is_empty() {
            continue;
        }
        if let Some(value) = parse_line(raw) {
            entries.push(value);
        }
    }
    Ok(entries)
}

fn is_url_scraped_unlocked(normalized_url: &str, path: &Path) -> OpResult<bool> {
    for entry in read_entries(path)? {
        let Some(object) = entry.as_object() else {
            continue;
        };
        let Some(Value::String(stored_url)) = object.get("url") else {
            continue;
        };
        if py_strip(stored_url).is_empty() {
            continue;
        }
        if let Ok(normalized) = normalize_url(stored_url) {
            if normalized == normalized_url {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

pub fn is_url_scraped(url: &str, path: &Path) -> OpResult<bool> {
    if py_strip(url).is_empty() {
        return Ok(false);
    }
    let normalized_url = normalize_url(url)?;
    is_url_scraped_unlocked(&normalized_url, path)
}

pub fn store_scraped_data(url: &str, data: &Value, path: &Path) -> OpResult<()> {
    let normalized_url = normalize_url(url)?;
    if is_url_scraped_unlocked(&normalized_url, path)? {
        return Ok(());
    }
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|err| OpError::os(err.to_string()))?;
        }
    }
    let entry = serde_json::json!({ "url": normalized_url, "data": data });
    let serialized =
        serde_json::to_string(&entry).map_err(|err| OpError::type_error(err.to_string()))?;
    let mut file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .map_err(|err| OpError::os(err.to_string()))?;
    file.write_all(format!("{serialized}\n").as_bytes())
        .map_err(|err| OpError::os(err.to_string()))
}

pub fn get_saved_scrapes(limit: i64, path: &Path) -> OpResult<Vec<Value>> {
    let mut entries: Vec<Value> = read_entries(path)?
        .into_iter()
        .filter(Value::is_object)
        .collect();
    if limit > 0 && entries.len() as i64 > limit {
        let start = entries.len() - limit as usize;
        entries.drain(..start);
    }
    Ok(entries)
}
