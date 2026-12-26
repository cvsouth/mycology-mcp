"""What the tools return, and how each is read from Index Fungorum's records."""

import html
import re
from typing import Any, Literal, Self

from pydantic import BaseModel, Field

from .index_fungorum import Record

SITE = "https://www.indexfungorum.org"
Status = Literal["current", "synonym", "no_current_name", "ambiguous", "not_found"]


def _plain(text: str | None) -> str | None:
    """`text` without its HTML, or the record numbers that mark its links: 17045$Amanita."""
    return html.unescape(re.sub(r"<[^>]+>|\b\d+\$", "", text)).strip() or None if text else None


class Name(BaseModel):
    id: int = Field(description="Index Fungorum ID")
    name: str
    authors: str | None = None
    year: str | None = None
    rank: str | None = Field(default=None, description="Abbreviated, such as sp., var. or gen.")
    nomenclatural_status: str | None = Field(
        default=None,
        description="Whether it was published by the rules. Does not say whether it is in use",
    )

    @classmethod
    def read(cls, record: Record) -> Self:
        return cls(**cls._values(record))

    @classmethod
    def _values(cls, record: Record) -> dict[str, Any]:
        return {
            "id": record.id,
            "name": record.name,
            "authors": record.authors,
            "year": record.year,
            "rank": record.rank,
            "nomenclatural_status": record.status,
        }


class Homonym(Name):
    current_name: str | None = None

    @classmethod
    def _values(cls, record: Record) -> dict[str, Any]:
        return {**super()._values(record), "current_name": record.current_name}


class FoundName(Homonym):
    """A search result."""


class ResolvedName(BaseModel):
    query: str
    status: Status = Field(
        description="synonym: use `current` instead. no_current_name: the name exists, but Index "
        "Fungorum does not say what it is called now. ambiguous: `homonyms` holds the choices"
    )
    matched: Name | None = Field(default=None, description="The name that query was taken to mean")
    authors_differ: bool = Field(
        default=False,
        description="True when query cites authors other than those of `matched`. They may only be "
        "abbreviated differently",
    )
    misspelling: bool = Field(
        default=False, description="True when query is a known misspelling of `matched`"
    )
    current: Name | None = Field(default=None, description="The name in use now")
    homonyms: list[Homonym] = Field(default=[], description="Other names spelled the same way")
    suggestion: str | None = Field(
        default=None,
        description="A similar name that does exist. A guess: check it before using it",
    )


class ResolvedNames(BaseModel):
    names: list[ResolvedName] = Field(description="In the order they were given")


class FoundNames(BaseModel):
    names: list[FoundName]
    more: bool = Field(description="True when there are more than limit allowed")


class Classification(BaseModel):
    kingdom: str | None = None
    phylum: str | None = None
    class_: str | None = Field(default=None, serialization_alias="class")
    order: str | None = None
    family: str | None = None
    genus: str | None = None

    @classmethod
    def read(cls, record: Record) -> Self | None:
        field = record.fields.get
        if not field("Kingdom name"):  # Families and above have none.
            return None
        return cls(
            kingdom=field("Kingdom name"),
            phylum=field("Phylum name"),
            class_=field("Class name"),
            order=field("Order name"),
            family=field("Family name"),
            genus=field("Genus name"),
        )


class NameDetails(Name):
    nomenclatural_note: str | None = Field(
        default=None, description="The rule behind nomenclatural_status, if any"
    )
    correct_spelling: str | None = Field(
        default=None, description="Given when this name is a misspelling"
    )
    comment: str | None = Field(default=None, description="Index Fungorum's editors' note")
    published_in: str | None = None
    publication_url: str | None = Field(
        default=None, description="A scan of the page, where there is one"
    )
    host: str | None = Field(
        default=None, description="Host or habitat in the original description"
    )
    location: str | None = Field(default=None, description="Place in the original description")
    typification: str | None = None
    basionym: Name | None = Field(
        default=None, description="The first name for this species, if this one was moved from it"
    )
    current: Name | None = Field(
        default=None, description="The name in use now, which may be this one"
    )
    classification: Classification | None = Field(default=None, description="Of the current name")
    synonyms: list[Name] = Field(description="Every other name for the current name")
    url: str

    @classmethod
    def build(
        cls,
        record: Record,
        *,
        basionym: Record | None,
        current: Record | None,
        names: list[Record],
    ) -> Self:
        field = record.fields.get
        link = field("CORRECTION", "")
        return cls(
            **cls._values(record),
            nomenclatural_note=_plain(field("NOMENCLATURAL COMMENT")),
            correct_spelling=field("ORTHOGRAPHY COMMENT") if record.is_misspelling else None,
            # On a misspelling it only says that it is one.
            comment=None if record.is_misspelling else _plain(field("EDITORIAL COMMENT")),
            published_in=_publication(record),
            publication_url=link if link.startswith("http") else None,
            host=_plain(field("HOST")),
            location=_plain(field("LOCATION")),
            typification=_plain(field("TYPIFICATION DETAILS")),
            basionym=Name.read(basionym) if basionym else None,
            current=Name.read(current) if current else None,
            classification=Classification.read(current) if current else None,
            synonyms=[Name.read(r) for r in names if r.is_name and current and r.id != current.id],
            url=f"{SITE}/names/NamesRecord.asp?RecordID={record.id}",
        )


def _publication(record: Record) -> str | None:
    """Where a name was published, such as "Encycl. Méth. Bot. (Paris) 1(1): 111 (1783)"."""
    field = record.fields.get
    title = _plain(field("pubIMIAbbr") or field("pubOriginalTitle"))
    if not title:
        return None
    place, volume, part, page = (
        field(name) for name in ("pubIMIAbbrLoc", "VOLUME", "PART", "PAGE")
    )
    text = title + (f" ({place})" if place else "")
    if volume or part:
        text += f" {volume or ''}" + (f"({part})" if part else "")
    if page:
        text += f": {page}"
    return text + (f" ({record.year})" if record.year else "")
