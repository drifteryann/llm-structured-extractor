"""Run the document extraction pipeline with local fixtures or text inputs."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import httpx
from pydantic import ValidationError

from cleaner import clean_text
from exporter import Store, export_reports
from extractor import ExtractionError, Extractor, LlmExtractor, MockExtractor, PROVIDERS, Settings
from mock_data import mock_documents
from models import Document

INPUT_SUFFIXES = {".txt", ".md", ".jsonl"}


def read_documents(path: Path) -> list[Document]:
    if path.is_symlink() or not path.exists():
        raise ValueError("input must be an existing file or directory, without symlinks")
    files = sorted(
        entry for entry in path.rglob("*")
        if not entry.is_symlink() and entry.is_file() and entry.suffix.lower() in INPUT_SUFFIXES
        and all(not part.startswith(".") for part in entry.relative_to(path).parts)
    ) if path.is_dir() else [path]
    documents = []
    for file in files:
        suffix = file.suffix.lower()
        if suffix not in INPUT_SUFFIXES:
            raise ValueError("supported inputs are UTF-8 .txt, .md, and .jsonl files")
        if suffix == ".jsonl":
            with file.open(encoding="utf-8-sig") as lines:
                for index, line in enumerate(lines, 1):
                    if line.strip():
                        try:
                            documents.append(Document.model_validate_json(line))
                        except ValidationError:
                            raise ValueError(f"invalid JSONL document at {file.name}:{index}") from None
        else:
            if file.stat().st_size > 96_003:
                raise ValueError(f"text file exceeds the input limit: {file.name}")
            display_path = file.relative_to(path).as_posix() if path.is_dir() else file.name
            try:
                documents.append(Document(
                    source_id=display_path[:180], title=file.stem[:180],
                    text=file.read_text(encoding="utf-8-sig"),
                ))
            except ValidationError:
                raise ValueError(f"empty or oversized text document: {file.name}") from None
    if not documents:
        raise ValueError("the input contains no supported documents")
    return documents


def run(
    documents: list[Document], extractor: Extractor, store: Store, output: Path, day: date
) -> dict:
    stats = {"submitted": len(documents), "batch_duplicates": 0, "cache_hits": 0, "extracted": 0}
    seen = set()
    errors = []
    for document in documents:
        normalized = clean_text(document.text)
        if not normalized:
            errors.append({"source_id": document.source_id, "error": "empty text after cleaning"})
            continue
        digest = sha256(normalized.encode("utf-8")).hexdigest()
        if digest in seen:
            stats["batch_duplicates"] += 1
            continue
        seen.add(digest)
        result = store.cached(digest, extractor.engine)
        if result is not None:
            stats["cache_hits"] += 1
        else:
            try:
                result = extractor.extract(normalized)
            except ExtractionError as error:
                errors.append({"source_id": document.source_id, "error": str(error)})
                continue
            except ValidationError:
                errors.append({"source_id": document.source_id, "error": "facts exceed schema limits"})
                continue
            stats["extracted"] += 1
        store.record(digest, extractor.engine, document, result, day)
    rows = store.for_date(day)
    location = export_reports(output, rows, day)
    return {
        "engine": extractor.engine, "report_date": day.isoformat(), **stats,
        "failed": len(errors), "report_documents": len(rows),
        "report_metrics": sum(len(row.result.metrics) for row in rows),
        "report_directory": str(location), "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "api"), default="mock")
    parser.add_argument("--input", type=Path, help="One text/JSONL file or a directory of inputs")
    parser.add_argument("--output", type=Path, default=Path("outputs"))
    parser.add_argument("--database", type=Path, help="Defaults to the output folder's SQLite file")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--provider", choices=tuple(PROVIDERS))
    parser.add_argument("--model")
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args()

    with ExitStack() as stack:
        try:
            documents = read_documents(args.input) if args.input else mock_documents()
            if args.mode == "api":
                settings = Settings.from_env(args.env_file, args.provider, args.model)
                client = stack.enter_context(httpx.Client(
                    timeout=httpx.Timeout(35, connect=10), follow_redirects=False
                ))
                extractor = LlmExtractor(settings, client)
            else:
                extractor = MockExtractor()
        except (ValueError, UnicodeError, OSError) as error:
            parser.error(str(error))
        database = args.database or args.output / "extractions.sqlite3"
        store = stack.enter_context(Store(database))
        summary = run(documents, extractor, store, args.output, args.date)
    print(json.dumps(summary, indent=2, ensure_ascii=True))
    return int(summary["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
