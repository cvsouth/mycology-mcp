# Mycology MCP Server

An MCP server that gives AI assistants reliable fungal names: what a fungus is called now, every name it has had, and where each was published.

[![Tests](https://github.com/cvsouth/mycology-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/cvsouth/mycology-mcp/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

Fungi are renamed often, and the same species can be filed under different names in different databases. Ask about *Lentinus edodes*, *Cordyceps sinensis* or *Candida auris*, and this server answers with *Lentinula edodes*, *Ophiocordyceps sinensis* and *Candidozyma auris*.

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

| Tool | What it does |
|------|-------------|
| `resolve_fungal_names` | Finds the current name for up to 50 names at once, old or new |
| `get_fungal_name` | Gets a name's publication, status and basionym, with its classification and all synonyms |
| `search_fungal_names` | Lists names by how they start, by epithet or by author |

Every tool only reads. Each describes its arguments to the client, and returns both text and structured data.

`resolve_fungal_names` also handles:

- **Homonyms.** When several authors published the same name, it picks the one in use and lists the others. Add the author to choose: `Agaricus campestris Romell`. If it can't tell which is meant, it says so.
- **Known misspellings**, which it corrects and marks.
- **Other misspellings**, for which it suggests a similar name but does not assume it.
- **Varieties and forms written without their rank**, as iNaturalist does: `Amanita muscaria guessowii`.

## Limits

- Only scientific names are known, not common ones. The [iNaturalist MCP server](https://github.com/cvsouth/inaturalist-mcp) can find a scientific name from a common one.
- A current name is Index Fungorum's opinion. Other authorities may differ.
- Nothing here says whether a fungus is safe to eat.
- Each source is sent at most four requests at a time.

## Sources

- [Index Fungorum](https://www.indexfungorum.org) for all names and publications
- [GBIF](https://www.gbif.org), only to suggest a name when one is not found

Please credit Index Fungorum when you use its data, and check its terms before you republish any.

## Development

```bash
git clone https://github.com/cvsouth/mycology-mcp.git
cd mycology-mcp
uv run pytest           # offline tests
uv run pytest -m live   # calls the real APIs
```

## License

MIT
