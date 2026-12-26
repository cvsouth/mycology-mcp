"""MyCoPortal, the records of some two hundred fungal collections: https://www.mycoportal.org

It ignores a parameter it does not know, and so answers a misspelled one with every record it has.
"""

import datetime as dt
import textwrap
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Self

from pydantic import BaseModel, Field

from .http import Source, gather
from .models import Name

SITE = "https://mycoportal.org/portal/collections/individual/index.php"
# Each name is a request, or two, and they are made one after another.
_MOST_NAMES = 20
# The records of one country are split between these, as their labels are.
_UNITED_STATES = ["United States", "USA"]
_UNITED_STATES_NAMES = {"united states", "united states of america", "us", "usa", "u.s.", "u.s.a."}


@dataclass(frozen=True)
class Collections:
    names: dict[int, str]
    # Those that hold sightings, such as iNaturalist's, and not specimens.
    observations: frozenset[int]


class MyCoPortal(Source):
    name = "MyCoPortal"
    base_url = "https://mycoportal.org/portal/api/v2"
    # It publishes no limit, but refuses requests for a while after ten in a second.
    requests_at_once = 1
    seconds_between_requests = 0.4
    _collections: Collections | None = None

    async def collections(self) -> Collections:
        if self._collections is None:
            every, observations = await gather(
                [
                    lambda: self._results("/collection", limit=1000),
                    lambda: self._results("/collection", limit=1000, collectionType="observations"),
                ]
            )
            self._collections = Collections(
                names={c["collID"]: c["collectionName"] for c in every},
                observations=frozenset(c["collID"] for c in observations),
            )
        return self._collections

    async def count(self, query: dict[str, str]) -> dict[int, int]:
        """How many records match, by the ID of the collection that holds them."""
        results = await self._results("/occurrence", **query, returnStatistics="true")
        return {r["collid"]: r["occurrenceCount"] for r in results}

    async def records(
        self, query: dict[str, str], *, collection: int, offset: int, limit: int
    ) -> list[dict[str, Any]]:
        return await self._results(
            "/occurrence", **query, collid=collection, offset=offset, limit=limit
        )

    async def _results(self, path: str, **params: str | int) -> list[dict[str, Any]]:
        data = await self.get_json(path, **params)
        try:
            results: list[dict[str, Any]] = data["results"]
        except (KeyError, TypeError) as error:
            raise self.unreadable() from error
        return results


class Specimen(BaseModel):
    name: str | None = Field(description="The name it is filed under, which may be out of date")
    collection: str
    catalog_number: str | None = None
    type_status: str | None = Field(default=None, description="Such as holotype, for a type")
    collector: str | None = None
    collector_number: str | None = None
    date: str | None = None
    country: str | None = None
    state: str | None = None
    locality: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    habitat: str | None = None
    substrate: str | None = None
    associated_species: str | None = None
    identified_by: str | None = None
    url: str

    @classmethod
    def read(cls, data: dict[str, Any], collection: str) -> Self:
        def text(field: str) -> str | None:
            value = " ".join(str(data.get(field) or "").split())
            return textwrap.shorten(value, 300, placeholder=" …") or None

        return cls(
            name=text("sciname"),
            collection=collection,
            catalog_number=text("catalogNumber"),
            type_status=text("typeStatus"),
            collector=text("recordedBy"),
            collector_number=text("recordNumber"),
            date=text("eventDate") or text("verbatimEventDate"),
            country=text("country"),
            state=text("stateProvince"),
            locality=text("locality"),
            latitude=data.get("decimalLatitude"),
            longitude=data.get("decimalLongitude"),
            habitat=text("habitat"),
            substrate=text("substrate"),
            associated_species=text("associatedTaxa"),
            identified_by=text("identifiedBy"),
            url=f"{SITE}?occid={data['occid']}",
        )


class CollectionCount(BaseModel):
    id: int = Field(description="For collection_id")
    name: str
    specimens: int


class Specimens(BaseModel):
    fungus: Name = Field(description="The current name, or the name given if it has none")
    searched_names: list[str]
    names_left_out: list[str] = Field(
        description="Older names that were not searched, as there were too many"
    )
    total: int
    page: int
    sightings_left_out: int = Field(description="Matching records that are not specimens")
    collections_total: int
    collections: list[CollectionCount] = Field(description="Those with the most, up to 20")
    specimens: list[Specimen] = Field(description="From the collection with the most first")


async def find_specimens(
    portal: MyCoPortal,
    fungus: Name,
    names: list[str],
    *,
    country: str | None,
    state: str | None,
    date_from: dt.date | None,
    date_to: dt.date | None,
    collection_id: int | None,
    page: int,
    per_page: int,
) -> Specimens:
    where = {"includeChildTaxa": "true"}
    if state:
        where["stateProvince"] = state
    if date_from:
        where["eventDateMin"] = date_from.isoformat()
    if date_to:
        where["eventDateMax"] = date_to.isoformat()
    countries: list[str | None] = [country]
    if country and country.casefold() in _UNITED_STATES_NAMES:
        countries = [*_UNITED_STATES]
    # One request takes one name and one country.
    queries = [
        where | {"scientificName": name} | ({"country": place} if place else {})
        for name in names[:_MOST_NAMES]
        for place in countries
    ]

    collections = await portal.collections()
    counts = await gather([lambda q=q: portal.count(q) for q in queries])

    held: dict[int, int] = {}
    sightings = 0
    for count in counts:
        for collection, number in count.items():
            if collection_id is not None and collection != collection_id:
                continue
            if collection in collections.observations:
                sightings += number
            else:
                held[collection] = held.get(collection, 0) + number
    ranked = sorted(held, key=lambda collection: (-held[collection], collection))

    # Treat every collection's answer to every query as one long list, and read a page of it.
    reads: list[Callable[[], Awaitable[list[Specimen]]]] = []
    skip, wanted = (page - 1) * per_page, per_page
    for collection in ranked:
        for query, count in zip(queries, counts, strict=True):
            number = count.get(collection, 0)
            take = min(number - skip, wanted)
            if take > 0:
                reads.append(_read(portal, collections, query, collection, skip, take))
                wanted -= take
            skip = max(0, skip - number)

    return Specimens(
        fungus=fungus,
        searched_names=names[:_MOST_NAMES],
        names_left_out=names[_MOST_NAMES:],
        total=sum(held.values()),
        page=page,
        sightings_left_out=sightings,
        collections_total=len(ranked),
        collections=[
            CollectionCount(id=c, name=collections.names.get(c, str(c)), specimens=held[c])
            for c in ranked[:20]
        ],
        specimens=[specimen for found in await gather(reads) for specimen in found],
    )


def _read(
    portal: MyCoPortal,
    collections: Collections,
    query: dict[str, str],
    collection: int,
    offset: int,
    limit: int,
) -> Callable[[], Awaitable[list[Specimen]]]:
    async def read() -> list[Specimen]:
        records = await portal.records(query, collection=collection, offset=offset, limit=limit)
        name = collections.names.get(collection, str(collection))
        return [Specimen.read(record, name) for record in records]

    return read
