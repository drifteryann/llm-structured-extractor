"""SQLite-backed deduplication and atomic workbook/brief exports."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from html import escape
from pathlib import Path
import shutil
import sqlite3
import tempfile
from uuid import uuid4

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from cleaner import decimal_text
from models import Document, Extraction

DDL = """
CREATE TABLE IF NOT EXISTS extractions (
    digest TEXT NOT NULL,
    engine TEXT NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (digest, engine)
);
CREATE TABLE IF NOT EXISTS report_documents (
    report_date TEXT NOT NULL,
    digest TEXT NOT NULL,
    engine TEXT NOT NULL,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    PRIMARY KEY (report_date, digest),
    FOREIGN KEY (digest, engine) REFERENCES extractions (digest, engine)
);
"""


@dataclass(frozen=True)
class ReportRow:
    digest: str
    engine: str
    source_id: str
    title: str
    result: Extraction


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=20)
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(DDL)

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_) -> None:
        self.connection.close()

    def cached(self, digest: str, engine: str) -> Extraction | None:
        row = self.connection.execute(
            "SELECT payload FROM extractions WHERE digest = ? AND engine = ?", (digest, engine)
        ).fetchone()
        return Extraction.model_validate_json(row[0]) if row else None

    def record(
        self, digest: str, engine: str, document: Document, result: Extraction, day: date
    ) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO extractions (digest, engine, payload) VALUES (?, ?, ?) "
                "ON CONFLICT(digest, engine) DO NOTHING",
                (digest, engine, result.model_dump_json()),
            )
            self.connection.execute(
                "INSERT INTO report_documents (report_date, digest, engine, source_id, title) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(report_date, digest) "
                "DO UPDATE SET engine = excluded.engine",
                (day.isoformat(), digest, engine, document.source_id, document.title),
            )

    def for_date(self, day: date) -> list[ReportRow]:
        rows = self.connection.execute(
            "SELECT r.digest, r.engine, r.source_id, r.title, e.payload "
            "FROM report_documents r JOIN extractions e USING (digest, engine) "
            "WHERE r.report_date = ? ORDER BY r.source_id, r.digest",
            (day.isoformat(),),
        )
        return [ReportRow(d, e, s, t, Extraction.model_validate_json(p)) for d, e, s, t, p in rows]


def _sheet(workbook, name, headings, rows, widths, numeric_columns=()):
    sheet = workbook.create_sheet(name)
    sheet.append(headings)
    for values in rows:
        sheet.append(values)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # Preserve text even when it begins with '='.
            elif cell.column in numeric_columns and cell.value is not None:
                cell.number_format = "#,##0.########"
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17365D")
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    return sheet


def _number(value: Decimal):
    # Keep values beyond Excel's 15 significant digits as exact text.
    return value if len(value.normalize().as_tuple().digits) <= 15 else decimal_text(value)


def _write_workbook(path: Path, rows: list[ReportRow], day: date) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    totals = Counter(row.result.intent.value for row in rows)
    _sheet(wb, "Summary", ("Item", "Value"), [
        ("Report date (UTC)", day.isoformat()), ("Unique documents", len(rows)),
        ("Technical metrics", sum(len(row.result.metrics) for row in rows)),
        *sorted(totals.items()),
    ], (28, 24))
    docs, metrics = [], []
    for row in rows:
        r = row.result
        funds = r.funding
        docs.append((
            row.digest, row.source_id, row.title, r.entity, r.intent.value, r.sector.value,
            r.round.value if r.round else None, funds.currency.value if funds else None,
            _number(funds.amount) if funds else None, funds.evidence if funds else None,
            row.engine,
        ))
        metrics.extend(
            (row.digest, row.source_id, m.name, _number(m.value), m.unit, m.evidence)
            for m in r.metrics
        )
    _sheet(wb, "Documents", (
        "Content SHA-256", "Source", "Title", "Entity", "Intent", "Sector",
        "Round", "Currency", "Funding amount", "Funding evidence", "Engine",
    ), docs, (24, 18, 42, 22, 21, 24, 18, 12, 20, 38, 26), (9,))
    _sheet(wb, "Metrics", (
        "Content SHA-256", "Source", "Metric", "Value", "Unit", "Evidence",
    ), metrics, (24, 18, 24, 20, 14, 40), (4,))
    wb.save(path)


def _markdown(value) -> str:
    if value is None:
        return "—"
    value = escape(" ".join(str(value).split()), quote=False)
    return value.translate({ord(char): "\\" + char for char in "\\|[]*_" + chr(96)})


def _write_brief(path: Path, rows: list[ReportRow], day: date) -> None:
    intents = Counter(r.result.intent.value.replace("_", " ") for r in rows)
    sectors = Counter(r.result.sector.value.replace("_", " ") for r in rows)
    lines = [f"# Technology intelligence brief — {day.isoformat()} (UTC)", "",
             f"{len(rows)} unique documents with validated extractions.", ""]
    for title, counts in (("Document intents", intents), ("Sectors", sectors)):
        if counts:
            lines += [f"## {title}", ""]
            lines += [f"- {key}: {count}" for key, count in sorted(counts.items())]
            lines.append("")
    funding = [row for row in rows if row.result.intent.value == "funding"]
    if funding:
        lines += ["## Funding activity", "",
                  "| Company or title | Sector | Round | Disclosed amount |",
                  "| --- | --- | --- | --- |"]
        for row in funding:
            r = row.result
            amount = f"{r.funding.currency.value} {decimal_text(r.funding.amount)}" if r.funding else None
            cells = (r.entity or row.title, r.sector.value, r.round.value if r.round else None, amount)
            lines.append("| " + " | ".join(map(_markdown, cells)) + " |")
        lines.append("")
    if any(row.result.metrics for row in rows):
        lines += ["## Technical metrics", "",
                  "| Source | Metric | Value | Unit | Evidence |", "| --- | --- | --- | --- | --- |"]
        for row in rows:
            for metric in row.result.metrics:
                cells = (row.source_id, metric.name, decimal_text(metric.value), metric.unit, metric.evidence)
                lines.append("| " + " | ".join(map(_markdown, cells)) + " |")
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_reports(output: Path, rows: list[ReportRow], day: date) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".export-", dir=output))
    destination = output / f"report-{day.isoformat()}-{uuid4().hex[:10]}"
    try:
        _write_workbook(stage / "extractions.xlsx", rows, day)
        _write_brief(stage / "daily-brief.md", rows, day)
        stage.rename(destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return destination
