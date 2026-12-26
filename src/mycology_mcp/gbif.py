"""GBIF, used only to guess what a misspelled name was meant to be."""

from .http import Source


class GBIF(Source):
    name = "GBIF"
    base_url = "https://api.gbif.org/v1"

    async def closest_name(self, name: str) -> str | None:
        """The name most like this one, of any living thing.

        Naming the kingdom would lose the moulds and mildews that mycologists study but GBIF does
        not count as fungi, such as Phytophthora.
        """
        match = (await self.get("/species/match", name=name)).json()
        # Other matches, such as HIGHERRANK, are only a genus or family the name might belong to.
        if match.get("matchType") not in ("EXACT", "FUZZY"):
            return None
        closest: str | None = match.get("canonicalName")
        return closest
