"""The `exact_mantra` arm: references named in the question, then mantra text quoted in it.

A question reaches a mantra here in one of five ways, ranked in this order:

1. `named`     the understand step already put the mantra in `Understanding.mantra_ids`.
2. `reference` a reference such as "Rigveda 10.129.1", read by `vedic.search.references`.
3. `exact`     the Devanagari words of the question are the whole mantra, or its whole pada text.
4. `quote`     two or more consecutive words of the question, at least 10 key letters long,
               appear in that order in the mantra text or the pada text.
5. `word`      rare mantra words appear in the question. A word that is spelled a little
               differently, such as another case ending, is found with rapidfuzz. Only in a
               question that is mostly Latin, such as an English question with a Devanagari
               word in it. In a Hindi question, ordinary Hindi words collide with rare Sanskrit
               words: on the regression set this tier hit all 90 plain Hindi questions, and was
               limited this way on the developer's decision of 29 November 2026.

Text is compared through `vedic.library.mantras.mantra_key`, the key session A uses for
same-text mantras, so accents, spaces, punctuation and digits never matter. The fixed limits
below were set before any measurement and are not tuned on a test set.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from rapidfuzz import fuzz, process

from vedic.contracts.models import Hit, Understanding
from vedic.library.mantras import mantra_key
from vedic.search.references import ParsedReference, parse_references
from vedic.search.tokens import tokens

Tier = Literal["named", "reference", "exact", "quote", "word"]
_TIER_ORDER: dict[Tier, int] = {"named": 0, "reference": 1, "exact": 2, "quote": 3, "word": 4}
_VEDA_ORDER = {"rig": 0, "sama": 1, "yajur": 2, "atharva": 3}

MAX_EXPAND = 120  # a hymn or chapter with more mantras than this is too broad to return
MIN_EXACT_LETTERS = 8  # a shorter text is not taken as a whole mantra
MIN_QUOTE_WORDS = 2
MIN_QUOTE_LETTERS = 10
MIN_WORD_LETTERS = 2
RARE_DF = 20  # the word tier needs words together as rare as one word found in 20 mantras
COMMON_DF = 500  # words found in more mantras than this do not pick candidates
FUZZY_MIN_LETTERS = 5
FUZZY_CUTOFF = 80.0  # one changed letter in a 5-letter word scores 80 with fuzz.ratio
CANDIDATES = 100  # candidates checked for a quote, best first by word rarity
_AVAGRAHA = "ऽ"  # pada text marks the members of a compound with it


@dataclass(frozen=True)
class MantraText:
    """What the index needs from one row of the mantra table."""

    mantra_id: str
    text: str  # the cleaned mantra text, with or without accents
    pada: str = ""  # the cleaned pada text
    accented: str = ""  # the accented text, which may be spelled otherwise than the text (#65)


@dataclass(frozen=True)
class Match:
    mantra_id: str
    tier: Tier
    score: float  # within a tier, higher is better; 1.0 for named, reference and exact


def _order_key(mantra_id: str) -> tuple[int, tuple[int, ...]]:
    veda, *parts = mantra_id.split("/")
    return _VEDA_ORDER.get(veda, len(_VEDA_ORDER)), tuple(int(part) for part in parts)


def _is_devanagari(token: str) -> bool:
    return any("ऀ" <= char <= "ॿ" for char in token)


@lru_cache(maxsize=200_000)
def _word_key(token: str) -> str:
    """The key of one word. Cached, because the mantra words repeat many times."""
    return mantra_key(token) if _is_devanagari(token) else ""


def mostly_latin(text: str) -> bool:
    """True when fewer than half of the words of a text are Devanagari."""
    words = tokens(text)
    devanagari = sum(1 for word in words if _is_devanagari(word))
    return devanagari * 2 < len(words)


def all_word_keys(text: str) -> list[str]:
    """The keys of every Devanagari word of a text, in order, one-letter words included. The
    whole text and the quotes are matched on these, so a short word never breaks a match."""
    keys = (_word_key(token) for token in tokens(text))
    return [key for key in keys if key]


def word_keys(text: str) -> list[str]:
    """The keys of the Devanagari words of at least two letters, in order: the words that pick
    candidates by their rarity. Latin words are left out."""
    return [key for key in all_word_keys(text) if len(key) >= MIN_WORD_LETTERS]


class MantraTextIndex:
    """Mantra IDs, mantra and pada keys, and a word index, held in memory.

    The whole mantra table is about 20,000 rows, so it is built once when the service starts.
    """

    def __init__(
        self,
        mantras: Iterable[MantraText],
        *,
        rare_df: int = RARE_DF,
        common_df: int = COMMON_DF,
        max_expand: int = MAX_EXPAND,
    ) -> None:
        self._common_df = common_df
        self._max_expand = max_expand
        rows = sorted(mantras, key=lambda row: _order_key(row.mantra_id))
        self._order = {row.mantra_id: index for index, row in enumerate(rows)}
        self._text_key: dict[str, str] = {}  # same-text mantras are compared on this one only
        self._other_keys: dict[str, tuple[str, ...]] = {}  # pada and accented, for matching
        self._by_key: dict[str, list[str]] = defaultdict(list)
        self._by_prefix: dict[str, list[str]] = defaultdict(list)
        postings: dict[str, set[str]] = defaultdict(set)
        for row in rows:
            text_key = mantra_key(row.text)
            others = tuple(dict.fromkeys(mantra_key(t) for t in (row.pada, row.accented) if t))
            self._text_key[row.mantra_id] = text_key
            self._other_keys[row.mantra_id] = others
            for key in dict.fromkeys((text_key, *others)):
                if key:
                    self._by_key[key].append(row.mantra_id)
            pieces = row.mantra_id.split("/")
            for size in range(2, len(pieces)):
                self._by_prefix["/".join(pieces[:size])].append(row.mantra_id)
            for word in self._words_of(row):
                postings[word].add(row.mantra_id)
        self._postings = {word: frozenset(ids) for word, ids in postings.items()}
        total = max(len(rows), 1)
        self._idf = {word: math.log(1 + total / len(ids)) for word, ids in postings.items()}
        self._rare_idf = math.log(1 + total / rare_df)
        self._vocab_by_start: dict[str, list[str]] = defaultdict(list)
        for word in self._postings:
            self._vocab_by_start[word[:2]].append(word)

    def __len__(self) -> int:
        return len(self._order)

    def __contains__(self, mantra_id: object) -> bool:
        return mantra_id in self._order

    def same_text(self, first: str, second: str) -> bool:
        """True when two mantras have the same text once accents are removed."""
        key = self._text_key.get(first)
        return bool(key) and key == self._text_key.get(second)

    @staticmethod
    def _words_of(row: MantraText) -> set[str]:
        words = set(word_keys(row.text)) | set(word_keys(row.accented))
        for word in word_keys(row.pada):
            words.add(word)
            if _AVAGRAHA in word:
                members = [member for member in word.split(_AVAGRAHA) if member]
                words.update(m for m in members if len(m) >= MIN_WORD_LETTERS)
                words.add("".join(members))
        return words

    # ------------------------------------------------------------ references

    def resolve(self, reference: ParsedReference) -> list[str]:
        """The mantra IDs a reference names that exist in the table, in order."""
        key = "/".join([reference.veda, *(str(part) for part in reference.parts)])
        if reference.full and key in self._order:
            return [key]
        if reference.veda == "atharva" and len(reference.parts) == 3:
            # The export keeps a paryaya of 0 in some suktas (vedic.core.ids): a typed
            # 1.16.3 is the mantra atharva/1/16/0/3 when that is the one that exists.
            kanda, sukta, mantra = reference.parts
            with_zero = f"atharva/{kanda}/{sukta}/0/{mantra}"
            if with_zero in self._order:
                return [with_zero]
        found = self._by_prefix.get(key, [])
        if reference.full and not (reference.veda == "atharva" and len(reference.parts) == 3):
            return []  # a full reference to a mantra that does not exist
        # A hymn or chapter, or a 3-number Atharvaveda reference to a sukta with paryayas.
        return list(found) if len(found) <= self._max_expand else []

    # ------------------------------------------------------------ text

    def match_text(self, text: str) -> list[Match]:
        """Mantras whose text the question quotes, best first."""
        every_word = all_word_keys(text)  # the whole text and the quotes: no word left out
        words = word_keys(text)  # the candidates: words of two letters or more
        if not every_word:
            return []
        matches: dict[str, Match] = {}
        whole = "".join(every_word)
        if len(whole) >= MIN_EXACT_LETTERS:
            for mantra_id in self._by_key.get(whole, []):
                matches[mantra_id] = Match(mantra_id, "exact", 1.0)

        word_tier = mostly_latin(text)
        weights = self._candidate_weights(words)
        best_first = sorted(weights, key=lambda m: (-weights[m], self._order[m]))
        for mantra_id in best_first[:CANDIDATES]:
            if mantra_id in matches:
                continue
            quoted_words, quoted_letters = self._longest_quote(every_word, mantra_id)
            if quoted_words >= MIN_QUOTE_WORDS and quoted_letters >= MIN_QUOTE_LETTERS:
                length = max(len(self._text_key[mantra_id]), quoted_letters)
                score = 0.5 + 0.5 * quoted_letters / length
                matches[mantra_id] = Match(mantra_id, "quote", score)
            elif word_tier and weights[mantra_id] >= self._rare_idf:
                score = 0.5 * min(1.0, weights[mantra_id] / (2 * self._rare_idf))
                matches[mantra_id] = Match(mantra_id, "word", score)
        return sorted(matches.values(), key=self._rank)

    def _candidate_weights(self, words: Sequence[str]) -> dict[str, float]:
        """For each mantra that shares a word with the question, the summed rarity of the
        question's words it holds. Each question word counts once per mantra."""
        weights: dict[str, float] = defaultdict(float)
        for word in dict.fromkeys(words):
            per_mantra: dict[str, float] = {}
            for vocab_word, similarity in self._vocab_matches(word):
                ids = self._postings[vocab_word]
                if len(ids) > self._common_df:
                    continue
                weight = self._idf[vocab_word] * similarity
                for mantra_id in ids:
                    per_mantra[mantra_id] = max(per_mantra.get(mantra_id, 0.0), weight)
            for mantra_id, weight in per_mantra.items():
                weights[mantra_id] += weight
        return weights

    def _vocab_matches(self, word: str) -> list[tuple[str, float]]:
        """The index words a question word stands for: itself, or close spellings."""
        if word in self._postings:
            return [(word, 1.0)]
        if len(word) < FUZZY_MIN_LETTERS:
            return []
        choices = self._vocab_by_start.get(word[:2], [])
        found = process.extract(
            word, choices, scorer=fuzz.ratio, score_cutoff=FUZZY_CUTOFF, limit=2
        )
        return [(choice, score / 100) for choice, score, _ in found]

    def _longest_quote(self, words: Sequence[str], mantra_id: str) -> tuple[int, int]:
        """The longest run of consecutive question words found, joined, in the mantra text, the
        pada text or the accented text. Returns its number of words and of key letters."""
        haystacks = [self._text_key[mantra_id], *self._other_keys[mantra_id]]
        best = (0, 0)
        for start in range(len(words)):
            joined = ""
            for end in range(start, len(words)):
                candidate = joined + words[end]
                if not any(candidate in hay for hay in haystacks if hay):
                    break
                joined = candidate
                run = (end - start + 1, len(joined))
                if run[1] > best[1]:
                    best = run
        return best

    def _rank(self, match: Match) -> tuple[int, float, int]:
        return _TIER_ORDER[match.tier], -match.score, self._order[match.mantra_id]

    # ------------------------------------------------------------ both

    def lookup(self, texts: Iterable[str], named: Iterable[str] = ()) -> list[Match]:
        """Every mantra the texts reach, best first, each once with its best tier."""
        best: dict[str, Match] = {}

        def keep(match: Match) -> None:
            old = best.get(match.mantra_id)
            if old is None or self._rank(match) < self._rank(old):
                best[match.mantra_id] = match

        for mantra_id in named:
            if mantra_id in self._order:
                keep(Match(mantra_id, "named", 1.0))
        for text in texts:
            for reference in parse_references(text):
                for mantra_id in self.resolve(reference):
                    keep(Match(mantra_id, "reference", 1.0))
            for match in self.match_text(text):
                keep(match)
        return sorted(best.values(), key=self._rank)


class ExactMantraArm:
    """The `exact_mantra` search arm. One hit per mantra, on every question form."""

    name = "exact_mantra"

    def __init__(self, index: MantraTextIndex) -> None:
        self._index = index

    async def search(self, understanding: Understanding, k: int) -> list[Hit]:
        matches = self._index.lookup(understanding.forms.all(), understanding.mantra_ids)
        return [
            Hit(
                arm=self.name,
                unit="mantra",
                unit_id=match.mantra_id,
                mantra_id=match.mantra_id,
                rank=rank,
                score=match.score,
            )
            for rank, match in enumerate(matches[:k], 1)
        ]
