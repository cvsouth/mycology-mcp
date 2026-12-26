"""Matching a name as someone wrote it to the names Index Fungorum holds."""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from mcp.server.mcpserver.exceptions import ToolError

from .gbif import GBIF
from .index_fungorum import IndexFungorum, Record
from .models import Homonym, Name, ResolvedName, Status

_RANKS = {
    "sp": "sp",
    "spp": "sp",
    "species": "sp",
    "subsp": "subsp",
    "ssp": "subsp",
    "subspecies": "subsp",
    "var": "var",
    "variety": "var",
    "f": "f",
    "fo": "f",
    "forma": "f",
    "form": "f",
}
_AND = {"et", "and"}
# More than any species has varieties and forms, so that a search for one sees them all.
_MANY = 500


def _words(text: str | None) -> list[str]:
    """`text` as plain lower-case words, so that "(DC.) J. A. Muñoz" is dc, j, a, munoz."""
    letters = unicodedata.normalize("NFKD", (text or "").casefold())
    letters = "".join(c for c in letters if not unicodedata.combining(c))
    words = re.findall(r"[^\W_]+(?:-[^\W_]+)*", letters)
    return [_RANKS.get(word, word) for word in words if word not in _AND]


def _unranked(text: str | None) -> list[str]:
    return [word for word in _words(text) if word not in _RANKS]


def _species_or_genus(query: str) -> str:
    """The start of `query` to search for: its first word, and the second if that is an epithet."""
    genus, *rest = query.split()
    if rest and re.fullmatch(r"[^\W\d_]+(-[^\W\d_]+)*", rest[0]) and rest[0].islower():
        return f"{genus} {rest[0]}"
    return genus


def _same_name(query: str, records: list[Record]) -> tuple[list[Record], bool]:
    """The records that `query` names, and whether it cites authors that none of them have."""

    def same(words: Callable[[str | None], list[str]]) -> list[Record]:
        wanted = words(query)
        cited = [
            r
            for r in records
            if r.authors
            and wanted
            in (words(f"{r.name} {r.authors}"), words(f"{r.name} {r.authors} {r.year or ''}"))
        ]
        return cited or [r for r in records if words(r.name) == wanted]

    # iNaturalist and others leave out the rank: "Amanita muscaria guessowii".
    if found := same(_words) or same(_unranked):
        return found, False

    # Authors are abbreviated in many ways, so allow any that follow the whole of a name.
    found = []
    for record in records:
        length = len(record.name.split())
        name, rest = query.split()[:length], query.split()[length:]
        if (
            rest
            and _words(" ".join(name)) == _words(record.name)
            and re.match(r"\W*[A-Z]", rest[0])
        ):
            found.append(record)
    return found, True


def _choose(records: list[Record]) -> Record | None:
    """The one of these same-spelled names that is meant, or None if there is no telling."""
    legitimate = [r for r in records if r.status == "Legitimate"]
    for group in (
        [r for r in records if r.current_id == r.id],
        [r for r in legitimate if r.current_id],
        [r for r in records if r.current_id],
    ):
        if group:
            return group[0] if len({r.current_id for r in group}) == 1 else None
    group = legitimate or records
    return group[0] if len(group) == 1 else None


async def correct_spelling(index: IndexFungorum, record: Record) -> Record:
    """`record`, or the name it is a misspelling of."""
    if record.is_misspelling and record.current_id and record.current_id != record.id:
        return await index.find(record.current_id) or record
    return record


async def current_name(index: IndexFungorum, record: Record) -> Record | None:
    """The name in use now for `record`, which may be `record`. None if there isn't one."""
    seen = {record.id}
    current = record if record.current_id else None
    while current and current.current_id and current.current_id not in seen:
        seen.add(current.current_id)
        current = await index.find(current.current_id)
    return current


async def _suggest(index: IndexFungorum, gbif: GBIF, query: str) -> str | None:
    try:
        name = await gbif.closest_name(query)
    except ToolError:
        return None  # The answer is still useful without a suggestion.
    if not name or _words(name) == _words(query):
        return None
    found, _ = _same_name(name, await _candidates(index, name))
    return name if found else None


async def _candidates(index: IndexFungorum, query: str) -> list[Record]:
    start = _species_or_genus(query)
    # The names that match exactly come first. Only varieties and forms are further down.
    limit = _MANY if len(_unranked(query)) > 2 else 50
    return [r for r in await index.search(start, limit=limit) if r.is_name]


@dataclass(frozen=True)
class _Match:
    chosen: Record | None
    others: list[Record]
    authors_differ: bool


async def _match(index: IndexFungorum, query: str) -> _Match:
    if not _words(query):
        return _Match(None, [], False)
    same, authors_differ = _same_name(query, await _candidates(index, query))
    chosen = None if authors_differ and len(same) > 1 else _choose(same)
    return _Match(chosen, [r for r in same if r is not chosen], authors_differ)


async def resolve(index: IndexFungorum, gbif: GBIF, query: str) -> ResolvedName:
    match = await _match(index, query)
    homonyms = [Homonym.read(r) for r in match.others]
    if match.chosen is None:
        if homonyms:
            return ResolvedName(query=query, status="ambiguous", homonyms=homonyms)
        suggestion = await _suggest(index, gbif, query)
        return ResolvedName(query=query, status="not_found", suggestion=suggestion)

    matched = await correct_spelling(index, match.chosen)
    current = await current_name(index, matched)
    if current is None:
        status: Status = "no_current_name"
    else:
        status = "current" if current.id == matched.id else "synonym"
    return ResolvedName(
        query=query,
        status=status,
        matched=Name.read(matched),
        misspelling=matched is not match.chosen,
        current=Name.read(current) if current else None,
        homonyms=homonyms,
        authors_differ=match.authors_differ,
    )


@dataclass(frozen=True)
class Fungus:
    """A fungus to look up elsewhere, where its records may be under any of its names."""

    record: Record
    synonyms: list[Record]

    @property
    def is_species(self) -> bool:
        """Whether it is a species or part of one, and not a genus or larger group."""
        return "SPECIFIC EPITHET" in self.record.fields

    def names(self, *, same_rank: bool) -> list[str]:
        """Its names, the current one first, without those that also mean another fungus."""
        names = [self.record.name]
        names += [
            r.name
            for r in self.synonyms
            if r.is_name
            and not r.is_later_homonym
            and (r.rank == self.record.rank if same_rank else self.is_species or r.rank == "gen.")
        ]
        # Index Fungorum writes "f.sp." and most others "f. sp.".
        spellings = [(name, name.replace(" f.sp. ", " f. sp. ")) for name in names]
        return list(dict.fromkeys(name for pair in spellings for name in pair))


async def identify(index: IndexFungorum, gbif: GBIF, query: str) -> Fungus:
    """The fungus `query` names. A ToolError if there isn't one, or no telling which."""
    match = await _match(index, query)
    if match.chosen is None:
        if match.others:
            choices = "; ".join(f"{r.name} {r.authors or ''}".strip() for r in match.others)
            raise ToolError(f"{query!r} is the name of several fungi. Add the authors: {choices}.")
        suggestion = await _suggest(index, gbif, query)
        raise ToolError(
            f"Index Fungorum has no fungus named {query!r}. "
            + (f"Did you mean {suggestion!r}?" if suggestion else "Give its scientific name.")
        )
    matched = await correct_spelling(index, match.chosen)
    current = await current_name(index, matched)
    if current is None:
        return Fungus(matched, [])
    return Fungus(current, await index.names_for(current.id))
