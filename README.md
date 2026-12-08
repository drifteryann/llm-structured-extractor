# LLM Structured Extractor

A Python pipeline that converts mixed Chinese–English funding briefs, hardware specifications, and industry summaries into typed records. It normalizes explicit currencies and technical units, classifies documents, checks the source evidence for numeric facts, and exports a daily Excel workbook and Markdown brief from SQLite.

The offline demo processes **15 fictional documents** and extracts **17 technical metrics**. It runs without credentials or a model connection.

## Architecture

```text
 TXT / Markdown / JSONL / synthetic fixtures
                    |
                    v
   Unicode cleanup + currency/unit normalization
                    |
                    v
        SHA-256 dedup + SQLite cache lookup
                    |
         +----------+----------+
         | hit                 | miss
         v                     v
  Cached extraction      Local rules / hosted LLM
         |                     |
         |                     v
         |         Pydantic + numeric evidence checks
         |                     |
         +----------+----------+
                    v
            Daily SQLite index
                    |
             +------+------+
             v             v
          Excel         Markdown
```

## Quick start

Use Python 3.10 or newer. From the repository root, install the dependencies and run the demo.

**macOS or Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py --date 2026-01-15
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --date 2026-01-15
```

Run the same command again to see 15 cache hits and zero new extractions. Use `--output` to keep demo and real outputs in separate databases.

## Input formats

Use `--input` with a UTF-8 `.txt`, `.md`, `.jsonl` file, or a directory containing those files. Markdown is read as text. Input directories are searched recursively for supported files, excluding hidden paths and symlinks.

```sh
python main.py --input ./documents --output ./local-report
```

JSONL accepts one object per line. The three fields below are required. Each document supports up to 24,000 characters.

```jsonl
{"source_id":"spec-001","title":"Edge accelerator","text":"Company: Example Compute\nIndustrial accelerator specifications\nClock: 1.8 GHz\nPower: 850 mW"}
```

## Hosted extraction

Copy [the environment template](.env.example) to `.env`. Select a provider and set `LLM_MODEL` to a Chat Completions-compatible model available to your account. Fill only the credential field for the selected provider.

| `LLM_PROVIDER` | Credential | Interface |
| --- | --- | --- |
| `openai` | `OPENAI_API_KEY` | [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat/create) |
| `claude` | `ANTHROPIC_API_KEY` | [Claude's OpenAI compatibility layer](https://docs.anthropic.com/en/api/openai-sdk) |
| `gemini` | `GEMINI_API_KEY` | [Gemini's OpenAI compatibility layer](https://ai.google.dev/gemini-api/docs/openai) |

`ANTHROPIC_WORKSPACE_ID` is optional and can be set for keys that require workspace selection. Environment variables already set in the process take precedence over `.env`. The environment file is ignored by Git.

```sh
python main.py --mode api --input ./documents --output ./provider-report
```

API mode sends normalized document text to the selected provider, so use it only with documents approved for that provider. Mock mode performs no external requests. The client prompts with the Pydantic JSON Schema and validates the response locally across all three interfaces. Numeric evidence must be a verbatim substring of the normalized input and contain the claimed value and currency or unit. The client retries transient requests with bounded backoff and requests one corrected answer for invalid JSON, schema, or evidence. Failed documents are reported individually, and partial runs return a nonzero exit status.

## Records and normalization

| Field | Contract |
| --- | --- |
| `intent` | `funding`, `hardware_spec`, `industry_brief`, or `other`. |
| `sector` | `deep_tech`, `consumer_electronics`, `enterprise_services`, or `other`. |
| `entity` and `round` | Optional entity name and controlled funding-round label. |
| `funding` | Optional currency, decimal amount in full currency units, and evidence. `USD 12.5 million` becomes `USD 12500000`. The pipeline does not infer a currency from a bare dollar symbol or perform FX conversion. |
| `metrics` | Deduplicated metric name, decimal value, canonical unit, and evidence. `1.8 GHz` becomes `1800 MHz`, and `850 mW` becomes `0.85 W`. Storage units stay distinct. |

The SQLite cache key pairs the SHA-256 of normalized text with the extraction engine and schema version. The daily report index has one entry per content hash and reporting date. An exact normalized-text match skips a repeat model request for the same engine. Raw input text is not stored in SQLite. Reports can contain numeric evidence excerpts, extracted metadata, and the supplied titles.

The daily report is an ingestion-date view. It defaults to the current UTC date. `--date` selects a specific snapshot date. It does not infer news publication dates.

## Output

```text
outputs/
  extractions.sqlite3
  report-2026-01-15-<run-id>/
    extractions.xlsx
    daily-brief.md
```

The workbook has filterable **Summary**, **Documents**, and **Metrics** sheets. Numeric cells use Excel number formats, and extracted strings are written as text to keep spreadsheet formulas inert. The Markdown brief groups sector and intent counts, funding events, and evidence-backed metric observations.

A first demo run prints a JSON summary like this excerpt.

```json
{
  "engine": "mock:rules:v1",
  "submitted": 15,
  "cache_hits": 0,
  "extracted": 15,
  "failed": 0,
  "report_documents": 15,
  "report_metrics": 17
}
```

## Modules and verification

| File | Responsibility |
| --- | --- |
| `cleaner.py` | Unicode and whitespace cleanup, full-currency conversion, and technical-unit normalization. |
| `models.py` | Strict Pydantic contracts with controlled categories, bounded decimals, and forbidden extra fields. |
| `extractor.py` | Offline rules, hosted API routing, bounded retries, and evidence validation. |
| `exporter.py` | SQLite cache and report index, workbook formatting, and atomic report-folder publishing. |
| `mock_data.py` | Fifteen fictional bilingual funding, hardware, and industry fixtures. |
| `main.py` | Text ingestion, deduplication, orchestration, and JSON run summaries. |

Run `python -m unittest discover -s tests -v`. The regression suite uses temporary databases and simulated provider responses. It covers normalization, all three request routes, retries and invalid evidence, idempotent reruns, report contents, and formula-safe Excel text.

Licensed under [MIT](LICENSE).
