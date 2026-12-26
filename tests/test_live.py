"""Checks that the real APIs still answer as the server expects. Run with: uv run pytest -m live"""

from typing import Any

import pytest
from mcp import Client

from mycology_mcp import server

pytestmark = [pytest.mark.anyio, pytest.mark.live]


async def data(tool: str, **arguments: Any) -> dict[str, Any]:
    async with Client(server.mcp, raise_exceptions=True) as client:
        result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    content: dict[str, Any] | None = result.structured_content
    assert content
    return content


async def test_resolve() -> None:
    names = {
        "Agaricus muscarius": "Amanita muscaria",
        "Lentinus edodes": "Lentinula edodes",
        "Amanita muscaria (L.) Lam.": "Amanita muscaria",
        "Agaricus campestris Romell": "Omphalia campestris",
        "Amanita abietinum": "Amanita pantherina",
    }
    answer = await data("resolve_fungal_names", names=list(names))
    assert {name["query"]: name["current"]["name"] for name in answer["names"]} == names


async def test_suggestion() -> None:
    names = {
        "Bolettus edulis": "Boletus edulis",
        "Phytopthora infestans": "Phytophthora infestans",
        "Homo sapiens": None,
    }
    answer = await data("resolve_fungal_names", names=list(names))
    assert {name["query"]: name["suggestion"] for name in answer["names"]} == names


async def test_get_name() -> None:
    name = await data("get_fungal_name", name_id=375287)
    assert name["published_in"] == "Sp. pl. 2: 1172 (1753)"
    assert name["classification"]["family"] == "Amanitaceae"
    assert len(name["synonyms"]) > 20


@pytest.mark.parametrize(
    ("search_by", "text"), [("name", "Amanita mus"), ("epithet", "edodes"), ("author", "Pers.")]
)
async def test_search(search_by: str, text: str) -> None:
    answer = await data("search_fungal_names", text=text, search_by=search_by, limit=5)
    assert len(answer["names"]) == 5
    assert answer["more"]


async def test_hosts() -> None:
    answer = await data("get_hosts_and_associates", name="Magnaporthe oryzae")
    assert answer["fungus"]["name"] == "Pyricularia oryzae"
    rice = answer["lives_on"]["organisms"][0]
    assert (rice["name"], rice["kind"]) == ("Oryza sativa", "plant")
    assert rice["reports"] > 100
    assert rice["references"]
    # Soil and root samples, which would otherwise make trees hosts of rice blast.
    assert answer["same_sample"]["total"] > 0


async def test_specimens() -> None:
    answer = await data(
        "search_fungal_specimens", name="Lentinus edodes", country="Japan", per_page=2
    )
    assert "Lentinus edodes" in answer["searched_names"]
    # MyCoPortal has millions of records, and answers with them all if a filter's name is wrong.
    assert 0 < answer["total"] < 1000
    assert answer["sightings_left_out"] < 1000
    for specimen in answer["specimens"]:
        assert specimen["name"].split(" var. ")[0] in answer["searched_names"]
        assert specimen["country"] == "Japan"


async def test_sequences() -> None:
    answer = await data("find_sequences", name="Candida auris", types_only=True)
    assert 0 < answer["total"] < 50
    reference = next(s for s in answer["sequences"] if s["accession"].startswith("NR_"))
    assert reference["type_material"]
    sequence = await data("get_sequence", accession=reference["accession"])
    assert len(sequence["sequence"]) == reference["length"]
    assert set(sequence["sequence"]) <= set("ACGTRYSWKMBDHVN")


async def test_genus_shared_with_bacteria() -> None:
    answer = await data("find_sequences", name="Morganella", gene="any")
    assert answer["sequences"]
    assert all("Morganella morganii" not in s["organism"] for s in answer["sequences"])
