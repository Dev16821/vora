//! VORA Rust web-scraping engine.
//!
//! Protocol: one JSON request on stdin, one JSON response on stdout.
//! ```text
//! {"op": "fetch_clean", "url": "https://example.com", "timeout": 10.0}
//! -> {"ok": true, "data": {...}}
//! -> {"ok": false, "error": {"type": "ValueError", "message": "..."}}
//! ```
//! `--serve` keeps the process alive and exchanges one JSON object per line,
//! which removes process-startup cost for repeated calls.
//!
//! The process never takes executable/command input and never spawns shells.

mod error;
mod purl;
mod scrape;
mod store;
mod text;

use std::io::{BufRead, Read, Write};
use std::path::Path;

use serde_json::{json, Value};

use error::{OpError, OpResult};

const MAX_URL_CHARS: usize = 8192;

fn get_str<'a>(request: &'a Value, key: &str) -> OpResult<&'a str> {
    request
        .get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| OpError::type_error(format!("'{key}' must be a string.")))
}

fn get_url(request: &Value) -> OpResult<&str> {
    let url = get_str(request, "url")?;
    if url.chars().count() > MAX_URL_CHARS {
        return Err(OpError::value(format!("URL exceeds {MAX_URL_CHARS} characters.")));
    }
    Ok(url)
}

fn get_path<'a>(request: &'a Value) -> OpResult<&'a str> {
    let path = get_str(request, "storage_path")?;
    if path.contains('\0') {
        return Err(OpError::os("storage path contains a null byte"));
    }
    Ok(path)
}

fn run(request: &Value) -> OpResult<Value> {
    let op = request
        .get("op")
        .and_then(Value::as_str)
        .ok_or_else(|| OpError::type_error("Missing 'op' field."))?;

    match op {
        "validate_url" => Ok(json!(scrape::validate_url(get_url(request)?)?)),
        "scrape" => scrape::scrape_from_web(get_url(request)?),
        "fetch_clean" => {
            let timeout = request.get("timeout").and_then(Value::as_f64).unwrap_or(10.0);
            scrape::fetch_clean_html(get_url(request)?, timeout)
        }
        "check_internet" => {
            let timeout = request.get("timeout").and_then(Value::as_f64).unwrap_or(3.0);
            Ok(json!(scrape::check_internet_connection(timeout)?))
        }
        "normalize_url" => Ok(json!(store::normalize_url(get_url(request)?)?)),
        "is_url_scraped" => Ok(json!(store::is_url_scraped(
            get_url(request)?,
            Path::new(get_path(request)?)
        )?)),
        "store" => {
            let data = request.get("data").cloned().unwrap_or(Value::Null);
            store::store_scraped_data(get_url(request)?, &data, Path::new(get_path(request)?))?;
            Ok(Value::Null)
        }
        "get_saved" => {
            let limit = request.get("limit").and_then(Value::as_i64).unwrap_or(50);
            Ok(json!(store::get_saved_scrapes(
                limit,
                Path::new(get_path(request)?)
            )?))
        }
        other => Err(OpError::type_error(format!("Unknown op '{other}'."))),
    }
}

/// Handle one JSON request and always return a well-formed response object.
fn handle(input: &str) -> Value {
    let request: Value = match serde_json::from_str(input) {
        Ok(value) => value,
        Err(err) => {
            return json!({"ok": false, "error": {"type": "TypeError", "message": format!("Invalid JSON request: {err}")}});
        }
    };
    match std::panic::catch_unwind(|| run(&request)) {
        Ok(Ok(data)) => json!({"ok": true, "data": data}),
        Ok(Err(err)) => json!({"ok": false, "error": {"type": err.kind, "message": err.message}}),
        Err(_) => json!({"ok": false, "error": {"type": "RuntimeError", "message": "Rust scraping engine panicked."}}),
    }
}

fn serve() {
    let stdin = std::io::stdin();
    let mut stdout = std::io::stdout();
    for line in stdin.lock().lines() {
        let Ok(line) = line else { break };
        if line.trim().is_empty() {
            continue;
        }
        let response = handle(&line);
        if writeln!(stdout, "{response}").is_err() {
            break;
        }
        if stdout.flush().is_err() {
            break;
        }
    }
}

fn main() {
    if std::env::args().skip(1).any(|arg| arg == "--serve") {
        serve();
        return;
    }

    let mut input = String::new();
    if let Err(err) = std::io::stdin().read_to_string(&mut input) {
        println!(
            "{}",
            json!({"ok": false, "error": {"type": "OSError", "message": err.to_string()}})
        );
        return;
    }
    println!("{}", handle(&input));
}
