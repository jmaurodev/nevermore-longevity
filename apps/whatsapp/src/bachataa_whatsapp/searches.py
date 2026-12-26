"""What people ask about, and where their phone numbers come from, counted on this computer.

The place is read from the prefix of the number: the country code and, in Brazil, the area code.
That is where a number was issued, not where the person is. Nothing is looked up online.

A message counts as a search if it holds at least one term, so greetings do not count.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import lru_cache

import phonenumbers
from pydantic import BaseModel

from bachataa_whatsapp.keywords import question_of, singular, split_words, words_of
from bachataa_whatsapp.messages import Search

MAX_TERMS = 50
TERMS_PER_PLACE = 3
# Two words are a term of their own once this many messages use them together.
MIN_PHRASE = 2

# Brazilian area codes by state. 61 also covers some towns of Goiás around Brasília.
_AREA_CODES = {
    "AC": "68", "AL": "82", "AM": "92 97", "AP": "96", "BA": "71 73 74 75 77", "CE": "85 88",
    "DF": "61", "ES": "27 28", "GO": "62 64", "MA": "98 99", "MG": "31 32 33 34 35 37 38",
    "MS": "67", "MT": "65 66", "PA": "91 93 94", "PB": "83", "PE": "81 87", "PI": "86 89",
    "PR": "41 42 43 44 45 46", "RJ": "21 22 24", "RN": "84", "RO": "69", "RR": "95",
    "RS": "51 53 54 55", "SC": "47 48 49", "SE": "79", "SP": "11 12 13 14 15 16 17 18 19",
    "TO": "63",
}  # fmt: skip
_STATES = {code: state for state, codes in _AREA_CODES.items() for code in codes.split()}

# Words that mean little without the letter or number after them, as in "vitamin D".
_NUMBERED = re.compile(r"\b(vitamin|omega|type|hepatitis)[ -]([a-k]|\d{1,2})\b", re.IGNORECASE)


class Place(BaseModel):
    # ISO 3166: "BR" for a country, "BR-SP" for a Brazilian state.
    code: str
    searches: int
    people: int
    # The most used terms there.
    terms: list[str]


class Term(BaseModel):
    term: str
    searches: int
    people: int


class Searches(BaseModel):
    countries: list[Place]
    states: list[Place]
    # Searches from numbers whose country is unknown.
    unplaced: int
    # The terms of the chosen place, or of everywhere, and how many searches they come from.
    terms: list[Term]
    searches: int


@lru_cache(maxsize=10_000)
def place_of(number: str) -> tuple[str | None, str | None]:
    """Return the country and, for Brazil, the state of a number given as digits."""
    try:
        parsed = phonenumbers.parse(f"+{number}")
    except phonenumbers.NumberParseException:
        return None, None
    # Several countries share a code, such as +1. The second way ignores the rest of the number,
    # for those that are not valid, such as Brazilian mobiles without their ninth digit.
    country = phonenumbers.region_code_for_number(
        parsed
    ) or phonenumbers.region_code_for_country_code(parsed.country_code)
    if not re.fullmatch("[A-Z]{2}", country or "") or country == "ZZ":
        return None, None
    state = _STATES.get(number[2:4]) if country == "BR" else None
    return country, state and f"BR-{state}"


def _tokens(question: str) -> list[str | None]:
    """Return the words in order, with None where one was left out, which ends a phrase."""
    # Joined, so that they stay one word: "vitamin d" becomes "vitamin_d".
    joined = _NUMBERED.sub(r"\1NUMBERED\2", question)
    kept = words_of(question)
    tokens: list[str | None] = []
    for word in split_words(joined):
        if "numbered" in word:
            tokens.append(word.replace("numbered", " "))
        else:
            tokens.append(word if word in kept else None)
    return tokens


def _terms(questions: list[list[str | None]]) -> list[set[str]]:
    """Return the terms of each question. Words of a common phrase count only as the phrase."""
    known = {word for words in questions for word in words if word}
    questions = [[word and singular(word, known) for word in words] for words in questions]
    pairs = Counter(
        pair
        for words in questions
        for pair in {(a, b) for a, b in zip(words, words[1:]) if a and b and a != b}
    )
    result = []
    for words in questions:
        terms, index = set(), 0
        while index < len(words):
            word = words[index]
            following = words[index + 1] if index + 1 < len(words) else None
            if word and following and pairs[word, following] >= MIN_PHRASE:
                terms.add(f"{word} {following}")
                index += 2
                continue
            if word:
                terms.add(word)
            index += 1
        result.append(terms)
    return result


def _ranked(counter: Counter[str]) -> list[tuple[str, int]]:
    return sorted(counter.items(), key=lambda item: (-item[1], item[0]))


def count_searches(
    messages: Iterable[Search], own_number: str | None, place: str | None = None
) -> Searches:
    """Count searches per place, and the terms of `place` or of everywhere."""
    messages = list(messages)
    found = _terms([_tokens(question_of(m.text, m.english)) for m in messages])

    searches: Counter[str] = Counter()
    people: defaultdict[str, set[str]] = defaultdict(set)
    place_terms: defaultdict[str, Counter[str]] = defaultdict(Counter)
    terms: Counter[str] = Counter()
    term_people: defaultdict[str, set[str]] = defaultdict(set)
    unplaced = chosen = 0
    for message, its_terms in zip(messages, found):
        if not its_terms:
            continue
        number = own_number if message.sender == "self" else message.sender
        places = [code for code in place_of(number) if code] if number else []
        unplaced += not places
        for code in places:
            searches[code] += 1
            people[code].add(message.sender)
            place_terms[code].update(its_terms)
        if place is None or place in places:
            chosen += 1
            terms.update(its_terms)
            for term in its_terms:
                term_people[term].add(message.sender)

    ranked = [
        Place(
            code=code,
            searches=count,
            people=len(people[code]),
            terms=[term for term, _ in _ranked(place_terms[code])[:TERMS_PER_PLACE]],
        )
        for code, count in _ranked(searches)
    ]
    return Searches(
        countries=[p for p in ranked if "-" not in p.code],
        states=[p for p in ranked if "-" in p.code],
        unplaced=unplaced,
        terms=[
            Term(term=term, searches=count, people=len(term_people[term]))
            for term, count in _ranked(terms)[:MAX_TERMS]
        ],
        searches=chosen,
    )
