"""Configuration of the WhatsApp app."""

import json
from pathlib import Path
from typing import Annotated, Any, Self

from bachataa_agent import BaseConfig
from pydantic import (
    AfterValidator,
    AmqpDsn,
    BeforeValidator,
    Field,
    FilePath,
    Secret,
    model_validator,
)
from pydantic_settings import NoDecode

from bachataa_whatsapp.settings import normalize_number


def _split(value: Any) -> Any:
    """Accept a JSON list, or plain numbers separated by commas."""
    if not isinstance(value, str):
        return value
    if value.lstrip().startswith("["):
        return json.loads(value)
    return [part for part in value.split(",") if part.strip()]


PhoneNumber = Annotated[str, AfterValidator(normalize_number)]


class WhatsAppConfig(BaseConfig):
    server_whatsapp: PhoneNumber | None = None
    user_whatsapp: Annotated[list[PhoneNumber], NoDecode, BeforeValidator(_split)] = []
    bachataa_port: int = Field(default=8000, ge=1, le=65535)
    bachataa_data_dir: Path = Path("data")
    # Whether the dashboard has the Searches and Keywords pages.
    show_searches: bool = True
    show_keywords: bool = True

    # Certificate and private key (PEM) of the dashboard. None: plain HTTP.
    bachataa_tls_cert: FilePath | None = None
    bachataa_tls_key: FilePath | None = None

    # RabbitMQ that holds messages until they are answered. None turns this off.
    rabbitmq_url: Secret[AmqpDsn] | None = None
    # How long a message may wait there, in seconds. Older ones are not answered.
    queue_ttl: int = Field(default=600, gt=0)
    # How many chats are handled at the same time.
    queue_concurrency: int = Field(default=4, gt=0)

    @model_validator(mode="after")
    def _check_tls(self) -> Self:
        if (self.bachataa_tls_cert is None) != (self.bachataa_tls_key is None):
            raise ValueError("set BACHATAA_TLS_CERT and BACHATAA_TLS_KEY together, or neither")
        return self

    @property
    def https(self) -> bool:
        return self.bachataa_tls_cert is not None

    @property
    def dashboard_url(self) -> str:
        return f"{'https' if self.https else 'http'}://localhost:{self.bachataa_port}"
