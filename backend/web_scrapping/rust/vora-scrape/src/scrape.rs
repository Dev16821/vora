//! HTTP fetching and HTML text extraction.

use std::io::Read;
use std::time::Duration;

use ego_tree::NodeRef;
use scraper::node::Node;
use scraper::Html;
use serde_json::{json, Value};

use crate::error::{OpError, OpResult};
use crate::purl::{py_int_exceeds, PyUrl};
use crate::text::{join_text, py_strip};

const USER_AGENT: &str = "Mozilla/5.0 (compatible; VoraScraper/0.1)";
const AUTH_HOST_HINTS: [&str; 2] = ["accounts.google.com", "login.microsoftonline.com"];
const AUTH_PATH_SEGMENTS: [&str; 4] = ["signin", "login", "auth", "oauth"];
const ALLOWED_CONTENT_TYPES: [&str; 2] = ["text/html", "application/xhtml+xml"];
const MAX_RESPONSE_BYTES: usize = 5 * 1024 * 1024;
const REQUEST_TIMEOUT: f64 = 10.0;
const CHECK_URLS: [&str; 2] = [
    "https://www.google.com/generate_204",
    "https://www.cloudflare.com/cdn-cgi/trace",
];

fn too_large() -> OpError {
    OpError::value(format!("Response too large (exceeds {MAX_RESPONSE_BYTES} bytes)."))
}

pub fn validate_url(url: &str) -> OpResult<bool> {
    let stripped = py_strip(url);
    if stripped.is_empty() || stripped.chars().any(crate::text::py_isspace) {
        return Ok(false);
    }
    let parsed = PyUrl::parse(stripped)?;
    if !matches!(parsed.scheme.as_str(), "http" | "https") || parsed.hostname().is_empty() {
        return Ok(false);
    }
    Ok(parsed.port().is_ok())
}

pub fn check_internet_connection(timeout: f64) -> OpResult<bool> {
    if !timeout.is_finite() || timeout <= 0.0 {
        return Err(OpError::value("timeout must be a positive finite number."));
    }
    // Match CPython's conversion order: nanoseconds first (time_t range),
    // then the millisecond timeval used by the socket select call.
    if timeout * 1e9 > i64::MAX as f64 {
        return Err(OpError::overflow("timestamp out of range for platform time_t"));
    }
    if timeout * 1000.0 > i32::MAX as f64 {
        return Err(OpError::overflow("timeout doesn't fit into C timeval"));
    }
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs_f64(timeout))
        .build()
        .map_err(|err| OpError::runtime(err.to_string()))?;
    for url in CHECK_URLS {
        match client.get(url).send() {
            Ok(response) if response.status().as_u16() < 400 => return Ok(true),
            _ => continue,
        }
    }
    Ok(false)
}

/// Fetch a URL and return `(body, final URL)` with the original's
/// content-type and size limits. `require_content_type` mirrors the stricter
/// check in `scrape_from_web`; `_fetch_clean_html` lets a missing header pass.
fn fetch_bytes(url: &str, timeout: f64, require_content_type: bool) -> OpResult<(Vec<u8>, String)> {
    if !timeout.is_finite() || timeout <= 0.0 {
        return Err(OpError::value("timeout must be a positive finite number."));
    }
    let client = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs_f64(timeout))
        .redirect(reqwest::redirect::Policy::limited(30))
        .user_agent(USER_AGENT)
        .build()
        .map_err(|err| OpError::runtime(format!("Failed to scrape webpage: {err}")))?;

    let mut response = client
        .get(url)
        .send()
        .map_err(|err| OpError::runtime(format!("Failed to scrape webpage: {err}")))?;

    let content_type = response
        .headers()
        .get(reqwest::header::CONTENT_TYPE)
        .and_then(|value| value.to_str().ok())
        .unwrap_or("")
        .to_lowercase();
    let media_type = content_type.split(';').next().unwrap_or("").trim();
    if (require_content_type || !media_type.is_empty())
        && !ALLOWED_CONTENT_TYPES.contains(&media_type)
    {
        let shown = if content_type.is_empty() { "unknown" } else { content_type.as_str() };
        return Err(OpError::value(format!("Expected HTML, got Content-Type: {shown}")));
    }

    if let Some(length) = response
        .headers()
        .get(reqwest::header::CONTENT_LENGTH)
        .and_then(|value| value.to_str().ok())
    {
        if py_int_exceeds(length, MAX_RESPONSE_BYTES as u64) == Some(true) {
            return Err(too_large());
        }
    }

    let final_url = response.url().to_string();
    let mut raw_content: Vec<u8> = Vec::new();
    let mut buffer = [0u8; 65536];
    loop {
        match response.read(&mut buffer) {
            Ok(0) => break,
            Ok(read) => {
                if raw_content.len() + read > MAX_RESPONSE_BYTES {
                    return Err(too_large());
                }
                raw_content.extend_from_slice(&buffer[..read]);
            }
            Err(err) => {
                return Err(OpError::runtime(format!("Failed to scrape webpage: {err}")));
            }
        }
    }
    Ok((raw_content, final_url))
}

fn is_login_url(parsed: &PyUrl) -> bool {
    let host = parsed.hostname();
    if AUTH_HOST_HINTS.contains(&host.as_str()) {
        return true;
    }
    parsed
        .path
        .to_lowercase()
        .split('/')
        .filter(|segment| !segment.is_empty())
        .any(|segment| AUTH_PATH_SEGMENTS.contains(&segment))
}

fn reject_login_page(
    final_url: &str,
    final_parsed: &PyUrl,
    parsed: &PyUrl,
    has_password_input: bool,
    text: &str,
) -> OpResult<()> {
    let redirected_cross_host = final_parsed.hostname() != parsed.hostname();
    let looks_like_login_url = is_login_url(final_parsed);
    if (redirected_cross_host && looks_like_login_url)
        || (has_password_input && (looks_like_login_url || text.chars().count() < 200))
    {
        return Err(OpError::runtime(format!(
            "Hit a login/auth page instead of target content (final URL: {final_url})."
        )));
    }
    Ok(())
}

/// Whether a node sits in a subtree BeautifulSoup-style text extraction drops.
fn excluded_from_text(node: NodeRef<'_, Node>) -> bool {
    node.ancestors().any(|ancestor| {
        matches!(ancestor.value(), Node::Element(element)
            if matches!(element.name(), "script" | "style" | "noscript" | "svg" | "template"))
    })
}

fn extract_text(document: &Html) -> String {
    let mut parts: Vec<String> = Vec::new();
    for node in document.root_element().descendants() {
        let Node::Text(text) = node.value() else {
            continue;
        };
        if !excluded_from_text(node) {
            parts.push(text.to_string());
        }
    }
    join_text(&parts)
}

/// The text of an element's subtree, normalized like `get_text(" ", strip=True)`.
fn subtree_text(node: NodeRef<'_, Node>) -> String {
    let parts: Vec<String> = node
        .descendants()
        .filter_map(|descendant| {
            let Node::Text(text) = descendant.value() else {
                return None;
            };
            (!excluded_from_text(descendant)).then(|| text.to_string())
        })
        .collect();
    join_text(&parts)
}

/// Password-input presence and the raw text pieces of `<title>`, in one walk.
fn scan_document(document: &Html) -> (bool, Vec<String>) {
    let mut has_password_input = false;
    let mut title_parts: Vec<String> = Vec::new();
    for node in document.root_element().descendants() {
        match node.value() {
            Node::Element(element) => {
                if element.name() == "input" && element.attr("type") == Some("password") {
                    has_password_input = true;
                }
            }
            Node::Text(text) => {
                let in_title = node.ancestors().any(|ancestor| {
                    matches!(ancestor.value(), Node::Element(element) if element.name() == "title")
                });
                if in_title {
                    title_parts.push(text.to_string());
                }
            }
            _ => {}
        }
    }
    (has_password_input, title_parts)
}

pub fn scrape_from_web(url: &str) -> OpResult<Value> {
    let url = py_strip(url).to_string();
    if !validate_url(&url)? {
        return Err(OpError::value("Invalid URL provided."));
    }
    let parsed = PyUrl::parse(&url)?;
    if parsed.hostname() == "mail.google.com" {
        return Err(OpError::value(
            "Gmail requires OAuth/Gmail API; raw HTTP scraping will only hit a login page.",
        ));
    }

    let (raw_content, final_url) = fetch_bytes(&url, REQUEST_TIMEOUT, true)?;
    let final_parsed = PyUrl::parse(&final_url)?;
    let html = String::from_utf8_lossy(&raw_content);
    let document = Html::parse_document(&html);

    let (has_password_input, title_parts) = scan_document(&document);
    let title = py_strip(&title_parts.join("")).to_string();
    let extracted_text = extract_text(&document);

    reject_login_page(&final_url, &final_parsed, &parsed, has_password_input, &extracted_text)?;

    Ok(json!({
        "final_url": final_url,
        "title": title,
        "text": extracted_text,
    }))
}

pub fn fetch_clean_html(url: &str, timeout: f64) -> OpResult<Value> {
    let parsed = PyUrl::parse(url)?;
    if parsed.hostname() == "mail.google.com" {
        return Err(OpError::value(
            "Gmail requires OAuth/Gmail API; raw HTTP scraping will only hit a login page.",
        ));
    }
    if !timeout.is_finite() || timeout <= 0.0 {
        return Err(OpError::value("timeout must be a positive finite number."));
    }

    let (raw_content, final_url) = fetch_bytes(url, timeout, false)?;
    let final_parsed = PyUrl::parse(&final_url)?;
    let html = String::from_utf8_lossy(&raw_content);
    let document = Html::parse_document(&html);

    let (has_password_input, title_parts) = scan_document(&document);
    let title = title_parts
        .iter()
        .map(|part| py_strip(part))
        .filter(|part| !part.is_empty())
        .collect::<Vec<_>>()
        .join(" ");

    let mut headings: Vec<String> = Vec::new();
    let mut paragraphs: Vec<String> = Vec::new();
    for node in document.root_element().descendants() {
        let Node::Element(element) = node.value() else {
            continue;
        };
        let target = match element.name() {
            "p" => &mut paragraphs,
            "h1" | "h2" | "h3" | "h4" | "h5" | "h6" => &mut headings,
            _ => continue,
        };
        let text = subtree_text(node);
        if !text.is_empty() {
            target.push(text);
        }
    }

    let full_text = extract_text(&document);
    reject_login_page(&final_url, &final_parsed, &parsed, has_password_input, &full_text)?;

    let source = if paragraphs.is_empty() {
        full_text.clone()
    } else {
        paragraphs[..3.min(paragraphs.len())].join(" ")
    };
    let mut summary = py_strip(&source.chars().take(600).collect::<String>()).to_string();
    if source.chars().count() > 600 {
        summary = format!("{}...", py_strip(&summary));
    }

    Ok(json!({
        "final_url": final_url,
        "title": title,
        "headings": headings,
        "paragraphs": paragraphs,
        "summary": summary,
        "text": full_text,
    }))
}
