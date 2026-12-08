"""Strict contracts for source documents and extraction results."""

from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


class Intent(str, Enum):
    FUNDING = "funding"
    HARDWARE_SPEC = "hardware_spec"
    INDUSTRY_BRIEF = "industry_brief"
    OTHER = "other"


class Sector(str, Enum):
    DEEP_TECH = "deep_tech"
    CONSUMER_ELECTRONICS = "consumer_electronics"
    ENTERPRISE_SERVICES = "enterprise_services"
    OTHER = "other"


class Currency(str, Enum):
    CNY = "CNY"
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"


class Round(str, Enum):
    ANGEL = "angel"
    PRE_SEED = "pre_seed"
    SEED = "seed"
    PRE_A = "pre_a"
    SERIES_A = "series_a"
    SERIES_A_PLUS = "series_a_plus"
    SERIES_B = "series_b"
    SERIES_B_PLUS = "series_b_plus"
    SERIES_C = "series_c"
    SERIES_D = "series_d"
    STRATEGIC = "strategic"
    OTHER = "other"


Label = Annotated[str, StringConstraints(min_length=1, max_length=180)]
Evidence = Annotated[str, StringConstraints(min_length=1, max_length=240)]
Number = Annotated[Decimal, Field(allow_inf_nan=False, max_digits=22, decimal_places=8)]


class Document(StrictModel):
    source_id: Label
    title: Label
    text: Annotated[str, StringConstraints(min_length=1, max_length=24_000)]


class FundingAmount(StrictModel):
    currency: Currency
    amount: Annotated[Number, Field(gt=0)]
    evidence: Evidence


class Metric(StrictModel):
    name: Label
    value: Number
    unit: Annotated[str, StringConstraints(min_length=1, max_length=12)]
    evidence: Evidence


class Extraction(StrictModel):
    intent: Intent
    sector: Sector
    entity: Label | None = None
    funding: FundingAmount | None = None
    round: Round | None = None
    metrics: list[Metric] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def funding_is_for_funding_documents(self) -> Extraction:
        if self.intent is not Intent.FUNDING and (self.funding is not None or self.round is not None):
            raise ValueError("funding and round belong to funding documents")
        return self
