# Mycology MCP Server

An MCP server that lets AI assistants look up fungi: what each is called now, what it lives on, and its specimens and DNA sequences.

[![Tests](https://github.com/cvsouth/mycology-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/cvsouth/mycology-mcp/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

Fungi are renamed often, and the same species is filed under different names in different databases. Ask for shiitake specimens as *Lentinus edodes*, and this server finds that it is now *Lentinula edodes*, searches under both and its other old names, and says which it used.

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). Add this to your MCP client's config:

```json
{
  "mcpServers": {
    "mycology": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/cvsouth/mycology-mcp", "mycology-mcp"]
    }
  }
}
```

Or, with Claude Code:

```bash
claude mcp add mycology -- uvx --from git+https://github.com/cvsouth/mycology-mcp mycology-mcp
```

No API key is needed.

## Tools

| Tool | What it does | Source |
|------|-------------|--------|
| `resolve_fungal_names` | Finds the current name for up to 50 names at once, old or new | Index Fungorum |
| `get_fungal_name` | Gets a name's publication, status and basionym, with its classification and all synonyms | Index Fungorum |
| `search_fungal_names` | Lists names by how they start, by epithet or by author | Index Fungorum |
| `get_hosts_and_associates` | Finds what a fungus lives on or with, what lives on it, and what it is found beside | GloBI |
| `search_fungal_specimens` | Finds preserved specimens, and which herbaria hold them | MyCoPortal |
| `find_sequences` | Finds DNA sequences by gene, with an option for type specimens only | GenBank, RefSeq |
| `get_sequence` | Gets the bases of one sequence, up to 20,000 | GenBank, RefSeq |

Every tool only reads. Each describes its arguments to the client, and returns both text and structured data.

### Names

Every tool that takes a name handles these, and `resolve_fungal_names` reports them:

- **Homonyms.** When several authors published the same name, it picks the one in use and lists the others. Add the author to choose: `Agaricus campestris Romell`. If it can't tell which is meant, it says so.
- **Known misspellings**, which it corrects and marks.
- **Other misspellings**, for which it suggests a similar name but does not assume it. GBIF makes the suggestion, and it is given only if Index Fungorum has it too.
- **Varieties and forms written without their rank**, as iNaturalist does: `Amanita muscaria guessowii`.

The other sources are searched under all of a fungus's names, except those that another fungus had first.

### Hosts and associates

GloBI gathers its reports from hundreds of datasets, which differ a great deal in what they know. The results keep them apart:

- **What the fungus lives on**, and **what lives on it**, each with the reports behind it
- **What it was recorded with**, where no one said how the two are related. Often a tree near a mushroom
- **What shared a DNA sample** with it. This is not evidence of a relationship, though the dataset calls it symbiosis: it has mosses as symbionts of *Boletus edulis*

Associates known only from text read by software are marked. So is the kind of organism each was taken for, which shows up GloBI's misread names, such as a sea snail with mycorrhizas.

## Limits

- Only scientific names are known, not common ones. The [iNaturalist MCP server](https://github.com/cvsouth/inaturalist-mcp) can find a scientific name from a common one, and has the sightings that this server leaves out.
- A current name is Index Fungorum's opinion. Other authorities may differ.
- Sequences are named by whoever submitted them, and some are misidentified. Those from type specimens are the most reliable.
- Most of MyCoPortal's collections are in North America.
- Requests are spaced out to suit each source. Specimens are the slowest: a fungus with many old names can take ten seconds or more.
- Nothing here says whether a fungus is safe to eat.

## Sources

- [Index Fungorum](https://www.indexfungorum.org)
- [Global Biotic Interactions](https://www.globalbioticinteractions.org) (GloBI)
- [MyCoPortal](https://www.mycoportal.org)
- [GenBank and RefSeq](https://www.ncbi.nlm.nih.gov/nuccore/), from NCBI
- [GBIF](https://www.gbif.org), only for suggested spellings

Please credit the source when you use its data, and the dataset or collection behind each GloBI report and specimen. Check their terms before you republish any.

## Development

```bash
git clone https://github.com/cvsouth/mycology-mcp.git
cd mycology-mcp
uv run pytest           # offline tests
uv run pytest -m live   # calls the real APIs
```

## License

MIT
