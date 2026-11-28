# Architecture

The tools are separate commands with a shared Confluence discovery and
selection flow. A component-and-data-flow diagram shows the replaceable
per-page exporters and conversion backends, as well as which parts both paths
reuse. Arrows show invocation or data flow, not network direction.

```mermaid
flowchart LR
    User["User / scripts"]
    Orchestrator["scripts/export-to-markdown.sh<br/>--export-format word | native"]
    User --> Orchestrator
    User --> WordCLI
    User --> NativeCLI
    User --> ConvertCLI

    subgraph Export["confluence_word_export"]
        WordCLI["confluence-word-export"]
        NativeCLI["confluence-markdown-export<br/>(beta)"]
        Shared["Shared CLI flow<br/>auth and TLS; discovery; filters;<br/>hierarchy; reporting"]
        WordExporter["Word downloader<br/>downloader.py"]
        NativeExporter["Native Markdown downloader<br/>markdown_downloader.py"]
        WordCLI --> Shared
        NativeCLI --> Shared
        Shared --> WordExporter
        Shared --> NativeExporter
    end

    Orchestrator -->|word, default| WordCLI
    Orchestrator -->|word, after download| ConvertCLI
    Orchestrator -->|native| NativeCLI

    API["Confluence Cloud<br/>v2 discovery API"]
    WordEndpoint["Confluence Word export"]
    MarkdownEndpoint["Confluence v2 page API<br/>body-format=markdown"]
    Shared --> API
    WordExporter --> WordEndpoint
    NativeExporter --> MarkdownEndpoint

    Docs[("Word export tree<br/>.doc")]
    WordExporter --> Docs

    subgraph Conversion["word_to_markdown"]
        ConvertCLI["word-to-markdown"]
        Walk["walk.py<br/>discover and map files"]
        Convert["convert.py<br/>choose input handling"]
        MHTML["mhtml.py + assets.py<br/>unpack and extract images"]
        Backend["backends.py<br/>markitdown | pandoc"]
        ConvertCLI --> Walk --> Convert
        Convert -->|MHTML| MHTML --> Backend
        Convert -->|other supported input| Backend
    end
    Docs --> ConvertCLI
    Assets[("Image assets")]
    MHTML --> Assets
    WordMarkdown[("Markdown tree<br/>Word conversion")]
    NativeMarkdown[("Markdown tree<br/>native output")]
    Backend --> WordMarkdown
    NativeExporter --> NativeMarkdown
```

## Responsibilities and boundaries

- **Orchestrator:** selects one route. Word mode downloads then converts;
  native mode writes Markdown directly. Each CLI also works independently.
- **Shared export flow:** `confluence_api.py` discovers pages and folders;
  `filters.py` selects pages and prunes exclusions; `hierarchy.py` places
  them. `cli.py` handles authentication, options, reporting, and the export
  loop, passing each selected page to the chosen downloader.
- **Per-page downloaders:** `downloader.py` fetches Word exports;
  `markdown_downloader.py` fetches and validates native Markdown and adds the
  page-title heading. Both return the same result model to the shared loop.
- **Conversion:** `word_to_markdown` is independent of Confluence discovery.
  For MHTML exports it extracts embedded images and rewrites references before
  conversion. `backends.py` selects markitdown or pandoc.
- **Output:** each page is a file and a page or folder with descendants also
  has a directory. Native export does not reconstruct images omitted by
  Confluence. Naming differs between exporters; see the README for comparison
  guidance.
