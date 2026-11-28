# Confluence to Markdown

Turns a Confluence page hierarchy into a local tree of Markdown so that AI tools and people can read it offline.

## Language

### Pages

**Title**:
A page's name in Confluence; the only thing title filters match against.
_Avoid_: Name, file name

**Root page**:
The Confluence page (or folder) whose URL the user supplies; the top of the hierarchy being exported.

**Descendant**:
Any page beneath the root page, at any depth.
_Avoid_: Child (unless meaning a direct child), sub-page

**Selected page**:
A page that will be exported: a descendant (or the root page, with `--include-root`) that passes the title filters and has no excluded ancestor.
_Avoid_: Included page, eligible page

**Folder**:
A Confluence folder in the page hierarchy. It has no content of its own; it only becomes a directory, is shown by `list`, and is not counted as a page.

### Filtering

**Include term**:
A title substring; when any are given, only pages whose titles contain at least one are selected.

**Exclude term**:
A title substring that excludes any page whose title contains it, overriding include terms.
_Avoid_: Ignore term

**Ignore file**:
A persistent list of exclude terms, one per line (`.confluence-to-markdown-ignore` by default).

**Excluded**:
Removed by an exclude term, together with its whole subtree.
_Avoid_: Filtered out, ignored

**Unselected**:
Not matched by any include term; the page itself is not exported, but its selected descendants still are, in their proper place.
_Avoid_: Excluded

### Engines and outputs

**Engine**:
The interchangeable part that fetches one selected page and writes it as one file. `markdown` (native) and `word` are registered engines; `--with-images` uses a composite engine that downloads via `word` and converts to Markdown.
_Avoid_: Downloader, exporter, mode

**Native Markdown**:
Confluence's own Markdown representation of a page. The default; fast, but Confluence omits images.

**Word export**:
The file Confluence produces when one page is exported to Word; in practice an MHTML `.doc` that carries the page's images.
_Avoid_: Word document, Word file, exported document

**Markdown tree**:
The folder tree of Markdown files the tool produces, mirroring the page hierarchy.

**Mirrored hierarchy**:
The shape shared by every output tree, which follows the Confluence page hierarchy whether or not each page in it was exported.

**Embedded image**:
An image carried inside a Word export and written to a `<page>.assets/` folder alongside its Markdown with `--with-images`. Confluence attachments are not exported.
_Avoid_: Asset, attachment

**Skipped**:
Left untouched because its output already exists; never a filtering outcome.

### Process

**Run**:
One invocation of `confluence-to-markdown`.
_Avoid_: Export (as a noun), job

**Subcommand**:
One of the composable steps (`list`, `fetch`, `convert`) exposed for power users; `export` is the default and may be omitted.
