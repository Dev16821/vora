"""Document generation engine for VORA.

Supports PDF (ReportLab with pure-Python PDF 1.4 fallback), DOCX (python-docx),
and TXT across three modes:
- fast: deterministic templates and text formatting
- ai: local_ai content drafting with graceful fallback to fast mode
- research: web_bridge scraping + local storage synthesis
"""

from __future__ import annotations

import re
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument

from backend.engines import local_ai, web_bridge

SUPPORTED_FORMATS = {"pdf", "docx", "txt"}
SUPPORTED_MODES = {"fast", "ai", "research"}
DEFAULT_OUTPUT_DIR = "backend/outputs"


def _sanitize_filename(title: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", title.strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return (cleaned[:80] if cleaned else "vora_document")


def _build_fast_sections(
    title: str, content: str, topic: str | None = None
) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sections.append(("Overview", [f"Title: {title}", f"Generated: {timestamp}"]))

    if topic and topic.strip():
        sections.append(("Topic", [topic.strip()]))

    body_text = (content or "").strip()
    if body_text:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", body_text) if p.strip()]
        sections.append(("Content", paragraphs))
    elif topic and topic.strip():
        sections.append(
            (
                "Summary",
                [f"Structured document generated in Fast Mode for '{topic.strip()}'."],
            )
        )
    else:
        sections.append(("Content", ["No additional content provided."]))
    return sections


def _build_ai_sections(
    title: str,
    content: str,
    topic: str | None,
    model: str,
    num_ctx: int,
) -> tuple[list[tuple[str, list[str]]], bool]:
    subject = (topic or title).strip()
    prompt = (
        f"Write a clear, well-structured document titled '{title}' about '{subject}'.\n"
        + (f"Additional context:\n{content.strip()}\n" if content.strip() else "")
        + "Use concise paragraphs and clear headings."
    )
    ai_res = local_ai.generate_text(prompt=prompt, model=model, num_ctx=num_ctx)
    if ai_res.get("ok") and ai_res.get("text"):
        paragraphs = [
            p.strip()
            for p in re.split(r"\n\s*\n", str(ai_res["text"]))
            if p.strip()
        ]
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        return [
            ("Overview", [f"Title: {title}", f"Generated (AI Mode - {model}): {timestamp}"]),
            ("Generated Content", paragraphs),
        ], True

    sections = _build_fast_sections(title, content, topic)
    sections.append(
        (
            "AI Fallback Notice",
            [
                "Local AI was unavailable; generated using Fast Mode template. "
                f"Reason: {ai_res.get('error') or 'offline'}"
            ],
        )
    )
    return sections, False


def _build_research_sections(
    title: str,
    content: str,
    topic: str | None,
    url: str | None,
    model: str,
    num_ctx: int,
) -> tuple[list[tuple[str, list[str]]], str | None]:
    sources: list[dict[str, Any]] = []
    if url and url.strip():
        scraped = web_bridge.scrape_url(url.strip(), save=True)
        if not scraped.get("ok"):
            return [], str(scraped.get("error") or f"Failed to scrape {url}")
        sources.append(
            {
                "url": scraped.get("url", url.strip()),
                "title": scraped.get("title", ""),
                "headings": scraped.get("headings", []),
                "paragraphs": scraped.get("paragraphs", []),
                "summary": scraped.get("summary", ""),
            }
        )
    else:
        saved = web_bridge.get_saved_scrapes(limit=5)
        query_terms = [
            t.lower()
            for t in re.findall(r"[a-zA-Z0-9]{3,}", f"{title} {topic or ''}")
        ]
        for entry in reversed(saved):
            data = entry.get("data")
            if not isinstance(data, dict):
                continue
            blob = f"{entry.get('url', '')} {data.get('title', '')} {data.get('summary', '')}".lower()
            if not query_terms or any(term in blob for term in query_terms):
                sources.append(
                    {
                        "url": entry.get("url", ""),
                        "title": data.get("title", ""),
                        "headings": data.get("headings", []),
                        "paragraphs": data.get("paragraphs", []),
                        "summary": data.get("summary", ""),
                    }
                )
            if len(sources) >= 3:
                break

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sections: list[tuple[str, list[str]]] = [
        ("Overview", [f"Title: {title}", f"Generated (Research Mode): {timestamp}"])
    ]
    if content.strip():
        sections.append(("Notes", [content.strip()]))

    if not sources:
        sections.append(
            (
                "Research Findings",
                ["No matching local research sources found and no URL was provided."],
            )
        )
        return sections, None

    # Optionally synthesize with local_ai if available
    source_digest = "\n".join(
        f"- {s.get('title') or s.get('url')}: {s.get('summary') or ' '.join(s.get('paragraphs', [])[:2])}"
        for s in sources
    )
    ai_res = local_ai.generate_text(
        prompt=(
            f"Summarize the following research notes for a document titled '{title}':\n"
            f"{source_digest}"
        ),
        model=model,
        num_ctx=num_ctx,
    )
    if ai_res.get("ok") and ai_res.get("text"):
        sections.append(("Synthesis", [str(ai_res["text"]).strip()]))

    findings: list[str] = []
    citations: list[str] = []
    for idx, src in enumerate(sources, start=1):
        src_title = src.get("title") or src.get("url") or f"Source {idx}"
        citations.append(f"[{idx}] {src_title} - {src.get('url', '')}")
        if src.get("headings"):
            findings.append(
                f"Key headings from {src_title}: " + "; ".join(src["headings"][:8])
            )
        if src.get("paragraphs"):
            findings.extend(src["paragraphs"][:4])
        elif src.get("summary"):
            findings.append(str(src["summary"]))

    sections.append(("Research Findings", findings or ["No text extracted."]))
    sections.append(("Sources", citations))
    return sections, None


def _write_txt(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    lines = [title, "=" * len(title), ""]
    for heading, paragraphs in sections:
        lines.append(heading)
        lines.append("-" * len(heading))
        lines.extend(paragraphs)
        lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _write_docx(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    doc = DocxDocument()
    doc.add_heading(title, level=0)
    for heading, paragraphs in sections:
        doc.add_heading(heading, level=1)
        for para in paragraphs:
            doc.add_paragraph(para)
    doc.save(str(path))


def _escape_pdf_text(text: str) -> str:
    ascii_text = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _write_minimal_pdf(
    path: Path, title: str, sections: list[tuple[str, list[str]]]
) -> None:
    """Pure-Python PDF 1.4 writer used when ReportLab is not installed."""
    lines: list[str] = [title, ""]
    for heading, paragraphs in sections:
        lines.append(heading.upper())
        for para in paragraphs:
            wrapped = textwrap.wrap(para, width=85) or [""]
            lines.extend(wrapped)
        lines.append("")

    # Split into pages (~45 lines per page)
    lines_per_page = 45
    pages_lines = [
        lines[i : i + lines_per_page] for i in range(0, len(lines), lines_per_page)
    ] or [[title]]

    objects: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    page_ids: list[int] = []
    next_obj_id = 4
    page_objs: list[bytes] = []

    for page in pages_lines:
        content_ops = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
        for idx, line in enumerate(page):
            escaped = _escape_pdf_text(line)
            if idx == 0:
                content_ops.append(f"({escaped}) Tj")
            else:
                content_ops.append(f"T* ({escaped}) Tj")
        content_ops.append("ET")
        stream_bytes = "\n".join(content_ops).encode("latin-1")

        page_id = next_obj_id
        content_id = next_obj_id + 1
        next_obj_id += 2
        page_ids.append(page_id)

        page_objs.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {content_id} 0 R >>\nendobj\n".encode("ascii")
        )
        page_objs.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode(
                "ascii"
            )
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>\nendobj\n".encode(
            "ascii"
        )
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )
    objects.extend(page_objs)

    pdf_parts = [b"%PDF-1.4\n"]
    offsets = [0]
    current_offset = len(pdf_parts[0])
    for obj in objects:
        offsets.append(current_offset)
        pdf_parts.append(obj)
        current_offset += len(obj)

    xref_offset = current_offset
    xref_lines = [f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")]
    for off in offsets[1:]:
        xref_lines.append(f"{off:010d} 00000 n \n".encode("ascii"))

    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")

    path.write_bytes(b"".join(pdf_parts + xref_lines + [trailer]))


def _write_pdf(path: Path, title: str, sections: list[tuple[str, list[str]]]) -> None:
    try:
        from reportlab.lib.pagesizes import LETTER
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError:
        _write_minimal_pdf(path, title, sections)
        return

    styles = getSampleStyleSheet()
    story = [Paragraph(title, styles["Title"]), Spacer(1, 12)]
    for heading, paragraphs in sections:
        story.append(Paragraph(heading, styles["Heading2"]))
        story.append(Spacer(1, 4))
        for para in paragraphs:
            safe_para = (
                para.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            )
            story.append(Paragraph(safe_para, styles["BodyText"]))
            story.append(Spacer(1, 6))
    doc = SimpleDocTemplate(str(path), pagesize=LETTER)
    doc.build(story)


def generate_document(
    title: str,
    content: str = "",
    fmt: str = "pdf",
    mode: str = "fast",
    topic: str | None = None,
    url: str | None = None,
    output_dir: str = DEFAULT_OUTPUT_DIR,
    model: str = local_ai.DEFAULT_MODEL,
    num_ctx: int = local_ai.DEFAULT_NUM_CTX,
) -> dict[str, Any]:
    """Generate a PDF, DOCX, or TXT document in Fast, AI, or Research mode."""
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Document title cannot be empty.")

    norm_fmt = (fmt or "pdf").strip().lower().lstrip(".")
    if norm_fmt not in SUPPORTED_FORMATS:
        raise ValueError(
            f"Unsupported format '{fmt}'. Supported formats: {sorted(SUPPORTED_FORMATS)}"
        )

    norm_mode = (mode or "fast").strip().lower()
    if norm_mode not in SUPPORTED_MODES:
        raise ValueError(
            f"Unsupported mode '{mode}'. Supported modes: {sorted(SUPPORTED_MODES)}"
        )

    clean_title = title.strip()
    if norm_mode == "fast":
        sections = _build_fast_sections(clean_title, content, topic)
    elif norm_mode == "ai":
        sections, _ = _build_ai_sections(clean_title, content, topic, model, num_ctx)
    else:
        sections, err = _build_research_sections(
            clean_title, content, topic, url, model, num_ctx
        )
        if err:
            return {
                "ok": False,
                "path": "",
                "format": norm_fmt,
                "size_bytes": 0,
                "title": clean_title,
                "mode": norm_mode,
                "error": err,
            }

    out_path = Path(output_dir or DEFAULT_OUTPUT_DIR)
    out_path.mkdir(parents=True, exist_ok=True)
    stem = _sanitize_filename(clean_title)
    target = out_path / f"{stem}.{norm_fmt}"
    counter = 1
    while target.exists():
        target = out_path / f"{stem}_{counter}.{norm_fmt}"
        counter += 1

    if norm_fmt == "txt":
        _write_txt(target, clean_title, sections)
    elif norm_fmt == "docx":
        _write_docx(target, clean_title, sections)
    else:
        _write_pdf(target, clean_title, sections)

    return {
        "ok": True,
        "path": str(target),
        "format": norm_fmt,
        "size_bytes": target.stat().st_size,
        "title": clean_title,
        "mode": norm_mode,
        "error": None,
    }


def list_documents(output_dir: str = DEFAULT_OUTPUT_DIR) -> list[dict[str, Any]]:
    """List generated documents in output_dir sorted newest first."""
    out_path = Path(output_dir or DEFAULT_OUTPUT_DIR)
    if not out_path.exists() or not out_path.is_dir():
        return []

    docs: list[dict[str, Any]] = []
    for item in out_path.iterdir():
        if not item.is_file():
            continue
        ext = item.suffix.lower().lstrip(".")
        if ext not in SUPPORTED_FORMATS:
            continue
        stat = item.stat()
        docs.append(
            {
                "name": item.name,
                "path": str(item),
                "format": ext,
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(),
            }
        )

    docs.sort(key=lambda d: d["modified_at"], reverse=True)
    return docs
