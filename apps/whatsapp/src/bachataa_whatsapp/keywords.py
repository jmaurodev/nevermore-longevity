"""Keywords of the questions people send to the bot, counted on this computer.

Every incoming message counts as a question: the chat is there to ask the bot things, and voice
transcriptions and short queries often have no question mark. Greetings, thanks and other small
talk add nothing, because their words are stop words. Replies of the bot are never counted.

The translations are counted, so that languages add up. No text is sent anywhere or logged.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

from pydantic import BaseModel

from bachataa_whatsapp.bot import IMAGE_LABEL

LIMIT = 60
# Longer than any real word: codes, keys and the like.
MAX_LENGTH = 30

# Links and e-mail addresses are not topics, and can identify people.
_ADDRESSES = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+")
# Words, which may hold digits and hyphens, as in "B12" and "omega-3".
_WORDS = re.compile(r"[^\W_]+(?:['-][^\W_]+)*")
_CONTRACTION = re.compile(r"'(?:s|re|ve|ll|d|m)$")
# The line before the text that was read from an image.
_IMAGE_LINE = re.compile(rf"^[ \t]*{re.escape(IMAGE_LABEL)}[ \t]*$", re.MULTILINE)

# English words that say nothing about the topic: grammar, greetings and generic requests.
STOP_WORDS = frozenset(
    """
    a an the this that these those some any no every each all both few more most other another
    such own same several enough less least

    i you he she it we they me him her us them my your his its our their mine yours hers ours
    theirs myself yourself himself herself itself ourselves themselves someone somebody
    something anyone anybody anything everyone everybody everything nothing none

    am is are was were be been being have has had having do does did doing done can cannot
    could will would shall should may might must

    what which who whom whose when where why how whether

    of in on at to for from with without about against between into through during before after
    above below up down out off over under again further then once and but or nor so if as
    because until unless while than too very also just only not by per via vs versus around
    near since ago else instead however though although

    here there now today tonight tomorrow yesterday always never sometimes often usually still
    already yet even really actually maybe perhaps well way much many lot bit quite rather
    ever soon later daily weekly

    hi hello hey hiya dear good morning afternoon evening night bye goodbye thanks thank
    please pls sorry welcome ok okay yes yeah yep nope sure great fine cool nice awesome
    perfect alright wow lol haha

    tell told know knew known want wanted need needed needs like liked help helps helped
    explain ask asked question questions answer get gets got getting give gives gave go goes
    going went gone come came make makes made take takes taking took taken use uses using used
    see saw seen say says said think thought find found look looks looking let try trying
    tried work works working mean means meant happen happens feel feels feeling felt
    wonder wondering check send sent read write start stop keep

    tells telling knows knowing wants wanting needing likes helps helping asking asks gives
    giving makes making comes coming sees seeing thinks thinking finds finding looked happens
    happening means affect affects affected affecting cause causes caused causing improve
    improves improving increase increases decrease decreases reduce reduces raise raises
    prevent prevents interact interacts

    thing things stuff kind type sort day days week weeks month months year years time times
    hour hours minute minutes new old first last next big small little long short high low
    bad better best worse worst right wrong true false possible safe normal recommended
    different important information info people person

    one two three four five six seven eight nine ten hundred thousand

    image photo picture message

    im ive id ill youre dont doesnt didnt cant couldnt wont wouldnt shouldnt isnt arent wasnt
    werent havent hasnt whats thats theres
    """.split()
)


class Keyword(BaseModel):
    word: str
    # The number of messages that use it.
    count: int


def question_of(text: str, english: str) -> str:
    """Return the part of a translation that the sender wrote or said themselves.

    Of an image that is the caption: what was read from the image is not the question.
    """
    parts = _IMAGE_LINE.split(english, maxsplit=1)
    if len(parts) > 1:
        return parts[0]
    # An image whose marker the translation lost: the caption cannot be told apart.
    return "" if _IMAGE_LINE.search(text) else english


def split_words(question: str) -> list[str]:
    """Return all words in order, in lower case, without links and addresses."""
    question = unicodedata.normalize("NFC", question).replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
    return [
        _CONTRACTION.sub("", word)
        for word in _WORDS.findall(_ADDRESSES.sub(" ", question).lower())
    ]


def words_of(question: str) -> set[str]:
    """Return the words that say something about the topic."""
    words = set()
    for word in split_words(question):
        # "don't" and the like are all stop words.
        if word.endswith("n't"):
            continue
        if (
            1 < len(word) <= MAX_LENGTH
            # Numbers, doses such as "500mg" and phone numbers.
            and not word[0].isdigit()
            # Document and order numbers. "B12" and "covid-19" stay.
            and sum(c.isdigit() for c in word) <= 3
            and word not in STOP_WORDS
        ):
            words.add(word)
    return words


def singular(word: str, known: set[str]) -> str:
    """Count "vitamins" with "vitamin", if both were used."""
    for ending, replacement in (("s", ""), ("es", ""), ("ies", "y")):
        if word.endswith(ending) and (one := word.removesuffix(ending) + replacement) in known:
            return one
    return word


def top_keywords(messages: Iterable[tuple[str, str]], limit: int = LIMIT) -> list[Keyword]:
    """Return the most used keywords of (text, translation) pairs, the most used first.

    A keyword counts once per message, so that a long message cannot dominate.
    """
    questions = [words_of(question_of(text, english)) for text, english in messages]
    known = set().union(*questions)
    counts = Counter(
        word for words in questions for word in {singular(w, known) for w in words}
    )
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [Keyword(word=word, count=count) for word, count in ranked[:limit]]
