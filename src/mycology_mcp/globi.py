"""Global Biotic Interactions: https://www.globalbioticinteractions.org

GloBI gathers interactions from hundreds of datasets, and passes on what each one claims. The
datasets differ a great deal in what they know, so their evidence is kept apart here.
"""

import re
import textwrap
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from .http import Source, gather
from .models import Name

LIVES_ON = {
    "acquiresNutrientsFrom",
    "allelopathOf",
    "commensalistOf",
    "eats",
    "ectoparasiteOf",
    "endoparasiteOf",
    "epiphyteOf",
    "hasArbuscularMycorrhizalHost",
    "hasEctomycorrhizalHost",
    "hasHabitat",
    "hasHost",
    "hemiparasiteOf",
    "kills",
    "mutualistOf",
    "parasiteOf",
    "parasitoidOf",
    "pathogenOf",
    "preysOn",
    "rootparasiteOf",
    "symbiontOf",
}
LIVES_ON_IT = {
    "createsHabitatFor",
    "eatenBy",
    "hasDispersalVector",
    "hasEctoparasite",
    "hasEndoparasite",
    "hasEpiphyte",
    "hasParasite",
    "hasParasitoid",
    "hasPathogen",
    "hasVector",
    "hostOf",
    "killedBy",
    "preyedUponBy",
    "providesNutrientsFor",
    "visitedBy",
}
# These report what DNA was in the same soil or plant sample, whatever they call the interaction.
# GlobalFungi calls it symbiontOf, and so has mosses as symbionts of Boletus edulis.
SAME_SAMPLE = {
    "globalbioticinteractions/globalfungi",
    "CALeDNA/Klamath-mountains",
    "beraute/Klamath-mountains",
}
# These were extracted from text by software. The names say so better than GloBI's do.
MACHINE_READ = {
    "fkeck/gpt_interactions": "Papers read by a language model (Keck et al.)",
    "EOL/pseudonitzchia": "Encyclopedia of Life text mining",
}

Kind = Literal["animal", "bacterium", "fungus", "plant", "virus"]
# Groups that show what kind of organism a name was taken for. Not every one starts at a kingdom.
_KINDS: dict[Kind, set[str]] = {
    "animal": {"Animalia", "Metazoa", "Chordata", "Arthropoda", "Actinopterygii"},
    "bacterium": {"Bacteria"},
    "fungus": {"Fungi"},
    "plant": {"Plantae", "Viridiplantae", "Streptophyta"}
    | {"Spermatophytes", "Gymnosperms", "Angiosperms"},
    "virus": {"Viruses"},
}

_LIMIT = 20_000
_NAMES_AT_ONCE = 40  # So that the URL is not too long.
_FIELDS = [
    "interaction_type",
    "target_taxon_name",
    "target_taxon_path",
    "study_source_id",
    "study_citation",
    "study_url",
]


@dataclass(frozen=True)
class Interaction:
    """One report that the fungus has this relationship with `partner`."""

    type: str
    partner: str
    partner_path: str | None
    dataset: str
    citation: str | None
    url: str | None


class GloBI(Source):
    name = "GloBI"
    base_url = "https://api.globalbioticinteractions.org"

    async def interactions(
        self, names: list[str], *, include_children: bool
    ) -> tuple[list[Interaction], bool]:
        """What is reported under any of `names`, and whether there was more than could be read."""
        batches = [names[i : i + _NAMES_AT_ONCE] for i in range(0, len(names), _NAMES_AT_ONCE)]

        async def read(batch: list[str]) -> list[Interaction]:
            data = await self.get_json(
                "/interaction",
                sourceTaxon=batch,
                exactNameMatchOnly=str(not include_children).lower(),
                includeObservations="true",
                field=_FIELDS,
                type="json",
                limit=_LIMIT,
            )
            try:
                return [Interaction(*row) for row in data["data"]]
            except (KeyError, TypeError) as error:
                raise self.unreadable() from error

        found = await gather([lambda batch=batch: read(batch) for batch in batches])
        return [i for batch in found for i in batch], any(len(b) >= _LIMIT for b in found)


class Reference(BaseModel):
    citation: str | None = None
    url: str | None = None


class Associate(BaseModel):
    name: str
    kind: Kind | None = Field(
        description="What GloBI took the name for. Where that makes no sense, such as an animal "
        "with mycorrhizas, GloBI has probably misread the name: do not repeat it as fact"
    )
    relationships: list[str] = Field(description="What the sources say of the fungus")
    reports: int
    sources: list[str] = Field(description="The datasets that report it, most reports first")
    machine_read: bool = Field(
        description="True when every report was extracted from text by software. Check these"
    )
    references: list[Reference] = Field(description="Up to two of the reports")


class Associates(BaseModel):
    total: int = Field(description="How many organisms, of which the most reported are listed")
    organisms: list[Associate]


class SameSample(BaseModel):
    total: int
    names: list[str]


class HostsAndAssociates(BaseModel):
    fungus: Name = Field(description="The current name, or the name given if it has none")
    searched_names: list[str]
    lives_on: Associates = Field(
        description="What the fungus lives on, with or from: hosts, mycorrhizal partners, food"
    )
    lives_on_it: Associates = Field(
        description="What lives on the fungus or eats it. A few plants do, but most plants here "
        "come from datasets that have the two the wrong way round"
    )
    associated_with: Associates = Field(
        description="Recorded with the fungus, without saying how they are related. Often the "
        "trees an observer or a specimen's label mentions"
    )
    same_sample: SameSample = Field(
        description="DNA of both was in one soil or plant sample. Not evidence of a relationship"
    )
    partial: bool = Field(description="True when there were too many reports to read them all")

    @classmethod
    def build(
        cls,
        fungus: Name,
        searched_names: list[str],
        interactions: list[Interaction],
        *,
        partial: bool,
        limit: int,
    ) -> "HostsAndAssociates":
        known = [i for i in interactions if i.partner and i.partner not in ("no name", "no:match")]
        reported = [i for i in known if i.dataset not in SAME_SAMPLE]
        together = _by_partner(i for i in known if i.dataset in SAME_SAMPLE)
        return cls(
            fungus=fungus,
            searched_names=searched_names,
            lives_on=_associates((i for i in reported if i.type in LIVES_ON), limit),
            lives_on_it=_associates((i for i in reported if i.type in LIVES_ON_IT), limit),
            associated_with=_associates(
                (i for i in reported if i.type not in LIVES_ON | LIVES_ON_IT), limit
            ),
            same_sample=SameSample(total=len(together), names=list(together)[:limit]),
            partial=partial,
        )


def _by_partner(interactions: Iterable[Interaction]) -> dict[str, list[Interaction]]:
    """The reports for each partner, the most reported first."""
    partners: dict[str, list[Interaction]] = {}
    for interaction in interactions:
        partners.setdefault(interaction.partner, []).append(interaction)
    return dict(sorted(partners.items(), key=lambda item: (-len(item[1]), item[0])))


def _most_common(values: Iterable[str]) -> list[str]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return sorted(counts, key=lambda value: (-counts[value], value))


def _associates(interactions: Iterable[Interaction], limit: int) -> Associates:
    partners = _by_partner(interactions)
    return Associates(
        total=len(partners),
        organisms=[
            Associate(
                name=name,
                kind=_kind(reports[0].partner_path),
                relationships=_most_common(_in_words(r.type) for r in reports),
                reports=len(reports),
                sources=_most_common(
                    MACHINE_READ.get(r.dataset, r.dataset.rsplit("/", 1)[-1]) for r in reports
                ),
                machine_read=all(r.dataset in MACHINE_READ for r in reports),
                references=_references(reports),
            )
            for name, reports in list(partners.items())[:limit]
        ],
    )


def _kind(path: str | None) -> Kind | None:
    groups = {group.strip() for group in (path or "").split("|")}
    return next((kind for kind, known in _KINDS.items() if groups & known), None)


def _in_words(interaction_type: str) -> str:
    """hasEctomycorrhizalHost as "has ectomycorrhizal host"."""
    return re.sub(r"(?<=[a-z])([A-Z])", r" \1", interaction_type).lower()


def _references(reports: list[Interaction]) -> list[Reference]:
    references: dict[str, Reference] = {}
    for report in sorted(reports, key=lambda r: r.dataset in MACHINE_READ):
        text = " ".join((report.citation or "").split())
        link = text if re.fullmatch(r"https?://\S+", text) else None
        if text or report.url:
            references.setdefault(
                text or report.url or "",
                Reference(
                    citation=textwrap.shorten(text, 250, placeholder=" …")
                    if text and not link
                    else None,
                    url=report.url or link,
                ),
            )
    return list(references.values())[:2]
