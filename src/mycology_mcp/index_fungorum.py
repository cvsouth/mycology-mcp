"""Index Fungorum: https://www.indexfungorum.org/ixfwebservice/fungus.asmx"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Literal, Self

from .http import Source

SearchBy = Literal["name", "epithet", "author"]

_SEARCHES: dict[SearchBy, str] = {
    "name": "NameSearch",
    "epithet": "EpithetSearch",
    "author": "AuthorSearch",
}


@dataclass(frozen=True, kw_only=True)
class Record:
    """One published name. A name published twice, by different authors, is two records."""

    id: int
    name: str
    authors: str | None
    year: str | None
    rank: str | None
    status: str | None
    # For a misspelling, this is the correct spelling, which may itself be out of use.
    current_id: int | None
    current_name: str | None
    fields: dict[str, str]

    @classmethod
    def read(cls, element: ET.Element) -> Self:
        fields = {_field(child.tag): (child.text or "").strip() for child in element}
        fields = {name: value for name, value in fields.items() if value}
        current_id = fields.get("CURRENT NAME RECORD NUMBER")
        return cls(
            id=int(fields["RECORD NUMBER"]),
            name=fields["NAME OF FUNGUS"],
            authors=fields.get("AUTHORS"),
            year=fields.get("YEAR OF PUBLICATION"),
            rank=fields.get("INFRASPECIFIC RANK"),
            status=fields.get("NAME STATUS"),
            current_id=int(current_id) if current_id else None,
            current_name=fields.get("CURRENT NAME"),
            fields=fields,
        )

    @property
    def is_name(self) -> bool:
        """False for a record of a later typification, which repeats the name it typifies."""
        return self.fields.get("STS FLAG") != "t"

    @property
    def is_misspelling(self) -> bool:
        return self.status == "Orthographic variant"

    @property
    def is_later_homonym(self) -> bool:
        """Whether an older name, for another fungus, is spelled the same (Article 53)."""
        note = self.fields.get("NOMENCLATURAL COMMENT", "")
        return self.status == "Illegitimate" and "Art. 52" not in note


def _field(tag: str) -> str:
    """The field an XML tag stands for: CURRENT_x0020_NAME is "CURRENT NAME"."""
    return re.sub(r"_x([0-9A-Fa-f]{4})_", lambda match: chr(int(match[1], 16)), tag)


class IndexFungorum(Source):
    name = "Index Fungorum"
    base_url = "https://www.indexfungorum.org/ixfwebservice/fungus.asmx"

    async def search(
        self, text: str, *, by: SearchBy = "name", anywhere: bool = False, limit: int
    ) -> list[Record]:
        """Names that start with `text`, or hold it `anywhere`, in alphabetical order."""
        return await self._records(
            _SEARCHES[by], SearchText=text, AnywhereInText=str(anywhere).lower(), MaxNumber=limit
        )

    async def find(self, name_id: int) -> Record | None:
        """The name with this ID, with its publication and classification."""
        records = await self._records("NameByKeyDs", NameKey=name_id)
        return records[0] if records else None

    async def names_for(self, current_id: int) -> list[Record]:
        """Every name whose current name is this one, itself included."""
        return await self._records("NamesByCurrentKey", CurrentKey=current_id)

    async def _records(self, operation: str, **params: str | int) -> list[Record]:
        response = await self.get(f"/{operation}", **params)
        try:
            root = ET.fromstring(response.content)
            return [Record.read(element) for element in root.iter("IndexFungorum")]
        except (ET.ParseError, KeyError, ValueError) as error:
            raise self.unreadable() from error
