"""Searches PubMed through the NCBI E-utilities, https://www.ncbi.nlm.nih.gov/books/NBK25497/."""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from xml.etree.ElementTree import Element, ParseError

import httpx2
from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from langchain_core.tools import BaseTool, ToolException, tool
from loguru import logger
from pydantic import SecretStr

from bachataa_agent.outgoing import OnSend, request_hooks

BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
MAX_ARTICLES = 5
# For a whole search, including the wait for a turn. HTTP timeouts apply per network operation.
SEARCH_TIMEOUT = 30
MAX_ATTEMPTS = 2

UNREACHABLE = (
    "PubMed could not be reached or gave an unusable answer, so there are no sources. "
    "Tell the user you could not check the medical literature right now."
)
NO_RESULTS = "PubMed returned no articles for this query."


class PubMedError(Exception):
    """PubMed could not be reached or gave an unusable answer."""


class RateLimiter:
    """Spaces out calls evenly, in the order they arrive."""

    def __init__(self) -> None:
        self._next_slot = 0.0

    async def wait(self, interval: float) -> None:
        # No await between reading and booking the slot, so no lock is needed.
        now = time.monotonic()
        slot = max(now, self._next_slot)
        self._next_slot = slot + interval
        await asyncio.sleep(slot - now)


# NCBI limits requests per IP address, hence one limiter for the whole process.
_limiter = RateLimiter()


@dataclass(frozen=True)
class Article:
    pmid: str
    title: str
    authors: str
    journal: str
    year: str
    kinds: str
    abstract: str

    def __str__(self) -> str:
        return (
            f"Title: {self.title}\n"
            f"Authors: {self.authors or 'not listed'}\n"
            f"Published in: {self.journal or 'unknown'}, {self.year or 'year unknown'}\n"
            f"Type: {self.kinds or 'not listed'}\n"
            f"PMID: {self.pmid}\n"
            f"Link: https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/\n"
            f"Abstract: {self.abstract or 'none available'}"
        )


class PubMed:
    def __init__(self, http: httpx2.AsyncClient, api_key: SecretStr | None = None) -> None:
        self._http = http
        self._params = {"db": "pubmed", "tool": "bachataa"}
        if api_key:
            self._params["api_key"] = api_key.get_secret_value()
        # NCBI allows 3 requests per second, or 10 with a key. Stay a little below.
        self._interval = 0.12 if api_key else 0.4

    async def search(self, query: str) -> list[Article]:
        """Return the most relevant articles, best first. Raises PubMedError."""
        try:
            async with asyncio.timeout(SEARCH_TIMEOUT):
                found = await self._post(
                    "esearch.fcgi",
                    term=query,
                    sort="relevance",
                    retmax=str(MAX_ARTICLES),
                    retmode="json",
                )
                pmids = found.json()["esearchresult"]["idlist"]
                if not pmids:
                    return []
                fetched = await self._post("efetch.fcgi", id=",".join(pmids), retmode="xml")
                articles = await asyncio.to_thread(parse_articles, fetched.content)
        except (
            httpx2.HTTPError,
            TimeoutError,
            ParseError,
            DefusedXmlException,
            # Not the documented JSON.
            ValueError,
            LookupError,
            TypeError,
        ) as error:
            raise PubMedError(type(error).__name__) from error
        if not articles:
            raise PubMedError("no readable article")
        return sorted(
            (article for article in articles if article.pmid in pmids),
            key=lambda article: pmids.index(article.pmid),
        )

    async def _post(self, path: str, **params: str) -> httpx2.Response:
        # POST keeps the query and the API key out of URLs, which the HTTP client logs.
        for attempt in range(1, MAX_ATTEMPTS + 1):
            await _limiter.wait(self._interval)
            response = await self._http.post(path, data=self._params | params)
            if response.status_code != 429 or attempt == MAX_ATTEMPTS:
                break
            await asyncio.sleep(1)
        return response.raise_for_status()


def parse_articles(xml: bytes) -> list[Article]:
    """Read an EFetch answer, which holds journal articles and book chapters."""
    articles = []
    for item in fromstring(xml):
        if (citation := item.find("MedlineCitation")) is not None:
            details = citation.find("Article")
            source, date = "Journal/Title", "Journal/JournalIssue/PubDate"
        else:
            citation = details = item.find("BookDocument")
            source, date = "Book/BookTitle", "Book/PubDate"
        if citation is None or details is None or not (pmid := _text(citation.find("PMID"))):
            continue
        articles.append(
            Article(
                pmid=pmid,
                title=_text(details.find("ArticleTitle")) or _text(details.find(source)),
                authors=_authors(details),
                journal=_text(details.find(source)),
                # MedlineDate is free text such as "2019 Nov-Dec".
                year=_text(details.find(f"{date}/Year"))
                or _text(details.find(f"{date}/MedlineDate"))[:4],
                kinds=", ".join(_text(kind) for kind in details.iter("PublicationType")),
                abstract=_abstract(details),
            )
        )
    return articles


def _text(element: Element | None) -> str:
    """Return all text inside an element, including inside markup such as <i>."""
    return "" if element is None else " ".join("".join(element.itertext()).split())


def _authors(details: Element) -> str:
    names = [
        _text(author.find("CollectiveName"))
        or f"{_text(author.find('LastName'))} {_text(author.find('Initials'))}".strip()
        for author in details.iterfind("AuthorList/Author")
    ]
    names = [name for name in names if name]
    return ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")


def _abstract(details: Element) -> str:
    sections = []
    for section in details.iterfind("Abstract/AbstractText"):
        if text := _text(section):
            label = section.get("Label")
            sections.append(f"{label}: {text}" if label else text)
    return "\n".join(sections)


def search_tool(pubmed: PubMed) -> BaseTool:
    @tool
    async def search_pubmed(query: str) -> str:
        """Search PubMed for biomedical articles.

        Returns up to 5 articles, most relevant first, each with its abstract and link.

        Args:
            query: A few English keywords for the medical topic, such as
                "ibuprofen migraine adults". It is sent to an outside service, so never include
                names, phone numbers or any other detail that could identify a person.
        """
        try:
            articles = await pubmed.search(query)
        except PubMedError as error:
            logger.warning("PubMed search failed: {}", error)
            raise ToolException(UNREACHABLE) from error
        if not articles:
            return NO_RESULTS
        return "\n\n".join(str(article) for article in articles)

    # Hands the message of a ToolException to the model instead of failing the turn.
    search_pubmed.handle_tool_error = True
    return search_pubmed


@asynccontextmanager
async def open_pubmed(
    api_key: SecretStr | None = None, on_send: OnSend | None = None
) -> AsyncIterator[PubMed]:
    async with httpx2.AsyncClient(
        base_url=BASE_URL, timeout=10, event_hooks=request_hooks(on_send)
    ) as http:
        yield PubMed(http, api_key)
