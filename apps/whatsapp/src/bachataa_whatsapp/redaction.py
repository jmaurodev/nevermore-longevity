"""Removes personal data from text that goes into a dispute, which would be public for good.

It works with patterns on this computer, so the text is not sent anywhere to be checked. It
finds numbers of documents, cards and phones, email and street addresses, dates, and names that
are introduced as such. It cannot recognize a bare name or a life story. When in doubt it
removes: a claim about health seldom needs a long number.
"""

import re
import unicodedata
from typing import NamedTuple

_DASH = r"[-.\s\u2010-\u2015\u2212]"
_NUMBER_WORD = (
    "zero|oh|one|two|three|four|five|six|seven|eight|nine"
    "|um|uma|dois|duas|três|tres|quatro|cinco|seis|meia|sete|oito|nove"
)
# Amounts such as "10000000000 CFU", and the numbers of studies.
_AMOUNT = r"(?!\d*\s*(?:cfu|ufc|iu|ui|mg|mcg|µg|μg|g|kg|ml|l|units?|unidades)\b)"
_STUDY = r"(?<!pmid )(?<!pmid: )(?<!pmid:)"

# In this order: exact forms first, then the looser ones.
_PATTERNS: list[tuple[str, str]] = [
    ("email", r"[\w.+%-]+\s?@\s?[\w-]+(?:\.[\w-]+)+"),
    # "SSN is 123456789", "CPF nº 123...", "passport AB123456"
    (
        "ID number",
        r"\b(?:ssn|social\s+security(?:\s+(?:number|no))?|cpf|cnpj|rg|cnh|cns|cart[ãa]o\s+(?:do\s+)?sus"
        r"|passport|passaporte|driver'?s?\s+licen[sc]e|medical\s+record|mrn|prontu[áa]rio"
        r"|carteirinha|identidade|(?:member|patient|policy)\s+(?:id|number))\b"
        r"(?:\s*(?:number|n[úu]mero|no\.?|n[ºo°]\.?|is|é|:|#|=))*\s*"
        r"[a-z]{0,3}[-\s]?\d(?:[-./\s\u2010-\u2015]?[\dx]){3,}\b",
    ),
    ("CNPJ", r"(?<!\w)\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}(?!\w)"),
    ("CPF", rf"(?<!\w)\d{{3}}{_DASH}\d{{3}}{_DASH}\d{{3}}{_DASH}\d{{2}}(?!\w)"),
    ("social security number", rf"(?<!\w)\d{{3}}{_DASH}\d{{2}}{_DASH}\d{{4}}(?!\w)"),
    # Payment cards, and the Brazilian health card: 3 4 4 4.
    ("card number", rf"(?<!\w)\d{{3,4}}(?:{_DASH}\d{{4}}){{3}}(?:{_DASH}?\d{{1,3}})?(?!\w)"),
    ("card number", rf"(?<!\w)3\d{{3}}{_DASH}\d{{6}}{_DASH}\d{{5}}(?!\w)"),
    # +55 21 99999-0001, (21) 99999-0001, 555-123-4567, 99999-0001
    ("phone number", r"(?<!\w)\+\d(?:[-.\s()\u2010-\u2015]*\d){7,14}(?!\w)"),
    ("phone number", rf"(?<!\w)\(\d{{2,3}}\)\s*\d{{3,5}}{_DASH}?\d{{4}}(?!\w)"),
    ("phone number", rf"(?<!\w)\d{{3}}{_DASH}\d{{3}}{_DASH}\d{{4}}(?!\w)"),
    ("phone number", rf"(?<!\w)(?:\d{{2}}\s)?9\d{{4}}{_DASH}\d{{4}}(?!\w)"),
    ("date", r"(?<!\w)\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)?\d{2}(?!\w)"),
    ("date", r"(?<!\w)(?:19|20)\d{2}[/.-]\d{1,2}[/.-]\d{1,2}(?!\w)"),
    (
        "date",
        r"\b(?:born|birthday|date\s+of\s+birth|dob|nascid[oa]|nasci|data\s+de\s+nascimento)\b"
        r"[^.;\n]{0,30}?\d{2,4}\b",
    ),
    ("postal code", r"(?<!\w)\d{5}-\d{3}(?!\w)"),
    (
        "address",
        r"\b(?:rua|avenida|av\.|travessa|alameda|rodovia|estrada)\s+(?:[^\W\d_][\w'.]*\s*){1,6}"
        r",?\s*(?:n[ºo°.]*\s*)?\d+\b",
    ),
    (
        "address",
        r"\b\d{1,6}\s+(?:[^\W\d_][\w'.]*\s+){1,4}(?:street|st|avenue|ave|road|rd|lane|drive"
        r"|boulevard|blvd)\b\.?",
    ),
    (
        "name",
        r"\b(?:my\s+name\s+is|i\s+am\s+called|meu\s+nome\s+é|me\s+chamo|patient\s+name:?"
        r"|nome\s+d[oa]\s+paciente:?)\s+[^\W\d_]+(?:\s+(?-i:(?:d[aeo]s?\s+)?[A-ZÀ-Þ])[^\W\d_]*){0,4}",
    ),
    # Whatever is left: documents and phones without separators, also when dictated.
    ("long number", rf"{_STUDY}(?<![\w.,])\d{{7,}}{_AMOUNT}(?!\d)"),
    ("long number", rf"\b(?:(?:{_NUMBER_WORD})\b[\s,.-]*){{7,}}"),
    ("long number", rf"(?<!\w)\d(?:{_DASH}\d){{6,}}(?!\w)"),
]  # fmt: skip
_COMPILED = [(kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in _PATTERNS]
# Links can hold long numbers for good reasons, such as the ID of an article.
_IN_LINKS = {"email", "social security number", "CPF", "CNPJ", "card number"}


class Redacted(NamedTuple):
    text: str
    # What was removed, without the data itself.
    kinds: list[str]


def redact(text: str) -> Redacted:
    """Replace personal data with a note such as "[phone number removed]"."""
    # Invisible characters could split a number.
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    kinds: list[str] = []
    for kind, pattern in _COMPILED:
        text, count = pattern.subn(f"[{kind} removed]", text)
        if count and kind not in kinds:
            kinds.append(kind)
    return Redacted(text, kinds)


def link_has_personal_data(link: str) -> bool:
    return any(kind in _IN_LINKS and pattern.search(link) for kind, pattern in _COMPILED)
