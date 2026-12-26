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
