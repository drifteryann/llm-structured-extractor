"""Normalize bilingual prose, currency amounts, and physical units."""

from __future__ import annotations

from decimal import Decimal
import re
import unicodedata

DIGITS = r"[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?"
NUMBER = rf"(?<![0-9.,-]){DIGITS}"
SIGNED_NUMBER = rf"(?<![0-9.,-])-?{DIGITS}"
CURRENCIES = {
    "USD": "USD", "US$": "USD", "美元": "USD",
    "CNY": "CNY", "RMB": "CNY", "人民币": "CNY", "元": "CNY", "元人民币": "CNY",
    "EUR": "EUR", "€": "EUR", "欧元": "EUR",
    "GBP": "GBP", "£": "GBP", "英镑": "GBP",
}
SCALES = {
    "k": 1_000, "thousand": 1_000, "千": 1_000,
    "m": 1_000_000, "mn": 1_000_000, "million": 1_000_000, "百万": 1_000_000,
    "b": 1_000_000_000, "bn": 1_000_000_000, "billion": 1_000_000_000,
    "万": 10_000, "千万": 10_000_000, "亿": 100_000_000,
}
UNITS = {
    "GHz": ("MHz", "1000"), "MHz": ("MHz", "1"), "kHz": ("MHz", "0.001"),
    "kW": ("W", "1000"), "W": ("W", "1"), "mW": ("W", "0.001"),
    "mV": ("V", "0.001"), "V": ("V", "1"),
    "mAh": ("mAh", "1"), "Ah": ("mAh", "1000"),
    "Wh": ("Wh", "1"), "mWh": ("Wh", "0.001"),
    "TB": ("TB", "1"), "GB": ("GB", "1"), "MB": ("MB", "1"),
    "Gbps": ("Gbps", "1"), "GB/s": ("GB/s", "1"),
    "kg": ("g", "1000"), "g": ("g", "1"),
    "nm": ("nm", "1"), "μm": ("nm", "1000"), "um": ("nm", "1000"),
    "ms": ("ms", "1"), "μs": ("ms", "0.001"), "us": ("ms", "0.001"),
    "°C": ("°C", "1"), "%": ("%", "1"),
}


def _alternatives(values) -> str:
    return "|".join(re.escape(value) for value in sorted(values, key=len, reverse=True))


CUR = _alternatives(CURRENCIES)
SCALE = _alternatives(SCALES)
MONEY_PREFIX = re.compile(
    rf"(?<![A-Za-z0-9])(?P<currency>{CUR})[ \t]*(?P<value>{NUMBER})"
    rf"(?:[ \t]*(?P<scale>{SCALE})(?![A-Za-z]))?(?![0-9]|[.,][0-9])",
    re.IGNORECASE,
)
MONEY_SUFFIX = re.compile(
    rf"(?P<value>{NUMBER})(?:[ \t]*(?P<scale>{SCALE})(?![A-Za-z]))?"
    rf"[ \t]*(?P<currency>{CUR})(?![A-Za-z])",
    re.IGNORECASE,
)
UNIT_PATTERN = re.compile(
    rf"(?P<value>{SIGNED_NUMBER})[ \t]*(?P<unit>{_alternatives(UNITS)})(?![A-Za-z0-9/])"
)
CANONICAL_UNITS = tuple(dict.fromkeys(unit for unit, _ in UNITS.values()))
CANONICAL_MONEY = re.compile(
    rf"(?<![A-Za-z])(?P<currency>USD|CNY|EUR|GBP) (?P<value>{NUMBER})(?![0-9]|\.[0-9])"
)
CANONICAL_METRIC = re.compile(
    rf"(?P<value>{SIGNED_NUMBER}) (?P<unit>{_alternatives(CANONICAL_UNITS)})(?![A-Za-z0-9/])"
)


def decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _money(match: re.Match[str]) -> str:
    scale = SCALES.get((match["scale"] or "").lower(), 1)
    amount = Decimal(match["value"].replace(",", "")) * scale
    return f"{CURRENCIES[match['currency'].upper()]} {decimal_text(amount)}"


def _unit(match: re.Match[str]) -> str:
    unit, factor = UNITS[match["unit"]]
    value = Decimal(match["value"].replace(",", "")) * Decimal(factor)
    return f"{decimal_text(value)} {unit}"


def clean_text(raw: str) -> str:
    """Preserve content and line boundaries while standardizing known literals."""
    text = unicodedata.normalize("NFKC", raw.replace("\r\n", "\n").replace("\r", "\n"))
    text = "".join(
        char for char in text if char in "\n\t" or unicodedata.category(char) not in {"Cc", "Cf"}
    )
    text = text.replace("−", "-")
    text = MONEY_PREFIX.sub(_money, text)
    text = MONEY_SUFFIX.sub(_money, text)
    text = UNIT_PATTERN.sub(_unit, text)
    lines = []
    for line in text.splitlines():
        line = re.sub(r"^\s*[-*•▪]\s+", "", line.strip())
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line and not re.fullmatch(r"[-_=| ]+", line):
            lines.append(line)
    return "\n".join(lines)
