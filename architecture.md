# Architecture

`confluence-to-markdown` is one Python package (`src/confluence_to_markdown/`)
organised in layers. The CLI parses options and picks an **engine**. A shared
core discovers, filters and places pages, then hands each one to that engine.
Engines are the only part that knows about an export format. Adding a format
means adding an engine; the CLI and the hierarchy code do not change.

## Modules and dependencies

This layered flowchart shows each module and its dependencies. Arrows point
from a caller to what it uses. Dependencies only point down the layers, so the
core and engines know nothing about the CLI.

```mermaid
flowchart TB
    User(["User / scripts"])

    subgraph CLI["cli/ — command-line interface"]
        Dispatch["__init__.py<br/>dispatch; URL → export"]
        Export["export.py<br/>default command"]
        List["listing.py<br/>list"]
        Fetch["fetch.py<br/>fetch --as ENGINE"]
        ConvertCmd["convert.py<br/>convert DOCS_DIR"]
        Options["options.py<br/>shared flags, auth, TLS,<br/>selection header"]
    end

    subgraph Core["Shared core (format-agnostic)"]
        Selection["selection/<br/>plan · filters · hierarchy · filenames"]
        Exporting["exporting.py<br/>per-page loop and summary"]
        Reporting["reporting.py<br/>text / JSON Lines / manifest"]
        Models["models.py · errors.py"]
    end

    subgraph Engines["engines/ — one page → one file"]
        Registry["base.py<br/>PageExporter protocol + registry"]
        MarkdownEng["markdown.py<br/>native Markdown"]
        WordEng["word.py<br/>Word export (.doc)"]
        WordMd["word_markdown.py<br/>Word → Markdown"]
    end

    subgraph Convert["convert/ — offline, no Confluence"]
        Document["document.py · walk.py"]
        MHTML["mhtml.py · assets.py<br/>unpack, extract images"]
        Backends["backends.py<br/>markitdown | pandoc"]
    end

    subgraph Confluence["confluence/ — HTTP"]
        Client["client.py · urls.py · auth.py"]
    end

    User --> Dispatch
    Dispatch --> Export & List & Fetch & ConvertCmd
    Export & List & Fetch --> Options
    Options --> Selection
    Options --> Client
    Export & Fetch --> Exporting
    Export -- "default" --> MarkdownEng
    Export -- "--with-images" --> WordMd
    Fetch -- "--as NAME" --> Registry
    Registry --> MarkdownEng & WordEng
    WordMd --> WordEng
    WordMd --> Document
    ConvertCmd --> Document
    Document --> MHTML --> Backends
    Selection --> Client
    Exporting --> Reporting
    List --> Reporting
    ConvertCmd --> Reporting

    API[("Confluence Cloud<br/>v2 API · /wiki/exportword")]
    Client --> API
    MarkdownEng & WordEng --> API
```

`models.py` and `errors.py` are used by every layer; their arrows are left out
for clarity.

## The engine contract

Every engine implements a single method. `WordToMarkdownEngine` is a
*composite*: it uses `WordEngine` to download the Word file, then the offline
`convert` package to turn it into Markdown with images. For that reason
`export --with-images` produces the same `.md` paths as the default engine.

```mermaid
classDiagram
    class PageExporter {
        <<protocol>>
        download(placed, root, overwrite) DownloadResult
    }
    class MarkdownEngine {
        GET /wiki/api/v2/pages/id?body-format=markdown
    }
    class WordEngine {
        GET /wiki/exportword?pageId=id
    }
    class WordToMarkdownEngine {
        docs_root
        backend
    }
    PageExporter <|.. MarkdownEngine
    PageExporter <|.. WordEngine
    PageExporter <|.. WordToMarkdownEngine
    WordToMarkdownEngine o-- WordEngine : downloads with
    WordToMarkdownEngine ..> convert_file : converts with
```

Registered engines (`markdown`, `word`) are the formats that `fetch --as` can
write. To add one:

1. Write a class with
   `download(placed, root, *, overwrite) -> DownloadResult` that writes to
   `placed.target(root, ".ext")`.
2. Call `register_engine("name", factory)` in `engines/__init__.py`. The factory
   receives `(site_url, session)`.

## Responsibilities and boundaries

- **`cli/`**: handles arguments, help and exit codes only. `options.py` holds
  the flags that commands share (selection, reporting, TLS) and builds the
  authenticated session and the `Selection`.
- **`selection/`**:
  - `plan.select()` discovers the root's descendants.
  - `filters` applies include, exclude and ignore-file terms. Excluding a page
    prunes its subtree; an unselected page keeps its descendants.
  - `hierarchy` assigns each page a relative, collision-free path.
  - All paths are relative, so `list` can print them and `fetch -` can reuse
    them.
- **`exporting.py`**: runs the per-page loop shared by `export` and `fetch`,
  and turns the results into a summary and an exit code.
- **`engines/`**: fetches and writes a single page. An engine never discovers
  or filters pages.
- **`convert/`**: does not depend on Confluence. It unpacks Confluence's MHTML
  "Word" files, extracts embedded images to `<name>.assets/`, and converts the
  HTML to Markdown through a swappable backend.
- **`confluence/`**: provides the HTTP client, URL parsing and credentials.
  Authentication failures stop the run; other per-page failures are reported
  and the run continues.
