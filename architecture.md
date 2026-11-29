# Architecture

`confluence-to-markdown` turns a Confluence page or folder and everything
beneath it into a local tree of Markdown files. This document explains how a
run works and why it is built this way. It is for anyone changing the code.

## A run is a pipeline

Every run moves through the same stages. Only one stage, exporting each page,
depends on the output format, and that stage is handled by an **engine**.

```mermaid
flowchart LR
    URL(["Page or folder URL"])
    Resolve["1. Resolve<br/>parse URL,<br/>auth + TLS session"]
    Discover["2. Discover<br/>root and all<br/>descendants (v2 API)"]
    Select["3. Select<br/>include / exclude /<br/>ignore-file terms"]
    Place["4. Place<br/>relative, collision-free<br/>path for every page"]
    Engine{{"5. Export each page<br/>with an engine"}}
    Report["6. Report<br/>text · JSON Lines ·<br/>manifest · exit code"]
    Tree[("Markdown tree")]

    URL --> Resolve --> Discover --> Select --> Place --> Engine --> Report
    Engine --> Tree
```

The subcommands run different parts of this pipeline:

| Command | Stages | Notes |
| --- | --- | --- |
| `export URL` (or just `URL`) | 1 → 6 | Uses the `markdown` engine, or the Word → Markdown engine with `--with-images`. |
| `list URL` | 1 → 4, then 6 | Prints each page's planned path. Nothing is downloaded. |
| `fetch URL --as ENGINE` | 1 → 6 | Writes the engine's raw format and does no post-processing. |
| `fetch -` | 5 → 6 | Reads the output of stage 4 from `list --format json` on stdin. |
| `convert DOCS_DIR` | Offline | Runs only the Word → Markdown converter used inside the `--with-images` engine. |

## Key design decisions

**1. The core does not know about formats; engines are pluggable.**
Discovery, selection, placement, the per-page loop and reporting are written
once, without reference to any format. Supporting a new format means adding
one engine. Before this refactor, downloading was tangled up with walking the
hierarchy, so a second format meant a second copy of the tool.

**2. Native Markdown is the default; Word is the route to images.**
Confluence's native Markdown (`/wiki/api/v2/pages/{id}?body-format=markdown`)
is about twice as fast but leaves out images. The Word export
(`/wiki/exportword?pageId=`) carries the images. It is not a real Word file:
it is an MHTML container holding HTML plus the images, which `convert/` unpacks
locally. Neither endpoint is guaranteed by an official API, so engines treat
any unexpected response as a failure for that page.

**3. Paths are planned before anything is downloaded, and they are relative.**
Placement depends only on page IDs, parent IDs and titles, never on what a
server returns. This has three consequences:

- every engine writes the same paths and differs only in file extension;
- `list` can show the exact output tree, and `fetch -` can reuse it;
- "skip if it already exists" is checked before any network request.

**4. `--with-images` is a composite engine, not a second pipeline.**
`WordToMarkdownEngine` downloads the Word export into a temporary folder (or
`--keep-docs DIR`), converts it, and returns an ordinary result. To the core it
looks like any other engine, so filtering, reporting and skipping behave the
same.

**5. A simple default; composable pieces underneath.**
Most users only need `confluence-to-markdown URL`. Power users get the stages
as subcommands that communicate through JSON Lines. Each line is an object with
a `type` field, and the field names are a public contract. The CLI layer is
thin: it parses arguments and wires the stages together.

## The engine contract

```python
class PageExporter(Protocol):
    def download(
        self, placed: PlacedPage, root: Path, *, overwrite: bool
    ) -> DownloadResult: ...
```

An engine writes one page to `placed.target(root, ".ext")` and returns a
`DownloadResult` with a status of `DOWNLOADED`, `SKIPPED` or `FAILED`. An
engine never discovers, filters or reports pages.

```mermaid
classDiagram
    class PageExporter {
        <<protocol>>
        download(placed, root, overwrite) DownloadResult
    }
    PageExporter <|.. MarkdownEngine : registered as markdown
    PageExporter <|.. WordEngine : registered as word
    PageExporter <|.. WordToMarkdownEngine : used by --with-images
    WordToMarkdownEngine o-- WordEngine : downloads with
    WordToMarkdownEngine ..> convert : converts with
```

To add an engine:

1. Write a class that implements `download`.
2. Call `register_engine("name", factory)` in `engines/__init__.py`. The factory
   receives `(site_url, session)`.
3. `fetch --as name` now works; no other code changes.

To add an HTML-to-Markdown backend, subclass `Backend` in `convert/backends.py`
and add it to `get_backend`.

## Failures and safety

| Situation | Behaviour |
| --- | --- |
| Bad arguments or configuration | Stop before any network call. Exit code 2. |
| Missing credentials, HTTP 401 or 403 | Stop the whole run, because every later page would fail the same way. Exit code 3. |
| Root page or folder not found | Stop the run. Exit code 4. |
| One page fails (HTTP error, bad body, conversion error) | Report it as `FAILED` and carry on. Exit code 1 at the end. |
| Output file already exists | `SKIPPED` without a network request, unless `--overwrite` is given. |

Safety guarantees:

- Files are written to a temporary file and then renamed into place, so an
  interrupted run never leaves a half-written page. If the write fails, an
  existing file survives `--overwrite`.
- Paths read by `fetch -` are untrusted input: absolute paths and `..` are
  rejected.
- The email comes from an environment variable; the token from an environment
  variable, a user-owned file, a user-supplied command (run without a shell),
  or a hidden prompt. They are sent as HTTP Basic auth and are never logged;
  the tool never writes them. They are bound to the site's
  origin (scheme, host, port): the session withholds them from any other origin,
  including after redirects, and ignores `.netrc`. Server-supplied links that
  leave the site are refused. Child processes get an environment without them.
- TLS verification is on by default and uses the OS trust store, which works
  behind corporate proxies.

## Module map

```text
src/confluence_to_markdown/
├── cli/          argument parsing, subcommands, shared options (thin)
├── exporting.py  per-page loop and summary, shared by export and fetch
├── reporting.py  text / JSON Lines / manifest output
├── engines/      PageExporter protocol, registry, markdown, word, word_markdown
├── selection/    discover → filter → place (plan, filters, hierarchy, filenames)
├── convert/      offline Word(MHTML)/HTML → Markdown, image extraction, backends
├── confluence/   HTTP client, URL parsing, credentials
└── models.py, errors.py   shared data types and exit-code errors
```

Dependency rule: modules may depend on modules lower in this list, never
higher. `cli/` sits at the top and depends on everything. `exporting.py` uses
only the `PageExporter` protocol, not any concrete engine. `convert/` does not
depend on Confluence at all. `models.py` and `errors.py` are shared by every
module.

## Known limits

- Native Markdown has no images. Use `--with-images`, which is about twice as
  slow.
- Confluence attachments, blog posts and whiteboards are not exported. Folders
  become directories only.
- Both export endpoints are what Confluence's own UI uses rather than a
  documented API, so their behaviour may change without notice.
