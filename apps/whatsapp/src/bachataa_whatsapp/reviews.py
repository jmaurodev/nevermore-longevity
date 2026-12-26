"""Sends the verdicts that people get on WhatsApp to jurors, and tells them the result.

0. The wording of the message is checked. A rude one gets its answer, but no review.
1. The person gets the answer at once, marked as provisional. 2. The agent keeps it in its cache.
3. Jurors review the verdict, once per question. 4. Everybody who asked gets the result.

This runs only with the simulated Kleros. The real one would publish somebody's question for good
and charge for it, which the owner has to decide case by case on the Disputes page.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable

from bachataa_agent import Reply, Toxicity
from loguru import logger
from pydantic import ValidationError

from bachataa_whatsapp.audit import AuditLog
from bachataa_whatsapp.disputes import (
    TOXICITY_TIMEOUT,
    CheckWording,
    Dispute,
    DisputeStore,
    NewDispute,
    NotChecked,
    ToxicText,
)
from bachataa_whatsapp.redaction import redact

# Seconds between rounds.
CHECK_INTERVAL = 3

# The times are medians of 58 disputes in the AI court of Kleros, from September to December 2026:
# 0.86 and 19.0 hours.
# Everything says that it is simulated: these go to real people, about their health.
PROVISIONAL = {
    "en": "⚖️ This answer is provisional and based on the sources above. Read them and decide "
    "for yourself.\n\nDemonstration: a simulated dispute is open, modelled on Kleros. Simulated "
    "AI jurors check whether the sources support this verdict. I will write here when they "
    "finish, in about a minute. In recent real disputes at Kleros, a first ruling took about "
    "1 hour and the final one about 19 hours. Meanwhile, follow any safety warning above.",
    "pt": "⚖️ Esta resposta é provisória e se baseia nas fontes acima. Leia as fontes e tire a "
    "sua conclusão.\n\nDemonstração: há uma disputa simulada aberta, no modelo do Kleros. "
    "Jurados de IA simulados verificam se as fontes sustentam este veredito. Aviso aqui quando "
    "terminarem, em cerca de 1 minuto. Em disputas reais recentes no Kleros, a primeira "
    "decisão levou cerca de 1 hora, e a final, cerca de 19 horas. Até lá, siga os alertas de segurança acima.",
}
REWORD = {
    "en": "⚠️ I did not send this for review, because the message has offensive wording. Please "
    "ask again without swear words or insults.",
    "pt": "⚠️ Não enviei isto para revisão, porque a mensagem tem linguagem ofensiva. Pergunte "
    "de novo sem palavrões nem insultos.",
}
RESULTS = {
    "en": {
        0: "the jurors refused to decide.",
        1: "the verdict stands. The jurors found that the sources support it.",
        2: "the verdict should change. The jurors found that the sources do not support it.",
    },
    "pt": {
        0: "os jurados se recusaram a decidir.",
        1: "o veredito foi mantido. Para os jurados, as fontes o sustentam.",
        2: "o veredito deve mudar. Para os jurados, as fontes não o sustentam.",
    },
}
RESULT = {
    "en": "⚖️ Result of the simulated dispute about “{claim}”: {result}\n\nThis is a "
    "demonstration: no real juror read the case, so it proves nothing. Keep following the safety "
    "warnings, and ask a doctor or pharmacist when in doubt.",
    "pt": "⚖️ Resultado da disputa simulada sobre “{claim}”: {result}\n\nIsto é uma "
    "demonstração: nenhum jurado real leu o caso, então não prova nada. Continue seguindo os "
    "alertas de segurança e, na dúvida, fale com um médico ou farmacêutico.",
}


def _language(code: str | None) -> str:
    return "pt" if (code or "").startswith("pt") else "en"


def _result(dispute: Dispute, language: str) -> str:
    result = RESULTS[language][dispute.ruling or 0]
    return RESULT[language].format(claim=dispute.claim, result=result)


def _links(text: str) -> list[str]:
    links = [link.rstrip(".,;:!?)]}*_\"'") for link in re.findall(r"https?://\S+", text)]
    return list(dict.fromkeys(links))[:5]


class Reviews:
    def __init__(
        self, store: DisputeStore, audit: AuditLog, check_wording: CheckWording
    ) -> None:
        self._check_wording = check_wording
        self._store = store
        self._audit = audit
        # Two people can ask the same new question at the same time.
        self._opening = asyncio.Lock()

    async def check(self, text: str) -> Toxicity | None:
        """Judge the wording of a message. None if that is not needed or not possible."""
        if self._store.mode != "mock":
            return None
        try:
            async with asyncio.timeout(TOXICITY_TIMEOUT):
                return await self._check_wording(redact(text).text)
        except Exception as error:
            logger.warning("Could not check the wording: {}", type(error).__name__)
            return None

    async def add_note(self, reply: Reply, contact: str, toxicity: Toxicity | None) -> str:
        """Return the answer with a note about its review, which begins here if needed."""
        if self._store.mode != "mock" or toxicity is None:
            # What could not be checked is not reviewed.
            return reply.text
        if toxicity.level != "clean":
            await self._audit.record(
                "bot",
                "message.toxic",
                self._audit.pseudonym(contact),
                "refused",
                {"toxicity": toxicity.level, "reasons": [*toxicity.reasons]},
            )
            # Somebody who needs help is not told how to write.
            if toxicity.distress:
                return reply.text
            return f"{reply.text}\n\n{REWORD[_language(toxicity.language)]}"
        if reply.question is None or reply.assessment is None:
            return reply.text
        try:
            async with self._opening:
                dispute = await self._store.about(reply.question)
                if dispute is None:
                    dispute = await self._open(reply)
        except Exception:
            # The answer matters more than its review.
            logger.exception("Could not open a review")
            return reply.text
        if dispute is None or dispute.core_id is None:
            return reply.text
        language = _language(reply.language)
        if dispute.final:
            return f"{reply.text}\n\n{_result(dispute, language)}"
        await self._store.follow(dispute.id, contact, language)
        return f"{reply.text}\n\n{PROVISIONAL[language]}"

    async def _open(self, reply: Reply) -> Dispute | None:
        assert reply.assessment is not None
        try:
            new = NewDispute.model_validate(
                {**reply.assessment._asdict(), "sources": _links(reply.text), "public": True}
            )
        except ValidationError:
            # Mostly an answer without links: jurors would have nothing to check.
            logger.info("An answer cannot be reviewed, as it lacks a valid source or is too long")
            return None
        await self._audit.record(
            "bot", "dispute.file", outcome="attempt", detail={"simulated": True}
        )
        try:
            dispute = await self._store.file(new, reply.question)
        except (ToxicText, NotChecked):
            await self._audit.record("bot", "dispute.file", None, "refused")
            return None
        await self._audit.record(
            "bot",
            "dispute.file",
            str(dispute.id),
            "success" if dispute.evidence == "submitted" else "failure",
            {
                "filing": dispute.filing,
                "evidence": dispute.evidence,
                "redacted": dispute.redacted,
            },
        )
        return dispute

    async def run(
        self, ready: Callable[[str], bool], send: Callable[[str, str], Awaitable[None]]
    ) -> None:
        """Ask Kleros how open disputes stand, and send results to those who wait for them.

        Kleros does not report rulings by itself. `refresh` limits how often the real service is
        asked about each dispute. `ready` tells whether a contact may get a message now.
        """
        while self._store.mode != "off":
            try:
                await self._store.refresh()
                await self._deliver(ready, send)
            except Exception:
                logger.exception("Could not follow the reviews")
            await asyncio.sleep(CHECK_INTERVAL)

    async def _deliver(
        self, ready: Callable[[str], bool], send: Callable[[str, str], Awaitable[None]]
    ) -> None:
        disputes = {dispute.id: dispute for dispute in await self._store.all()}
        for dispute_id, contact, language in await self._store.followers():
            dispute = disputes[dispute_id]
            if not dispute.final or not ready(contact):
                continue
            # Noted first: no message is better than a second one.
            await self._store.unfollow(dispute_id, contact)
            target = self._audit.pseudonym(contact)
            try:
                async with self._audit.action("bot", "dispute.result", target):
                    await send(contact, _result(dispute, language))
            except Exception:
                logger.exception("Could not send the result of a review")
