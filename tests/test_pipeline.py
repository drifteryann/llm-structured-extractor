"""Live-service-free regression coverage for extraction and report contracts."""

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

import httpx
from openpyxl import load_workbook

from cleaner import clean_text
from exporter import Store
from extractor import ExtractionError, LlmExtractor, MockExtractor, PROVIDERS, Settings
from main import read_documents, run
from mock_data import mock_documents
from models import Document

DATE = date(2026, 1, 15)
VALID = {
    "intent": "hardware_spec",
    "sector": "deep_tech",
    "metrics": [{"name": "power", "value": "0.85", "unit": "W", "evidence": "0.85 W"}],
}


def response(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


class PipelineTests(unittest.TestCase):
    def test_bilingual_cleaning_and_exact_amounts(self):
        raw = "• 融资 2.8亿元人民币\nUSD 12.5 million.\n规格：１.８ＧＨｚ / 850mW / −20°C"
        cleaned = clean_text(raw)
        self.assertEqual(cleaned, "融资 CNY 280000000\nUSD 12500000.\n规格:1800 MHz / 0.85 W / -20 °C")
        self.assertEqual(clean_text(cleaned), cleaned)
        data = MockExtractor().extract("公司: 测试企业\n宣布完成B轮融资 CNY 280000000。")
        self.assertEqual(data.funding.amount, Decimal("280000000"))
        self.assertEqual(data.round.value, "series_b")

    def test_all_providers_use_correct_routes_and_validate(self):
        for provider, (_, url) in PROVIDERS.items():
            with self.subTest(provider=provider):
                def handler(request):
                    self.assertEqual(str(request.url), url)
                    self.assertEqual(request.headers["Authorization"], "Bearer demo")
                    messages = json.loads(request.content)["messages"]
                    self.assertEqual(json.loads(messages[1]["content"])["document"], "Power: 0.85 W")
                    self.assertNotIn("demo", messages[1]["content"])
                    return response(json.dumps(VALID))
                with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                    data = LlmExtractor(Settings(provider, "offline-test", "demo"), client)
                    self.assertEqual(data.extract("Power: 0.85 W").metrics[0].value, Decimal("0.85"))

    def test_retry_and_reject_ungrounded_metrics(self):
        bad_data = {**VALID, "metrics": [{**VALID["metrics"][0], "value": "9.0"}]}
        responses = iter([
            httpx.Response(429, headers={"Retry-After": "1"}),
            response(json.dumps(bad_data)),
            response(json.dumps(VALID)),
        ])
        delays = []
        with httpx.Client(transport=httpx.MockTransport(lambda _: next(responses))) as client:
            extractor = LlmExtractor(Settings("openai", "offline-test", "demo"), client, pause=delays.append)
            self.assertEqual(extractor.extract("Power: 0.85 W").metrics[0].value, Decimal("0.85"))
        self.assertEqual(delays, [1.0])
        bad_data["metrics"][0]["value"] = "9.0"
        with httpx.Client(transport=httpx.MockTransport(lambda _: response(json.dumps(bad_data)))) as client:
            extractor = LlmExtractor(Settings("openai", "offline-test", "demo"), client)
            with self.assertRaisesRegex(ExtractionError, "validation"):
                extractor.extract("Power: 0.85 W")

    def test_database_dedup_cache_and_report_outputs(self):
        documents = mock_documents()
        extra = documents[0].model_copy(update={"source_id": "duplicate-source"})
        with tempfile.TemporaryDirectory() as folder, Store(Path(folder) / "test.sqlite3") as store:
            out = Path(folder)
            first = run([*documents, extra], MockExtractor(), store, out, DATE)
            second = run(documents, MockExtractor(), store, out, DATE)
            self.assertEqual((first["extracted"], first["batch_duplicates"], first["failed"]), (15, 1, 0))
            self.assertEqual((second["cache_hits"], second["extracted"]), (15, 0))
            self.assertEqual(store.connection.execute("SELECT COUNT(*) FROM extractions").fetchone()[0], 15)
            self.assertEqual(len(store.for_date(DATE)), 15)
            location = Path(second["report_directory"])
            with (location / "extractions.xlsx").open("rb") as handle:
                book = load_workbook(handle)
                self.assertEqual(book.sheetnames, ["Summary", "Documents", "Metrics"])
                self.assertEqual(book["Documents"].max_row, 16)
                self.assertEqual(book["Metrics"].max_row, 18)
                book.close()
            self.assertIn("## Funding activity", (location / "daily-brief.md").read_text())

    def test_jsonl_and_formula_safe_workbook(self):
        with tempfile.TemporaryDirectory() as folder, Store(Path(folder) / "test.sqlite3") as store:
            root = Path(folder)
            path = root / "safe.jsonl"
            path.write_text(Document(
                source_id="fixture", title="=1+1",
                text="Company: Phantom Devices\nEarbud specifications: 220mAh",
            ).model_dump_json())
            summary = run(read_documents(path), MockExtractor(), store, root, DATE)
            path = Path(summary["report_directory"]) / "extractions.xlsx"
            with path.open("rb") as handle:
                book = load_workbook(handle)
                self.assertEqual(book["Documents"]["C2"].data_type, "s")
                self.assertEqual(book["Documents"]["C2"].value, "=1+1")
                book.close()


if __name__ == "__main__":
    unittest.main()
