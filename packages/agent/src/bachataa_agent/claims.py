"""Assessing health claims with configurable fields, verdicts and risk tiers.

The categories come from https://github.com/sarabehnamian/health-misinfo-detection
(MIT License, Copyright (c) 2026 Sara Behnamian, Zeinab Shahbazi, Zahra Shahbazi, and
Sadiqa Jafari).
"""

from collections.abc import Sequence
from typing import Any, Literal, NamedTuple

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field, create_model

from bachataa_agent.config import AgentConfig

# What the known names mean. Names configured without an entry here are used as they are.
FIELD_MEANINGS = {
    "product": "The supplement, medicine or substance.",
    "claimed_effect": "What it is said to do.",
    "target_condition": 'The health condition, or "general health".',
    "claim_strength": "definitive (stated as fact), suggestive (implied) or anecdotal (a story).",
    "verbatim_quote": "The user's exact words that make the claim, at most 100 words.",
    "risk_category": "supplement_efficacy, drug_misuse, disease_cure, weight_loss, detox, "
    "anti_aging, mental_health or other.",
}
VERDICT_MEANINGS = {
    "SUPPORTED": "good-quality evidence confirms the claim",
    "UNSUPPORTED": "no relevant evidence was found for or against it",
    "EXAGGERATED": "there is some evidence, but the claim overstates it",
    "CONTRADICTED": "the evidence refutes it",
    "DANGEROUS": "acting on it goes against safety data, such as an interaction, toxicity or "
    "delaying a proven treatment",
}
RISK_MEANINGS = {
    "LOW": "unlikely to cause harm",
    "MODERATE": "could waste money or delay treatment",
    "HIGH": "could cause direct harm, such as stopping a medicine",
    "CRITICAL": "dangerous advice aimed at vulnerable people, such as cancer patients, "
    "pregnant women or children",
}


class Assessment(NamedTuple):
    claim: str
    verdict: str
    risk: str
    reasoning: str


def read_assessment(arguments: dict[str, Any]) -> Assessment | None:
    """Return a recorded assessment, or None if it does not say what is claimed.

    The claim is put together from its parts, never from the user's own words.
    """
    claim = arguments["claim"]
    product, effect = claim.get("product"), claim.get("claimed_effect")
    if not product or not effect:
        return None
    condition = claim.get("target_condition")
    text = f"{product}: {effect}" + (f" ({condition})" if condition else "")
    return Assessment(text, arguments["verdict"], arguments["risk_tier"], arguments["reasoning"])


def _explain(names: Sequence[str], meanings: dict[str, str]) -> str:
    known = {name.casefold(): meaning for name, meaning in meanings.items()}
    return "; ".join(
        f"{name}: {known[name.casefold()]}" if name.casefold() in known else name
        for name in names
    )


def assessment_tool(config: AgentConfig) -> BaseTool | None:
    """Return the tool that records an assessment, or None if the lists are not configured."""
    if not config.claim_fields:
        return None

    claim_fields: dict[str, Any] = {
        name: (
            str | None,
            Field(description=FIELD_MEANINGS.get(name, "") + " Null if not mentioned."),
        )
        for name in config.claim_fields
    }
    claim = create_model("Claim", __config__=ConfigDict(extra="forbid"), **claim_fields)
    arguments: type[BaseModel] = create_model(
        "ClaimAssessment",
        __config__=ConfigDict(extra="forbid"),
        claim=(claim, ...),
        verdict=(
            Literal[tuple(config.verdicts)],
            Field(description=_explain(config.verdicts, VERDICT_MEANINGS)),
        ),
        risk_tier=(
            Literal[tuple(config.risk_tiers)],
            Field(
                description="The harm that acting on the claim could do. "
                + _explain(config.risk_tiers, RISK_MEANINGS)
            ),
        ),
        reasoning=(str, Field(description="Why, from the evidence found. At most 50 words.")),
    )

    async def record_claim_assessment(**assessment: Any) -> str:
        return (
            f"Recorded. Tell the user the verdict ({assessment['verdict']}) and the risk "
            f"({assessment['risk_tier']})."
        )

    return StructuredTool.from_function(
        coroutine=record_claim_assessment,
        name="record_claim_assessment",
        description=(
            "Record the assessment of one health claim, after looking up evidence and before "
            "replying. Call it once per claim."
        ),
        args_schema=arguments,
        # Lets the model correct a value that is not on the lists.
        handle_validation_error=True,
    )
