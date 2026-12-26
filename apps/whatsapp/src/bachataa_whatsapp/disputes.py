"""Second opinions on claim assessments from the jurors of Kleros, a decentralized court.

The owner writes what is sent, because evidence there is public and permanent: nothing real is
taken from a chat. Without a key, `kleros_mock.py` can play the part of the service, and only
then does `reviews.py` file disputes by itself.

Creating a dispute costs money and is not idempotent, so a request whose outcome is unknown is
never sent again.
"""

import asyncio
import base64
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote
from typing import Annotated, Any, Literal

import aiosqlite
import httpx2
from bachataa_agent import AgentConfig, BaseConfig, OnSend, Toxicity
from bachataa_agent.outgoing import request_hooks
from fastapi import FastAPI, HTTPException, Request
from loguru import logger
from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    HttpUrl,
    SecretStr,
    StringConstraints,
)

from bachataa_whatsapp import kleros_mock
from bachataa_whatsapp.audit import Detail
from bachataa_whatsapp.auth import Session
from bachataa_whatsapp.redaction import link_has_personal_data, redact

# Jurors judge the check, not medicine. For real disputes the template that Kleros sets up for
# the key must have the same question and answers.
QUESTION = "Do the cited sources support this verdict?"
RULINGS = {
    0: "Jurors refused to decide",
    1: "The verdict stands",
    2: "The verdict should change",
}
# The service gives up on a new dispute after 3 minutes. Stopping earlier would hide the outcome.
WRITE_TIMEOUT = 200
READ_TIMEOUT = 15
# Kleros asks for 30 seconds between checks of a dispute.
CHECK_INTERVAL = 30
TOXICITY_TIMEOUT = 15

type CheckWording = Callable[[str], Awaitable[Toxicity]]
type Mode = Literal["off", "mock", "live"]


class KlerosConfig(BaseConfig):
    # Plays the service on this computer. Wins over the key, so that a demo never spends money.
    kleros_mock: bool = False
    # What the simulated jurors decide: a key of RULINGS.
    kleros_mock_ruling: int = Field(default=1, ge=0, le=2)
    kleros_api_key: SecretStr | None = None
    kleros_url: HttpUrl = HttpUrl("https://kleros-dispute-service.fly.dev/mcp")
    # Where disputes are read. The key decides where they are created.
    kleros_chain: Literal["arbitrum-sepolia-testnet", "arbitrum-one"] = "arbitrum-sepolia-testnet"

    @property
    def mode(self) -> Mode:
        if self.kleros_mock:
            return "mock"
        return "live" if self.kleros_api_key else "off"


class KlerosError(Exception):
    """The service refused, and nothing was done."""


class UnknownOutcome(Exception):
    """The request may have been carried out. It must not be repeated."""


class ToxicText(Exception):
    """The wording is not fit for jurors. Nothing was stored or sent to Kleros."""

    def __init__(self, toxicity: Toxicity) -> None:
        found = ", ".join(toxicity.reasons) or "offensive wording"
        super().__init__(f"Not filed. Toxicity: {toxicity.level} ({found}). Reword it neutrally.")
        self.toxicity = toxicity


class NotChecked(Exception):
    """The wording could not be checked, so nothing was filed."""


Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


def _check_link(link: HttpUrl) -> HttpUrl:
    if link.username or link.password or link_has_personal_data(unquote(str(link))):
        raise ValueError("A source link holds personal data, such as an email address")
    return link


class NewDispute(BaseModel):
    claim: Line
    verdict: Line
    risk: Line
    reasoning: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    sources: list[Annotated[HttpUrl, AfterValidator(_check_link)]] = Field(min_length=1, max_length=5)
    # That the owner knows it will be public for good.
    public: Literal[True]


class Dispute(BaseModel):
    id: int = 0
    created_at: float
    simulated: bool
    chain: str
    claim: str
    verdict: str
    risk: str
    reasoning: str
    sources: list[str]
    # The kinds of personal data that were removed from the text, not the data.
    redacted: list[str] = []
    # "unknown": it may exist at Kleros, so filing it again could pay twice.
    filing: Literal["pending", "filed", "failed", "unknown"] = "pending"
    evidence: Literal["pending", "submitted", "failed", "unknown"] = "pending"
    problem: str | None = None
    core_id: str | None = None
    tx_hash: str | None = None
    file_uri: str | None = None
    # The period: Evidence, Commit, Vote, Appeal or Executed.
    status: str | None = None
    # None while no answer leads. Can still change until `final`.
    ruling: int | None = None
    final: bool = False
    deadline: float | None = None
    checked_at: float = 0
    # Identifies the question it came from, if it came from a chat.
    question: str | None = None
    # Only of simulated disputes, and worked out anew each time.
    jurors: list[kleros_mock.Juror] = []


class Disputes(BaseModel):
    mode: Mode
    question: str
    rulings: dict[int, str]
    # What the form offers.
    verdicts: list[str]
    risks: list[str]
    disputes: list[Dispute]


def _read_answer(body: str) -> dict[str, Any]:
    """Return the result of a tool call from an answer framed as server-sent events."""
    data = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")]
    message = json.loads("".join(data) or body)
    if error := message.get("error"):
        raise KlerosError(f"Kleros refused the request: {error.get('message')}")
    result = message["result"]
    text = "".join(part.get("text", "") for part in result["content"])
    if result.get("isError"):
        raise KlerosError(text)
    # A warning can stand before the JSON.
    return json.loads(text[text.index("{") :])


# Codes that say that nothing was sent. All others leave the outcome of a write open.
NOTHING_SENT = (
    "WRITE_IN_PROGRESS INSUFFICIENT_BALANCE COST_CEILING_EXCEEDED ALIASES_REQUIRED "
    "UNKNOWN_ALIAS_SLOT INVALID_ALIASES ZERO_ADDRESS_ALIAS TEMPLATE_INVALID POLICY_URI_INVALID "
    "RULING_OPTIONS_INVALID COURT_OUT_OF_RANGE JURORS_INVALID CHAIN_NOT_SUPPORTED WRONG_CHAIN "
    "DISPUTE_INVALID NAME_INVALID DESCRIPTION_INVALID FILE_URI_INVALID EVIDENCE_INVALID "
    "DISPUTE_NOT_FOUND DISPUTE_NOT_ADDRESSABLE SIMULATION_REVERTED TRANSACTION_REVERTED "
).split()


class KlerosClient:
    def __init__(self, http: httpx2.AsyncClient, url: str, key: str) -> None:
        self._http = http
        self._url = url
        self._key = key

    async def _call(self, tool: str, arguments: dict[str, Any], seconds: float) -> dict[str, Any]:
        response = await self._http.post(
            self._url,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments},
            },
            headers={
                "Authorization": f"Bearer {self._key}",
                "Accept": "application/json, text/event-stream",
            },
            timeout=seconds,
        )
        if response.status_code in (400, 401, 406, 413, 429):
            raise KlerosError(f"Kleros refused the request ({response.status_code}).")
        response.raise_for_status()
        return _read_answer(response.text)

    async def _write(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            result = await self._call(tool, arguments, WRITE_TIMEOUT)
        except KlerosError as error:
            text = str(error)
            if text.startswith("Kleros refused") or text.startswith(tuple(NOTHING_SENT)):
                raise
            raise UnknownOutcome(text) from error
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            raise UnknownOutcome(f"No clear answer from Kleros ({type(error).__name__}).") from error
        if result.get("status") == "simulated":
            raise KlerosError("This key only simulates, so nothing was filed.")
        if result.get("status") != "mined":
            raise UnknownOutcome(f"Not confirmed yet. Transaction: {result.get('txHash')}")
        return result

    async def create(self) -> dict[str, Any]:
        return await self._write("dispute_create", {"aliases": {}})

    async def pin(self, content: bytes) -> str:
        attachment = base64.b64encode(content).decode()
        result = await self._call(
            "evidence_pin", {"attachment": attachment, "extension": "json"}, WRITE_TIMEOUT
        )
        if result.get("status") != "published":
            raise KlerosError("The evidence file was not published.")
        return result["fileURI"]

    async def submit(self, core_id: str, description: str, file_uri: str) -> None:
        await self._write(
            "evidence_submit",
            {
                "dispute": core_id,
                "name": "Nevermore claim assessment",
                "description": description,
                "fileUri": file_uri,
                "fileTypeExtension": "json",
            },
        )

    async def get(self, core_id: str, chain: str) -> dict[str, Any] | None:
        result = await self._call("dispute_get", {"id": core_id, "chain": chain}, READ_TIMEOUT)
        return result["items"][0] if result["items"] else None


class DisputeStore:
    def __init__(
        self,
        db: aiosqlite.Connection,
        config: KlerosConfig,
        client: KlerosClient | None,
        check_wording: CheckWording,
    ) -> None:
        self._check_wording = check_wording
        self._db = db
        self._client = client
        self.mode = config.mode
        self._mock_ruling = config.kleros_mock_ruling
        self._chain = kleros_mock.CHAIN if self.mode == "mock" else config.kleros_chain
        # Kleros takes one write at a time per key.
        self._writing = asyncio.Lock()
        self._checking = asyncio.Lock()

    async def _save(self, dispute: Dispute) -> None:
        await self._db.execute(
            "UPDATE disputes SET data = ? WHERE id = ?", (dispute.model_dump_json(), dispute.id)
        )
        await self._db.commit()

    async def close_interrupted(self) -> None:
        """Mark what a shutdown cut off. It may have reached Kleros."""
        for dispute in await self.all():
            if dispute.filing == "pending":
                dispute.filing = "unknown"
            elif dispute.filing == "filed" and dispute.evidence == "pending":
                dispute.evidence = "unknown"
            else:
                continue
            dispute.problem = "Nevermore stopped before Kleros answered."
            await self._save(dispute)

    async def all(self) -> list[Dispute]:
        async with self._db.execute("SELECT id, data FROM disputes ORDER BY id DESC") as cursor:
            return [
                Dispute.model_validate_json(data).model_copy(update={"id": number})
                for number, data in await cursor.fetchall()
            ]

    async def shown(self) -> list[Dispute]:
        """Return the disputes for the page, those that are simulated with their jurors."""
        disputes = await self.all()
        for dispute in disputes:
            if dispute.simulated and dispute.core_id:
                ruling = dispute.ruling if dispute.final else self._mock_ruling
                dispute.jurors = kleros_mock.simulated_jurors(dispute.core_id, ruling or 0)
        return disputes

    async def about(self, question: str) -> Dispute | None:
        """Return the newest dispute about a question, unless it could not be filed."""
        for dispute in await self.all():
            if (
                dispute.question == question
                and dispute.simulated == (self.mode == "mock")
                and dispute.filing != "failed"
            ):
                return dispute
        return None

    async def follow(self, dispute_id: int, contact: str, language: str) -> None:
        await self._db.execute(
            "INSERT OR IGNORE INTO followers (dispute_id, contact, language) VALUES (?, ?, ?)",
            (dispute_id, contact, language),
        )
        await self._db.commit()

    async def followers(self) -> list[tuple[int, str, str]]:
        """Return who still waits for a result: the dispute, the contact and the language."""
        async with self._db.execute(
            "SELECT dispute_id, contact, language FROM followers"
        ) as cursor:
            return [(row[0], row[1], row[2]) for row in await cursor.fetchall()]

    async def unfollow(self, dispute_id: int, contact: str) -> None:
        await self._db.execute(
            "DELETE FROM followers WHERE dispute_id = ? AND contact = ?", (dispute_id, contact)
        )
        await self._db.commit()

    async def file(self, new: NewDispute, question: str | None = None) -> Dispute:
        if self._client is None:
            raise KlerosError("Kleros is not set up.")
        # Before anything is stored or sent. Every dispute comes through here.
        claim, reasoning = redact(new.claim), redact(new.reasoning)
        links = [unquote(str(url)) for url in new.sources]
        try:
            async with asyncio.timeout(TOXICITY_TIMEOUT):
                toxicity = await self._check_wording(
                    "\n".join([claim.text, reasoning.text, *links])
                )
        except Exception as error:
            logger.warning("Could not check the wording: {}", type(error).__name__)
            raise NotChecked("The wording could not be checked, so nothing was filed.") from error
        if toxicity.level != "clean":
            raise ToxicText(toxicity)
        dispute = Dispute(
            created_at=time.time(),
            simulated=self.mode == "mock",
            chain=self._chain,
            question=question,
            sources=[str(url) for url in new.sources],
            claim=claim.text,
            reasoning=reasoning.text,
            verdict=new.verdict,
            risk=new.risk,
            redacted=list(dict.fromkeys(claim.kinds + reasoning.kinds)),
        )
        async with self._writing:
            # Stored first, so that a crash cannot hide a dispute that was paid for.
            cursor = await self._db.execute(
                "INSERT INTO disputes (data) VALUES (?)", (dispute.model_dump_json(),)
            )
            await self._db.commit()
            dispute.id = cursor.lastrowid or 0
            try:
                result = await self._client.create()
                dispute.core_id, dispute.tx_hash = result["coreDisputeID"], result.get("txHash")
                dispute.filing = "filed"
            except (KlerosError, UnknownOutcome) as error:
                dispute.filing = "unknown" if isinstance(error, UnknownOutcome) else "failed"
                dispute.problem = str(error)
            await self._save(dispute)
            if dispute.core_id:
                await self._add_evidence(self._client, dispute, dispute.core_id)
                await self._save(dispute)
        return dispute

    async def _add_evidence(self, client: KlerosClient, dispute: Dispute, core_id: str) -> None:
        document = dispute.model_dump(include={"claim", "verdict", "risk", "reasoning", "sources"})
        description = "\n".join(
            [
                QUESTION,
                f"Claim: {dispute.claim}",
                f"Verdict: {dispute.verdict} (risk: {dispute.risk})",
                f"Reasoning: {dispute.reasoning}",
                *(f"Source: {url}" for url in dispute.sources),
            ]
        )
        try:
            content = json.dumps({"question": QUESTION, **document}, ensure_ascii=False)
            dispute.file_uri = await client.pin(content.encode())
            await client.submit(core_id, description, dispute.file_uri)
            dispute.evidence = "submitted"
        except UnknownOutcome as error:
            dispute.evidence, dispute.problem = "unknown", str(error)
        except (KlerosError, httpx2.HTTPError, ValueError, KeyError) as error:
            dispute.evidence = "failed"
            dispute.problem = str(error) or type(error).__name__

    async def refresh(self) -> None:
        """Ask how the open disputes stand, but not more often than Kleros wants."""
        if self._client is None:
            return
        interval = 0 if self.mode == "mock" else CHECK_INTERVAL
        async with self._checking:
            for dispute in await self.all():
                if (
                    dispute.core_id is None
                    or dispute.final
                    # Those of the mock mean nothing to the real service, and the reverse.
                    or dispute.simulated != (self.mode == "mock")
                    # Still being filed, which would overwrite what is saved here.
                    or dispute.evidence == "pending"
                    or time.time() - dispute.checked_at < interval
                ):
                    continue
                dispute.checked_at = time.time()
                try:
                    item = await self._client.get(dispute.core_id, dispute.chain)
                    if item is not None:
                        ruling = None if item["tied"] else int(item["ruling"])
                        dispute.status, dispute.ruling = item["status"], ruling
                        dispute.final = bool(item["ruled"])
                        deadline = item.get("deadline")
                        is_time = isinstance(deadline, int | float)
                        dispute.deadline = deadline if is_time else None
                except (KlerosError, httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
                    # The page shows the last known state.
                    logger.warning("Could not check a dispute: {}", type(error).__name__)
                await self._save(dispute)


@asynccontextmanager
async def open_disputes(
    db_path: Path, config: KlerosConfig, on_send: OnSend, check_wording: CheckWording
) -> AsyncIterator[DisputeStore]:
    if config.mode == "mock":
        mock = kleros_mock.create_mock(config.kleros_mock_ruling, RULINGS)
        # In this process: nothing is sent, so there is nothing to report either.
        http = httpx2.AsyncClient(transport=httpx2.ASGITransport(mock))
        url, key = kleros_mock.URL, kleros_mock.KEY
    else:
        http = httpx2.AsyncClient(event_hooks=request_hooks(on_send))
        url = str(config.kleros_url)
        key = config.kleros_api_key.get_secret_value() if config.kleros_api_key else ""
    async with http, aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE IF NOT EXISTS disputes (id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
        )
        await db.execute(
            "CREATE TABLE IF NOT EXISTS followers (dispute_id INTEGER NOT NULL, "
            "contact TEXT NOT NULL, language TEXT NOT NULL, PRIMARY KEY (dispute_id, contact))"
        )
        await db.commit()
        client = None if config.mode == "off" else KlerosClient(http, url, key)
        store = DisputeStore(db, config, client, check_wording)
        await store.close_interrupted()
        yield store


def add_disputes(app: FastAPI, agent_config: AgentConfig) -> None:
    """Add the routes. Expects `audit` and `disputes` in the app's state."""

    async def current() -> Disputes:
        store: DisputeStore = app.state.disputes
        return Disputes(
            mode=store.mode,
            question=QUESTION,
            rulings=RULINGS,
            verdicts=agent_config.verdicts,
            risks=agent_config.risk_tiers,
            disputes=await store.shown(),
        )

    @app.get("/api/disputes")
    async def get_disputes(request: Request) -> Disputes:
        session: Session = request.state.session
        await app.state.audit.record_view(session.id, session.user.name, "disputes.view")
        await app.state.disputes.refresh()
        return await current()

    @app.post("/api/disputes")
    async def file_dispute(new: NewDispute, request: Request) -> Disputes:
        if new.verdict not in agent_config.verdicts or new.risk not in agent_config.risk_tiers:
            raise HTTPException(422, "Choose a verdict and a risk from the list")
        store: DisputeStore = app.state.disputes
        if store.mode == "off":
            raise HTTPException(409, "Kleros is not set up")
        actor = request.state.session.user.name
        # Before anything is sent: what cannot be recorded must not be published.
        await app.state.audit.record(
            actor, "dispute.file", outcome="attempt", detail={"simulated": store.mode == "mock"}
        )
        try:
            dispute = await store.file(new)
        except (ToxicText, NotChecked) as error:
            detail: Detail = {}
            if isinstance(error, ToxicText):
                detail = {"toxicity": error.toxicity.level, "reasons": [*error.toxicity.reasons]}
            await app.state.audit.record(actor, "dispute.file", None, "refused", detail)
            raise HTTPException(422 if detail else 503, str(error)) from error
        await app.state.audit.record(
            actor,
            "dispute.file",
            str(dispute.id),
            "success" if dispute.evidence == "submitted" else "failure",
            {
                "filing": dispute.filing,
                "evidence": dispute.evidence,
                "redacted": dispute.redacted,
            },
        )
        return await current()
