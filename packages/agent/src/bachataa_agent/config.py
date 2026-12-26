"""Configuration read from environment variables and the .env file."""

from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, RedisDsn, SecretStr, StringConstraints, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseConfig(BaseSettings):
    """Parent of every configuration class. A field is read from the variable of its name.

    Environment variables win over .env, which is looked up in the working directory.
    Lists are written as JSON: NAME='["one", "two"]'.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        # Each class reads only its own part of the shared .env.
        extra="ignore",
        frozen=True,
        # Values can be secrets or phone numbers: keep them out of error messages.
        hide_input_in_errors=True,
    )


def _unique(values: list[str]) -> list[str]:
    if len({value.casefold() for value in values}) != len(values):
        raise ValueError("values must be unique")
    return values


Names = Annotated[
    list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]],
    AfterValidator(_unique),
]


class AgentConfig(BaseConfig):
    # None leaves credentials to the Anthropic SDK, such as an `ant auth login` session.
    anthropic_api_key: SecretStr | None = None
    brain_model: str = "claude-opus-5-6"
    brain_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    translate_model: str = "claude-haiku-5-5"
    # Reads images, such as screenshots.
    image_model: str = "claude-haiku-5-5"
    # Whisper model, run locally. Smaller ones, such as "small", are faster but less accurate.
    transcribe_model: str = "large-v3-turbo"
    # "auto" uses the graphics chip (mps) on Apple Silicon, about 3 times as fast as the CPU.
    transcribe_device: Literal["auto", "cpu", "mps"] = "auto"
    ncbi_api_key: SecretStr | None = None

    openfda_api_key: SecretStr | None = None

    # Redis that keeps answers for questions asked again. None turns this off.
    redis_url: RedisDsn | None = None
    # How long an answer is kept, in seconds. 24 hours.
    cache_ttl: int = Field(default=86400, gt=0)

    # Supplements it may look up in NIH fact sheets. None allows all that are available.
    supplements: Names | None = None

    # What to read from a health claim, and the values an assessment may use. Leaving all three
    # empty turns assessments off. claims.py explains the known names to the model.
    claim_fields: Names = []
    verdicts: Names = []
    risk_tiers: Names = []

    @model_validator(mode="after")
    def _check_assessment(self) -> Self:
        lists = (self.claim_fields, self.verdicts, self.risk_tiers)
        if any(lists) and not all(lists):
            raise ValueError("set CLAIM_FIELDS, VERDICTS and RISK_TIERS together, or none of them")
        if not all(name.isidentifier() and not name.startswith("_") for name in self.claim_fields):
            raise ValueError("CLAIM_FIELDS may contain only letters, digits and underscores")
        return self
