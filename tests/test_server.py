"""Calls the tools as an MCP client does, with the sources' answers faked at the HTTP layer."""

import json
from functools import partial
from typing import Any
from xml.sax.saxutils import escape

import httpx2
import pytest
from mcp import Client
from mcp.types import CallToolResult

from mycology_mcp import http, server
from mycology_mcp.gbif import GBIF
from mycology_mcp.globi import GloBI
from mycology_mcp.index_fungorum import IndexFungorum
from mycology_mcp.mycoportal import MyCoPortal
from mycology_mcp.ncbi import NCBI

pytestmark = pytest.mark.anyio

Fields = dict[str, str | int]


def record(
    id: int,
    name: str,
    authors: str,
    year: int,
    current: tuple[int, str] | None,
    status: str = "Legitimate",
    rank: str = "sp.",
    **more: str | int,
) -> Fields:
    fields: Fields = {
        "NAME OF FUNGUS": name,
        "AUTHORS": authors,
        "INFRASPECIFIC RANK": rank,
        "YEAR OF PUBLICATION": year,
        "RECORD NUMBER": id,
        "BASIONYM RECORD NUMBER": id,
        "NAME STATUS": status,
    }
    if current:
        fields |= {"CURRENT NAME RECORD NUMBER": current[0], "CURRENT NAME": current[1]}
    if rank not in ("gen.", "fam."):
        fields["SPECIFIC EPITHET"] = name.split()[1]
    return fields | {key.replace("_", " "): value for key, value in more.items()}


MUSCARIA = (161267, "Amanita muscaria")
CAMPESTRIS = (356498, "Agaricus campestris")
MISSPELLING = "Orthographic variant"

# As Index Fungorum has them.
RECORDS = [
    record(356498, "Agaricus campestris", "L.", 1753, CAMPESTRIS),
    record(494583, "Agaricus campestris", "Scop.", 1772, None, "Illegitimate"),
    record(
        665359,
        "Agaricus campestris",
        "Romell",
        1895,
        (213940, "Omphalia campestris"),
        "Illegitimate",
    ),
    record(599544, "Agaricus campestris", "L.", 2016, None, "", STS_FLAG="t"),
    record(213940, "Omphalia campestris", "(Romell) Sacc. & P. Syd.", 1899, (213940, "")),
    record(
        375287,
        "Agaricus muscarius",
        "L.",
        1753,
        MUSCARIA,
        VOLUME=2,
        PAGE=1172,
        CORRECTION="https://www.biodiversitylibrary.org/page/359193",
        HOST="in meadows",
        LOCATION="Europe",
        pubIMIAbbr="<i>Sp. pl.</i>",
        Kingdom_name="Fungi",
        Family_name="Agaricaceae",
    ),
    record(
        161267,
        "Amanita muscaria",
        "(L.) Lam.",
        1783,
        MUSCARIA,
        BASIONYM_RECORD_NUMBER=375287,
        VOLUME=1,
        PART=1,
        PAGE=111,
        pubIMIAbbr="Encycl. Méth. Bot.",
        pubIMIAbbrLoc="Paris",
        Kingdom_name="Fungi",
        Class_name="Agaricomycetes",
        Family_name="Amanitaceae",
    ),
    record(374047, "Amanita muscaria f. guessowii", "(Veselý) Neville", 2002, MUSCARIA, rank="f."),
    record(486234, "Amanita muscaria var. guessowii", "Veselý", 1933, MUSCARIA, rank="var."),
    record(327213, "Amanita abietinum", "E.-J. Gilbert", 1929, (367845, ""), MISSPELLING),
    record(367845, "Amanita abietum", "E.-J. Gilbert", 1929, (156565, "Amanita pantherina")),
    record(156565, "Amanita pantherina", "(DC.) Krombh.", 1846, (156565, "Amanita pantherina")),
    record(356530, "Boletus edulis", "Bull.", 1782, (356530, "Boletus edulis")),
    record(426098, "Boletus edulis f. edulis", "Bull.", 1782, None, rank="f."),
    record(
        3,
        "Boletus citrinus",
        "Planer",
        1788,
        MUSCARIA,
        "Illegitimate",
        NOMENCLATURAL_COMMENT="Nom. illegit., Art. 53.1",
    ),
    record(4, "Fusarium oxysporum f.sp. cubense", "Snyder", 1940, None, rank="f.sp."),
    record(5, "Amanita", "Pers.", 1797, (5, "Amanita"), rank="gen."),
    record(6, "Venenarius", "Earle", 1909, (5, "Amanita"), rank="gen."),
    record(1, "Boletus dubius", "A. Smith", 1900, (356530, "Boletus edulis")),
    record(2, "Boletus dubius", "B. Jones", 1910, (156565, "Amanita pantherina")),
]


def xml(records: list[Fields]) -> httpx2.Response:
    body = "".join(
        "<IndexFungorum>"
        + "".join(
            f"<{tag}>{escape(str(value))}</{tag}>"
            for tag, value in ((k.replace(" ", "_x0020_"), v) for k, v in fields.items())
        )
        + "</IndexFungorum>"
        for fields in records
    )
    return httpx2.Response(200, content=f"<NewDataSet>{body}</NewDataSet>".encode())


def interaction(
    type: str,
    partner: str,
    path: str = "Plantae",
    dataset: str = "globalbioticinteractions/usda-fungus-host",
    citation: str | None = "Farr 2021",
    url: str | None = None,
) -> list[str | None]:
    return [type, partner, path, dataset, citation, url]


def specimen(occid: int, collid: int, sciname: str, country: str = "Sweden") -> dict[str, Any]:
    return {"occid": occid, "collid": collid, "sciname": sciname, "country": country}


COLLECTIONS = {1: "New York Botanical Garden", 2: "Kew Fungarium", 86: "iNaturalist"}
SPECIMENS = [
    specimen(10, 1, "Amanita muscaria"),
    specimen(11, 1, "Amanita muscaria", "USA"),
    specimen(12, 1, "Agaricus muscarius", "United States"),
    specimen(13, 2, "Agaricus muscarius"),
    specimen(14, 86, "Amanita muscaria"),
    # Not this fungus, though a homonym of its name.
    specimen(15, 2, "Boletus citrinus"),
]
SEQUENCE = {
    "accessionversion": "NR_100000.1",
    "title": "Amanita muscaria ITS region; from TYPE material",
    "organism": "Amanita muscaria",
    "slen": 8,
    "subtype": "specimen_voucher|country|type_material",
    "subname": "K 1|Sweden|type material of Amanita muscaria",
}
# MyCoPortal ignores any other parameter, and answers with every record it has.
OCCURRENCE_PARAMETERS = {
    "scientificName",
    "includeChildTaxa",
    "country",
    "stateProvince",
    "eventDateMin",
    "eventDateMax",
    "collid",
    "returnStatistics",
    "limit",
    "offset",
}


class FakeWeb:
    """Answers as Index Fungorum does, from RECORDS, and as the other sources do."""

    def __init__(self) -> None:
        self.interactions: list[list[str | None]] = []
        self.sequences: dict[str, dict[str, Any]] = {"1": SEQUENCE}
        self.refusals = 0
        self.closest: dict[str, tuple[str, str]] = {}
        self.failure: httpx2.Response | Exception | None = None
        self.gbif_failure: httpx2.Response | None = None
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        query = request.url.params
        if self.refusals:
            self.refusals -= 1
            return httpx2.Response(429)
        match request.url.host:
            case "api.globalbioticinteractions.org":
                return httpx2.Response(200, json={"data": self.interactions})
            case "mycoportal.org":
                return httpx2.Response(200, json={"results": self.mycoportal(request)})
            case "eutils.ncbi.nlm.nih.gov":
                return self.ncbi(request)
        if request.url.host == "api.gbif.org":
            kind, name = self.closest.get(query["name"], ("NONE", ""))
            return self.gbif_failure or httpx2.Response(
                200, json={"matchType": kind, "canonicalName": name}
            )
        if isinstance(self.failure, Exception):
            raise self.failure
        if self.failure:
            return self.failure
        match request.url.path.rsplit("/", 1)[1]:
            case "NameByKeyDs":
                found = [r for r in RECORDS if r["RECORD NUMBER"] == int(query["NameKey"])]
            case "NamesByCurrentKey":
                key = int(query["CurrentKey"])
                found = [r for r in RECORDS if r.get("CURRENT NAME RECORD NUMBER") == key]
            case _:
                start = query["SearchText"].casefold()
                found = [
                    r for r in RECORDS if str(r["NAME OF FUNGUS"]).casefold().startswith(start)
                ]
                found = found[: int(query["MaxNumber"])]
        return xml(found)

    def mycoportal(self, request: httpx2.Request) -> list[dict[str, Any]]:
        query = request.url.params
        if request.url.path.endswith("/collection"):
            ids = [86] if query.get("collectionType") == "observations" else list(COLLECTIONS)
            return [{"collID": i, "collectionName": COLLECTIONS[i]} for i in ids]
        assert set(query) <= OCCURRENCE_PARAMETERS
        found = [
            s
            for s in SPECIMENS
            if s["sciname"] == query["scientificName"]
            and s["country"] == query.get("country", s["country"])
            and str(s["collid"]) == query.get("collid", str(s["collid"]))
        ]
        if "returnStatistics" not in query:
            start = int(query["offset"])
            return found[start : start + int(query["limit"])]
        ids = [s["collid"] for s in found]
        return [{"collid": i, "occurrenceCount": ids.count(i)} for i in sorted(set(ids))]

    def ncbi(self, request: httpx2.Request) -> httpx2.Response:
        query = request.url.params
        match request.url.path.rsplit("/", 1)[1]:
            case "esearch.fcgi":
                ids = list(self.sequences)
                return httpx2.Response(
                    200, json={"esearchresult": {"count": str(len(ids)), "idlist": ids}}
                )
            case "esummary.fcgi":
                by_accession = {s["accessionversion"]: s for s in self.sequences.values()}
                known = self.sequences | by_accession
                found = {i: known[i] for i in query["id"].split(",") if i in known}
                return httpx2.Response(200, json={"result": {"uids": list(found), **found}})
            case _:
                return httpx2.Response(200, text=">NR_100000.1 Amanita muscaria\nACGT\nACGT\n\n")

    def sent_to(self, host: str) -> list[httpx2.QueryParams]:
        return [r.url.params for r in self.requests if r.url.host == host]


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> FakeWeb:
    fake = FakeWeb()
    transport = httpx2.MockTransport(fake)
    monkeypatch.setattr(server, "IndexFungorum", partial(IndexFungorum, transport=transport))
    monkeypatch.setattr(server, "GBIF", partial(GBIF, transport=transport))
    monkeypatch.setattr(server, "GloBI", partial(GloBI, transport=transport))
    monkeypatch.setattr(server, "MyCoPortal", partial(MyCoPortal, transport=transport))
    monkeypatch.setattr(server, "NCBI", partial(NCBI, transport=transport))
    monkeypatch.setattr(http, "RETRY_SECONDS", 0)
    monkeypatch.setattr(MyCoPortal, "seconds_between_requests", 0)
    monkeypatch.setattr(NCBI, "seconds_between_requests", 0)
    return fake


async def call(tool: str, **arguments: Any) -> CallToolResult:
    async with Client(server.mcp, raise_exceptions=True) as client:
        return await client.call_tool(tool, arguments)


async def data(tool: str, **arguments: Any) -> dict[str, Any]:
    result = await call(tool, **arguments)
    assert not result.is_error, result.content
    content: dict[str, Any] | None = result.structured_content
    assert content is not None
    # The text the model reads and the data an application reads are the same.
    assert json.loads(result.content[0].text) == content  # type: ignore[union-attr]
    return content


async def error(tool: str, **arguments: Any) -> str:
    result = await call(tool, **arguments)
    assert result.is_error
    return result.content[0].text  # type: ignore[union-attr]


async def resolve(name: str) -> dict[str, Any]:
    names: list[dict[str, Any]] = (await data("resolve_fungal_names", names=[name]))["names"]
    assert len(names) == 1
    assert names[0]["query"] == name
    return names[0]


async def test_every_tool_is_read_only_and_described() -> None:
    async with Client(server.mcp) as client:
        tools = (await client.list_tools()).tools
    assert {tool.name for tool in tools} == {
        "resolve_fungal_names",
        "get_fungal_name",
        "search_fungal_names",
        "get_hosts_and_associates",
        "search_fungal_specimens",
        "find_sequences",
        "get_sequence",
    }
    for tool in tools:
        assert tool.description
        assert tool.output_schema
        assert tool.annotations and tool.annotations.read_only_hint


async def test_requests_name_this_server(web: FakeWeb) -> None:
    await resolve("Boletus edulis")
    assert web.requests[0].headers["user-agent"].startswith("mycology-mcp/")


@pytest.mark.parametrize(
    ("query", "status", "matched", "current"),
    [
        ("Amanita muscaria", "current", 161267, 161267),
        ("  amanita   MUSCARIA ", "current", 161267, 161267),
        ("Amanita muscaria (L.) Lam.", "current", 161267, 161267),
        ("Amanita muscaria (L.) Lam. 1783", "current", 161267, 161267),
        ("Agaricus muscarius", "synonym", 375287, 161267),
        # The author decides which homonym is meant.
        ("Agaricus campestris Romell", "synonym", 665359, 213940),
        ("Agaricus campestris Scop. 1772", "no_current_name", 494583, None),
        # The rank decides too, when it is given.
        ("Amanita muscaria var. guessowii", "synonym", 486234, 161267),
        ("Amanita muscaria forma guessowii", "synonym", 374047, 161267),
        ("Amanita muscaria guessowii", "synonym", 374047, 161267),
        ("Boletus edulis f. edulis", "no_current_name", 426098, None),
    ],
)
async def test_resolves(
    web: FakeWeb, query: str, status: str, matched: int, current: int | None
) -> None:
    name = await resolve(query)
    assert name["status"] == status
    assert name["matched"]["id"] == matched
    assert (name["current"] or {}).get("id") == current
    assert not name["authors_differ"]
    assert not name["misspelling"]


async def test_prefers_the_homonym_in_use_and_lists_the_others(web: FakeWeb) -> None:
    name = await resolve("Agaricus campestris")
    assert name["matched"]["authors"] == "L."
    # Not the 2016 record, which is a typification and not a name.
    assert [(h["authors"], h["current_name"]) for h in name["homonyms"]] == [
        ("Scop.", None),
        ("Romell", "Omphalia campestris"),
    ]


async def test_does_not_choose_between_homonyms_with_different_current_names(web: FakeWeb) -> None:
    name = await resolve("Boletus dubius")
    assert name["status"] == "ambiguous"
    assert name["matched"] is None
    assert name["current"] is None
    assert [h["id"] for h in name["homonyms"]] == [1, 2]


async def test_says_when_the_cited_authors_differ(web: FakeWeb) -> None:
    name = await resolve("Amanita muscaria (L.:Fr.) Hook.")
    assert name["matched"]["id"] == 161267
    assert name["authors_differ"]


async def test_does_not_choose_a_homonym_when_the_cited_authors_differ(web: FakeWeb) -> None:
    name = await resolve("Agaricus campestris Scopoli")
    assert name["status"] == "ambiguous"
    assert len(name["homonyms"]) == 3


async def test_follows_a_misspelling_to_the_correct_name_and_on_to_the_current_one(
    web: FakeWeb,
) -> None:
    name = await resolve("Amanita abietinum")
    assert name["misspelling"]
    assert name["status"] == "synonym"
    assert name["matched"]["name"] == "Amanita abietum"
    assert name["current"]["name"] == "Amanita pantherina"


@pytest.mark.parametrize(
    ("query", "closest", "suggestion"),
    [
        ("Bolettus edulis", ("FUZZY", "Boletus edulis"), "Boletus edulis"),
        ("Amanita cf. muscaria", ("EXACT", "Amanita muscaria"), "Amanita muscaria"),
        # GBIF knows it, but it is not in Index Fungorum.
        ("Homo sapien", ("FUZZY", "Homo sapiens"), None),
        ("Homo sapiens", ("EXACT", "Homo sapiens"), None),
        ("Amanita zzzz", ("HIGHERRANK", "Amanita"), None),
        ("Notafungus fakeus", ("NONE", ""), None),
        ("%", ("NONE", ""), None),
    ],
)
async def test_suggests_but_does_not_assume_a_similar_name(
    web: FakeWeb, query: str, closest: tuple[str, str], suggestion: str | None
) -> None:
    web.closest[query] = closest
    name = await resolve(query)
    assert name["status"] == "not_found"
    assert name["matched"] is None
    assert name["suggestion"] == suggestion


async def test_answers_without_a_suggestion_when_gbif_fails(web: FakeWeb) -> None:
    web.gbif_failure = httpx2.Response(503)
    name = await resolve("Bolettus edulis")
    assert name["status"] == "not_found"
    assert name["suggestion"] is None


async def test_keeps_a_list_in_order(web: FakeWeb) -> None:
    names = ["Boletus edulis", "Nothing here", "Agaricus muscarius", "Boletus edulis"] * 10
    answer = await data("resolve_fungal_names", names=names)
    assert [name["query"] for name in answer["names"]] == names


@pytest.mark.parametrize("names", [[], [""], ["Amanita"] * 51])
async def test_rejects_a_list_that_is_empty_or_too_long(web: FakeWeb, names: list[str]) -> None:
    await error("resolve_fungal_names", names=names)
    assert not web.requests


async def test_get_name(web: FakeWeb) -> None:
    name = await data("get_fungal_name", name_id=161267)
    assert name["published_in"] == "Encycl. Méth. Bot. (Paris) 1(1): 111 (1783)"
    assert name["basionym"]["name"] == "Agaricus muscarius"
    assert name["current"]["id"] == 161267
    assert [s["id"] for s in name["synonyms"]] == [375287, 374047, 486234, 3]
    assert name["url"] == "https://www.indexfungorum.org/names/NamesRecord.asp?RecordID=161267"


async def test_get_name_that_is_out_of_use(web: FakeWeb) -> None:
    name = await data("get_fungal_name", name_id=375287)
    assert name["published_in"] == "Sp. pl. 2: 1172 (1753)"
    assert name["publication_url"] == "https://www.biodiversitylibrary.org/page/359193"
    assert (name["host"], name["location"]) == ("in meadows", "Europe")
    assert name["basionym"] is None
    assert name["current"]["name"] == "Amanita muscaria"
    # The current name's family, not that of the genus it was first put in.
    assert name["classification"]["family"] == "Amanitaceae"
    assert name["classification"]["class"] == "Agaricomycetes"


async def test_get_name_without_a_current_name(web: FakeWeb) -> None:
    name = await data("get_fungal_name", name_id=426098)
    assert name["current"] is None
    assert name["classification"] is None
    assert name["synonyms"] == []


async def test_get_name_that_does_not_exist(web: FakeWeb) -> None:
    assert "no name with ID 9" in await error("get_fungal_name", name_id=9)


async def test_search_says_when_there_are_more(web: FakeWeb) -> None:
    answer = await data("search_fungal_names", text="Amanita", limit=2)
    assert [name["id"] for name in answer["names"]] == [161267, 374047]
    assert answer["more"]
    answer = await data("search_fungal_names", text="Amanita")
    assert len(answer["names"]) == 7
    assert not answer["more"]


@pytest.mark.parametrize(
    ("search_by", "operation"),
    [("name", "NameSearch"), ("epithet", "EpithetSearch"), ("author", "AuthorSearch")],
)
async def test_search_by(web: FakeWeb, search_by: str, operation: str) -> None:
    await data("search_fungal_names", text="x", search_by=search_by, anywhere=True)
    assert web.requests[0].url.path.endswith(f"/{operation}")
    assert web.requests[0].url.params["AnywhereInText"] == "true"


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (httpx2.ReadTimeout("slow"), "Index Fungorum took too long"),
        (httpx2.ConnectError("down"), "Could not reach Index Fungorum"),
        (httpx2.Response(429), "Index Fungorum is limiting requests"),
        (httpx2.Response(500), "Index Fungorum refused the request (500)"),
        (httpx2.Response(200, text="<html><p>Checking your browser"), "cannot read"),
    ],
)
async def test_explains_failures(
    web: FakeWeb, failure: httpx2.Response | Exception, message: str
) -> None:
    web.failure = failure
    assert message in await error("resolve_fungal_names", names=["Amanita", "Boletus"])
    assert message in await error("search_fungal_names", text="Amanita")


async def test_retries_once_when_asked_to_slow_down(web: FakeWeb) -> None:
    web.refusals = 1
    assert (await resolve("Boletus edulis"))["status"] == "current"
    web.refusals = 2
    assert "limiting requests" in await error("resolve_fungal_names", names=["Boletus edulis"])


HOSTS = "api.globalbioticinteractions.org"


async def test_hosts_are_searched_under_every_name_but_later_homonyms(web: FakeWeb) -> None:
    answer = await data("get_hosts_and_associates", name="Agaricus muscarius")
    assert answer["fungus"]["name"] == "Amanita muscaria"
    assert answer["searched_names"] == [
        "Amanita muscaria",
        "Agaricus muscarius",
        "Amanita muscaria f. guessowii",
        "Amanita muscaria var. guessowii",
    ]
    (query,) = web.sent_to(HOSTS)
    assert query.get_list("sourceTaxon") == answer["searched_names"]
    assert query["exactNameMatchOnly"] == "true"


async def test_hosts_of_a_genus_cover_its_species(web: FakeWeb) -> None:
    answer = await data("get_hosts_and_associates", name="Amanita")
    assert answer["searched_names"] == ["Amanita", "Venenarius"]
    assert web.sent_to(HOSTS)[0]["exactNameMatchOnly"] == "false"


async def test_hosts_of_a_special_form_are_searched_as_others_spell_it(web: FakeWeb) -> None:
    answer = await data("get_hosts_and_associates", name="Fusarium oxysporum f. sp. cubense")
    assert answer["searched_names"] == [
        "Fusarium oxysporum f.sp. cubense",
        "Fusarium oxysporum f. sp. cubense",
    ]


async def test_hosts_keep_kinds_of_evidence_apart(web: FakeWeb) -> None:
    link = "https://mycoportal.org/occid=1"
    web.interactions = [
        interaction("hasEctomycorrhizalHost", "Betula pendula", citation="A"),
        interaction("hasHost", "Betula pendula", dataset="g/mycoportal", citation=link),
        interaction("hasHost", "Betula pendula", dataset="fkeck/gpt_interactions", citation="B"),
        interaction("hasEctomycorrhizalHost", "Clavilithes", "Animalia | Mollusca"),
        interaction("eatenBy", "Sciurus", "Animalia"),
        interaction("interactsWith", "Pinus", dataset="fkeck/gpt_interactions"),
        interaction("symbiontOf", "Moss", dataset="globalbioticinteractions/globalfungi"),
        interaction("hasHost", "no name"),
    ]
    answer = await data("get_hosts_and_associates", name="Amanita muscaria")

    birch, snail = answer["lives_on"]["organisms"]
    assert birch["name"] == "Betula pendula"
    assert birch["kind"] == "plant"
    assert birch["reports"] == 3
    assert birch["relationships"] == ["has host", "has ectomycorrhizal host"]
    assert not birch["machine_read"]
    # What people reported comes before what software read.
    assert birch["references"] == [
        {"citation": "A", "url": None},
        {"citation": None, "url": link},
    ]
    assert (snail["name"], snail["kind"]) == ("Clavilithes", "animal")

    assert [o["name"] for o in answer["lives_on_it"]["organisms"]] == ["Sciurus"]
    (pine,) = answer["associated_with"]["organisms"]
    assert pine["machine_read"]
    assert answer["same_sample"] == {"total": 1, "names": ["Moss"]}
    assert not answer["partial"]


async def test_hosts_limit_lists_the_most_reported(web: FakeWeb) -> None:
    web.interactions = [interaction("hasHost", name) for name in ("A", "B", "B", "C")]
    answer = await data("get_hosts_and_associates", name="Amanita muscaria", limit=1)
    assert answer["lives_on"]["total"] == 3
    assert [o["name"] for o in answer["lives_on"]["organisms"]] == ["B"]


async def test_specimens_leave_out_sightings_and_homonyms(web: FakeWeb) -> None:
    answer = await data("search_fungal_specimens", name="Amanita muscaria")
    assert answer["searched_names"] == ["Amanita muscaria", "Agaricus muscarius"]
    assert answer["total"] == 4
    assert answer["sightings_left_out"] == 1
    assert [(c["name"], c["specimens"]) for c in answer["collections"]] == [
        ("New York Botanical Garden", 3),
        ("Kew Fungarium", 1),
    ]
    assert [s["url"].split("=")[1] for s in answer["specimens"]] == ["10", "11", "12", "13"]


async def test_specimens_pages_join_up(web: FakeWeb) -> None:
    pages = [
        await data("search_fungal_specimens", name="Amanita muscaria", page=page, per_page=1)
        for page in range(1, 6)
    ]
    assert [[s["url"].split("=")[1] for s in page["specimens"]] for page in pages] == [
        ["10"],
        ["11"],
        ["12"],
        ["13"],
        [],
    ]


async def test_specimens_by_country_and_collection(web: FakeWeb) -> None:
    # Labels say both "USA" and "United States".
    answer = await data("search_fungal_specimens", name="Amanita muscaria", country="usa")
    assert [s["country"] for s in answer["specimens"]] == ["USA", "United States"]
    answer = await data("search_fungal_specimens", name="Amanita muscaria", collection_id=2)
    assert [s["collection"] for s in answer["specimens"]] == ["Kew Fungarium"]


async def test_find_sequences(web: FakeWeb) -> None:
    answer = await data("find_sequences", name="Agaricus muscarius", types_only=True, page=2)
    assert answer["total"] == 1
    (found,) = answer["sequences"]
    assert found["voucher"] == "K 1"
    assert found["type_material"] == "type material of Amanita muscaria"
    search = web.sent_to("eutils.ncbi.nlm.nih.gov")[0]
    assert '("Amanita muscaria"[Organism] OR "Agaricus muscarius"[Organism])' in search["term"]
    assert '"ITS region"[Title]' in search["term"]
    assert '"sequence from type"[Filter]' in search["term"]
    assert search["retstart"] == "10"


async def test_find_sequences_when_there_are_none(web: FakeWeb) -> None:
    web.sequences = {}
    answer = await data("find_sequences", name="Amanita muscaria", gene="any")
    assert (answer["total"], answer["sequences"]) == (0, [])


async def test_get_sequence(web: FakeWeb) -> None:
    assert (await data("get_sequence", accession="NR_100000.1"))["sequence"] == "ACGTACGT"


async def test_get_sequence_explains_what_it_cannot_give(web: FakeWeb) -> None:
    assert "no sequence ZZ999999" in await error("get_sequence", accession="ZZ999999")
    web.sequences = {"1": SEQUENCE | {"slen": 3_000_000}}
    message = await error("get_sequence", accession="NR_100000.1")
    assert "3,000,000 bases" in message
    assert "https://www.ncbi.nlm.nih.gov/nuccore/NR_100000.1" in message
    await error("get_sequence", accession="1,2,3")


@pytest.mark.parametrize(
    "tool", ["get_hosts_and_associates", "search_fungal_specimens", "find_sequences"]
)
async def test_other_sources_are_not_asked_about_an_unclear_name(web: FakeWeb, tool: str) -> None:
    web.closest["Bolettus edulis"] = ("FUZZY", "Boletus edulis")
    assert "Did you mean 'Boletus edulis'?" in await error(tool, name="Bolettus edulis")
    assert "Boletus dubius A. Smith; Boletus dubius B. Jones" in await error(
        tool, name="Boletus dubius"
    )
    assert {r.url.host for r in web.requests} == {"www.indexfungorum.org", "api.gbif.org"}
