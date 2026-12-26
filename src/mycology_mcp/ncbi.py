"""GenBank and RefSeq, through NCBI's E-utilities: https://www.ncbi.nlm.nih.gov/books/NBK25497/"""

from typing import Any, Literal, Self

import httpx2
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from .http import Source
from .models import Name

Gene = Literal["ITS", "LSU", "SSU", "TEF1", "RPB1", "RPB2", "any"]

# How submitters title each gene. "ITS region" is how RefSeq titles its reference sequences.
_TITLES: dict[Gene, list[str]] = {
    "ITS": ["internal transcribed spacer", "ITS region", "ITS1", "ITS2"],
    "LSU": ["large subunit ribosomal RNA", "LSU rRNA", "28S", "26S", "25S"],
    "SSU": ["small subunit ribosomal RNA", "SSU rRNA", "18S"],
    "TEF1": [
        "translation elongation factor 1",
        "translation elongation factor 1-alpha",
        "elongation factor 1-alpha",
        "tef1",
        "tef1-alpha",
        "EF1a",
    ],
    "RPB1": ["RPB1", "RNA polymerase II largest subunit"],
    "RPB2": ["RPB2", "RNA polymerase II second largest subunit"],
    "any": [],
}
# Some genera of fungi share a name with one of these. Water and slime moulds are not left out.
_NOT_STUDIED = "(Bacteria[Organism] OR Archaea[Organism] OR Metazoa[Organism] OR " + (
    "Viridiplantae[Organism] OR Viruses[Organism])"
)
LONGEST = 20_000


class NCBI(Source):
    name = "NCBI"
    base_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

    # NCBI allows three requests a second, and refuses any more.
    seconds_between_requests = 0.4

    async def get(self, path: str, **params: Any) -> httpx2.Response:
        return await super().get(path, **params, db="nuccore", tool="mycology-mcp")

    async def search(
        self, names: list[str], *, gene: Gene, types_only: bool, offset: int, limit: int
    ) -> tuple[int, list[str]]:
        """How many sequences match, and the IDs of some, newest first."""
        terms = [" OR ".join(f'"{name}"[Organism]' for name in names)]
        if titles := _TITLES[gene]:
            terms.append(" OR ".join(f'"{title}"[Title]' for title in titles))
        if types_only:
            terms.append('"sequence from type"[Filter]')
        term = " AND ".join(f"({term})" for term in terms) + f" NOT {_NOT_STUDIED}"
        data = await self.get_json(
            "/esearch.fcgi", term=term, retmode="json", retstart=offset, retmax=limit
        )
        try:
            result = data["esearchresult"]
            return int(result["count"]), list(result["idlist"])
        except (KeyError, TypeError, ValueError) as error:
            raise self.unreadable() from error

    async def summaries(self, ids: list[str]) -> list[dict[str, Any]]:
        """What is known of each ID or accession. Those that do not exist are left out."""
        if not ids:
            return []
        data = await self.get_json("/esummary.fcgi", id=",".join(ids), retmode="json")
        try:
            result = data["result"]
            return [result[uid] for uid in result["uids"] if "error" not in result[uid]]
        except (KeyError, TypeError) as error:
            raise self.unreadable() from error

    async def bases(self, accession: str) -> str:
        response = await self.get("/efetch.fcgi", id=accession, rettype="fasta", retmode="text")
        title, *lines = response.text.strip().splitlines() or [""]
        if not title.startswith(">"):
            raise self.unreadable()
        return "".join(line.strip() for line in lines)


class SequenceSummary(BaseModel):
    accession: str
    title: str
    organism: str = Field(description="NCBI's name for it, which may differ from Index Fungorum's")
    length: int = Field(description="In bases")
    type_material: str | None = Field(
        default=None, description="Given when it is from a type, and so sure to be this species"
    )
    voucher: str | None = Field(default=None, description="The specimen it came from")
    strain: str | None = None
    host: str | None = None
    isolation_source: str | None = None
    country: str | None = None
    collected: str | None = None
    url: str

    @classmethod
    def read(cls, data: dict[str, Any]) -> Self:
        return cls(**cls._values(data))

    @classmethod
    def _values(cls, data: dict[str, Any]) -> dict[str, Any]:
        # Two lists in step, such as "strain|country" and "MRF349|Spain".
        kinds, values = data.get("subtype", "").split("|"), data.get("subname", "").split("|")
        notes = dict(zip(kinds, values, strict=True)) if len(kinds) == len(values) else {}
        accession = data["accessionversion"]
        return {
            "accession": accession,
            "title": data["title"],
            "organism": data["organism"],
            "length": data["slen"],
            "type_material": notes.get("type_material"),
            "voucher": notes.get("specimen_voucher") or notes.get("culture_collection"),
            "strain": notes.get("strain") or notes.get("isolate"),
            "host": notes.get("host"),
            "isolation_source": notes.get("isolation_source"),
            "country": notes.get("country") or notes.get("geo_loc_name"),
            "collected": notes.get("collection_date"),
            "url": f"https://www.ncbi.nlm.nih.gov/nuccore/{accession}",
        }


class Sequence(SequenceSummary):
    sequence: str


class Sequences(BaseModel):
    fungus: Name = Field(description="The current name, or the name given if it has none")
    searched_names: list[str]
    total: int
    page: int
    sequences: list[SequenceSummary] = Field(description="Newest first")


async def read_sequence(ncbi: NCBI, accession: str) -> Sequence:
    found = await ncbi.summaries([accession])
    if not found:
        raise ToolError(f"NCBI has no sequence {accession}. Find some with find_sequences.")
    values = SequenceSummary.read(found[0])
    if values.length > LONGEST:
        raise ToolError(
            f"{accession} has {values.length:,} bases, and this tool gives at most {LONGEST:,}. "
            f"Download it from {values.url}"
        )
    return Sequence(**values.model_dump(), sequence=await ncbi.bases(values.accession))
