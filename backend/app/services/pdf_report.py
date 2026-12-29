"""Pure-Python PDF 1.4 incident report and sanitized CSV export helpers."""

from __future__ import annotations

import csv
import io
import textwrap
from typing import Any, Dict, List


def _pdf_escape(text: str) -> str:
    """Escape special characters in PDF literal strings and normalize ASCII."""
    safe = text.encode("ascii", errors="replace").decode("ascii")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_pdf_bytes(lines: List[str], title: str = "SIGHTGUARD AI Incident Report") -> bytes:
    """Construct a valid single/multi-page PDF 1.4 document using Helvetica font."""
    lines_per_page = 46
    pages: List[List[str]] = [
        lines[i : i + lines_per_page] for i in range(0, max(1, len(lines)), lines_per_page)
    ]

    objects: List[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font
    page_obj_ids = [4 + idx * 2 for idx in range(len(pages))]
    kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [ {kids_ref} ] /Count {len(pages)} >>\nendobj\n".encode("ascii")
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for page_idx, page_lines in enumerate(pages):
        page_id = 4 + page_idx * 2
        content_id = page_id + 1

        stream_cmds = ["BT", "/F1 14 Tf", "50 760 Td", f"({_pdf_escape(title)}) Tj", "/F1 10 Tf", "0 -24 Td"]
        for line in page_lines:
            stream_cmds.append(f"({_pdf_escape(line)}) Tj")
            stream_cmds.append("0 -14 Td")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("ascii")

        objects.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\nendobj\n".encode(
                "ascii"
            )
        )
        objects.append(
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: List[int] = [0]
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)

    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.write(f"{offset:010d} 00000 n \n".encode("ascii"))

    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return out.getvalue()


def build_incident_pdf(
    incident: Dict[str, Any],
    timeline: List[Dict[str, Any]],
    evidence_items: List[Dict[str, Any]],
) -> bytes:
    """Generate a structured PDF report for a single safety incident."""
    lines: List[str] = [
        f"Incident ID: #{incident.get('id')}",
        f"Event Type: {incident.get('incident_type')}",
        f"Risk Classification: {incident.get('risk_level')} | Status: {incident.get('status')}",
        f"Camera Identification: {incident.get('camera_id')}",
        f"Detection Confidence: {float(incident.get('confidence', 0.0)) * 100:.1f}%",
        f"Requires Human Verification: {incident.get('requires_verification')}",
        f"Created At (UTC): {incident.get('created_at')}",
        f"Acknowledged By: {incident.get('acknowledged_by') or 'N/A'}",
        f"Resolved At (UTC): {incident.get('resolved_at') or 'Open'}",
        "-" * 78,
        "Summary:",
    ]
    for wrapped in textwrap.wrap(str(incident.get("summary") or ""), width=86):
        lines.append(f"  {wrapped}")

    lines.append("")
    lines.append("Resolution Notes:")
    notes = str(incident.get("resolution_notes") or "No resolution notes recorded.")
    for wrapped in textwrap.wrap(notes, width=86):
        lines.append(f"  {wrapped}")

    lines.append("")
    lines.append(f"Consent-Gated Snapshots Attached: {len(evidence_items)}")
    for ev in evidence_items:
        lines.append(
            f"  Evidence #{ev.get('id')} | {ev.get('mime_type')} | "
            f"{ev.get('file_size_bytes')} bytes | sha256:{str(ev.get('sha256_hash', ''))[:16]}..."
        )

    lines.append("")
    lines.append("Chronological Timeline:")
    if not timeline:
        lines.append("  No timeline entries recorded.")
    else:
        for entry in timeline:
            entry_line = f"  [{entry.get('created_at')}] {entry.get('action')} ({entry.get('actor')}): {entry.get('note')}"
            for wrapped in textwrap.wrap(entry_line, width=86):
                lines.append(wrapped)

    lines.append("-" * 78)
    lines.append("Privacy Notice: Generated locally. Continuous webcam recording is disabled.")

    return _build_pdf_bytes(lines, title=f"SIGHTGUARD AI - Incident #{incident.get('id')} Report")


def _csv_safe(value: Any) -> str:
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def build_incidents_csv(incidents: List[Dict[str, Any]]) -> str:
    """Export incidents list to formula-safe RFC 4180 CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "incident_type",
            "risk_level",
            "status",
            "camera_id",
            "confidence",
            "requires_verification",
            "acknowledged_by",
            "resolved_at",
            "summary",
            "resolution_notes",
        ]
    )
    for inc in incidents:
        writer.writerow(
            [
                _csv_safe(inc.get("id")),
                _csv_safe(inc.get("created_at")),
                _csv_safe(inc.get("incident_type")),
                _csv_safe(inc.get("risk_level")),
                _csv_safe(inc.get("status")),
                _csv_safe(inc.get("camera_id")),
                _csv_safe(inc.get("confidence")),
                _csv_safe(inc.get("requires_verification")),
                _csv_safe(inc.get("acknowledged_by")),
                _csv_safe(inc.get("resolved_at")),
                _csv_safe(inc.get("summary")),
                _csv_safe(inc.get("resolution_notes")),
            ]
        )
    return buf.getvalue()
