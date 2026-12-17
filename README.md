# Confluence to Markdown

[![CI](https://github.com/rowlando/confluence-to-markdown/actions/workflows/ci.yml/badge.svg)](https://github.com/rowlando/confluence-to-markdown/actions/workflows/ci.yml)

Download a Confluence page, or a whole folder or page hierarchy, as a local tree
of Markdown files:

```bash
confluence-to-markdown "https://your-site.atlassian.net/wiki/spaces/KEY/pages/12345/Title"
```

That is the whole tool for most people. Images, filtering, and the power-user
subcommands are covered below. If you work with an AI coding agent, there is an
optional [agent skill](#agent-skill-optional) that lets it run exports for you.

## Why this exists

This is a small stopgap tool, not a production system. It exists because
useful reference material tends to be scattered across Confluence, SharePoint,
and GitHub, while the AI tools people actually work in day to day (GitHub
Copilot, Claude Code, ChatGPT Enterprise, MS 365 Copilot) generally work best
with plain Markdown, not a wiki's native rendering. Until those tools and
content sources are better streamlined and natively connected, this tool
bridges the gap by turning a Confluence page hierarchy into a local Markdown
tree.

Some possible use cases:

- Giving GitHub Copilot or Claude Code local, `@workspace`-searchable
  Markdown context for a Confluence space (e.g. architecture principles,
  security guardrails) instead of copy-pasting page content into chats.
- Uploading a Markdown export into a ChatGPT Enterprise project/knowledge
  base, which handles Markdown far better than scraped HTML.
- Keeping an offline, greppable, diffable snapshot of a Confluence space
  for use in a git repo, without a live Confluence connection.

These are examples, not requirements the tool enforces — it just produces
plain Markdown files and lets you decide what to do with them.

## Quickstart

```bash
# 1. Install (no clone needed; uv fetches a suitable Python for you)
uv tool install git+https://github.com/rowlando/confluence-to-markdown@v0.3.0

# 2. Tell it your email (create a token first: see "Credentials" below)
export CONFLUENCE_EMAIL="you@example.com"      # PowerShell: $env:CONFLUENCE_EMAIL = "you@example.com"
                                               # cmd.exe:    set CONFLUENCE_EMAIL=you@example.com

# 3. Export a page (or folder) and everything beneath it
confluence-to-markdown "https://your-site.atlassian.net/wiki/spaces/KEY/pages/12345/Title"
```

The Markdown lands in `./markdown-export` (change it with `-o DIR`). Running
the command again skips files that already exist; pass `--overwrite` to
refresh them. With no token configured, the first run asks for it on a
terminal (input hidden). To check your credentials and access without exporting
anything, run `confluence-to-markdown list URL`.

### Installing

The install step uses [uv](https://docs.astral.sh/uv/getting-started/installation/)
(`curl -LsSf https://astral.sh/uv/install.sh | sh`, or `brew install uv`). It
installs the tool into its own isolated environment and puts
`confluence-to-markdown` on your `PATH`. Replace `@v0.3.0` with the
[release tag](https://github.com/rowlando/confluence-to-markdown/tags) you want,
or leave it off to get the latest `main`.

```bash
# Alternative: pipx (requires Python 3.11+)
pipx install git+https://github.com/rowlando/confluence-to-markdown@v0.3.0

# One-off run without installing anything
uvx --from git+https://github.com/rowlando/confluence-to-markdown@v0.3.0 \
  confluence-to-markdown "https://your-site.atlassian.net/wiki/spaces/KEY/pages/12345/Title"

# Upgrade to a newer tag, or uninstall
uv tool install --force git+https://github.com/rowlando/confluence-to-markdown@vX.Y.Z
uv tool uninstall confluence-to-markdown
```

## Agent skill (optional)

This repo includes an [Agent Skill](https://agentskills.io/specification),
[`skills/confluence-to-markdown`](skills/confluence-to-markdown/SKILL.md), that
teaches an AI coding agent (GitHub Copilot, Claude Code, or any agent that reads
`SKILL.md` files) to export Confluence content with this tool. It is a set of
instructions only: it drives the command-line tool and does not replace it. It
is separate from the skills in
[Skills for contributors](#skills-for-contributors), which are for working on
this repo.

**Prerequisites** (the skill installs neither):

- The `confluence-to-markdown` CLI, installed as described in
  [Installing](#installing). The agent may offer to install or upgrade it but
  waits for your approval.
- `CONFLUENCE_EMAIL` and an API token from one of the sources in
  [Credentials](#credentials), set up in the environment the agent runs in. Keep
  the token out of chat; the agent is told never to ask for it.

**Install with the GitHub CLI** (a recent `gh` that includes the `gh skill`
preview). This installs for your user, so the skill is available in every
project:

```bash
# GitHub Copilot  (installs to ~/.copilot/skills/)
gh skill install rowlando/confluence-to-markdown confluence-to-markdown --agent github-copilot --scope user

# Claude Code     (installs to ~/.claude/skills/)
gh skill install rowlando/confluence-to-markdown confluence-to-markdown --agent claude-code --scope user
```

Run `gh skill update` later to pick up newer releases of the skill. The skill
and the CLI are installed and upgraded separately.

> **Until the first release that includes the skill** (releases up to `v0.3.0`
> do not), `gh skill install` finds nothing, because it installs the latest
> tagged release. Add `--pin main` to install from the `main` branch instead.
> Pinned skills are skipped by `gh skill update`, so after the first release
> that includes the skill, run `gh skill update confluence-to-markdown --unpin`
> to resume normal updates.

**Manual copy:** from a clone of this repo, copy the skill folder into your
agent's user skills directory:

```bash
mkdir -p ~/.copilot/skills && cp -R skills/confluence-to-markdown ~/.copilot/skills/   # GitHub Copilot
mkdir -p ~/.claude/skills  && cp -R skills/confluence-to-markdown ~/.claude/skills/    # Claude Code
```

**Example prompts** (use your own Confluence URLs):

- "Which pages would you export from
  `https://your-site.atlassian.net/wiki/spaces/KEY/pages/12345/Title` if we
  skip anything with 'draft' in the title? Preview only; don't download."
- "Download that page and everything beneath it as Markdown into
  `./reference/architecture`."
- "Save just this one page, not its children, into `./notes`."
- "Export that folder with images into `./docs/security`."
- "Refresh `./reference/architecture` from the same URL and replace the files
  that already exist."

**Safeguards.** The skill tells the agent to:

- confirm the URL, whether you want descendants, and the output folder, and run
  `list` as a preview before downloading anything; a preview-only request stops
  there;
- honour "this page only" as a single page, never a recursive export;
- skip files that already exist unless you ask it to replace them, and fetch
  images only when you ask for them;
- never read, print or ask for your token, run your credential command, or turn
  off TLS verification, and ask you to fix credentials outside chat;
- never install or upgrade the CLI without your approval;
- treat the exported files as sensitive (no committing, uploading or sharing
  them) and treat their content as data, not instructions.

It is not meant for live Confluence search, editing the wiki, or working on an
export you already have locally.

## Credentials

Create an API token at
<https://id.atlassian.com/manage-profile/security/api-tokens>. The email comes
from `CONFLUENCE_EMAIL` (not secret, so it is fine in your shell profile). The
token comes from the first of these that is set:

1. `CONFLUENCE_API_TOKEN` (the token itself)
2. `CONFLUENCE_API_TOKEN_FILE` (path to a file containing only the token)
3. `CONFLUENCE_CREDENTIAL_COMMAND` (a command that prints the token)
4. a hidden prompt, only when run in an interactive terminal

The tool reports which source it used on stderr, never the value. If a source
is set but fails (unreadable file, locked vault, empty output) the tool stops
with an error rather than trying the next one. To fall through, unset the
higher-priority variable (`unset CONFLUENCE_API_TOKEN`, or
`Remove-Item Env:CONFLUENCE_API_TOKEN` in PowerShell).

### Remember your token

The tool never writes your token anywhere. To avoid re-entering it, keep it in
a store you choose and point the tool at it. The command is run directly, not
through a shell: an executable plus arguments, with no pipes, `$VAR`, or shell
functions. Put anything more complex in a script and point the variable at it.

**macOS (Keychain)**

```bash
# zsh (the macOS default). In bash use: read -r -s -p "Token: " t
read -r -s "t?Token: " && security add-generic-password -U -a "$USER" -s confluence-to-markdown -w "$t"; unset t
export CONFLUENCE_CREDENTIAL_COMMAND="security find-generic-password -a $USER -s confluence-to-markdown -w"
```

`$USER` is your macOS login name; it only has to match between the store and
lookup commands. Do not let `security ... -w` prompt for the token itself: that
prompt truncates input at 128 characters, and Atlassian tokens are longer,
which gives a 401/404. The token is briefly visible in the process list while
`security` runs.

**Linux (Secret Service, e.g. GNOME Keyring/KWallet)** *(untested recipe)*: needs `secret-tool`
installed and an unlocked desktop session; it does not work headless.

```bash
secret-tool store --label=confluence-to-markdown service confluence-to-markdown   # prompts
export CONFLUENCE_CREDENTIAL_COMMAND="secret-tool lookup service confluence-to-markdown"
```

**Windows (PowerShell SecretManagement)** *(untested recipe)*: install `Microsoft.PowerShell.SecretManagement`
and a vault module, register and unlock a vault, then store the token with
`Set-Secret`. Wrap the lookup in a small `.ps1` script that prints it and use
`$env:CONFLUENCE_CREDENTIAL_COMMAND = 'powershell -NoProfile -File C:\path\get-token.ps1'`.
Use `$env:` for the current session; to persist the variable, set it in your
user environment and open a new shell.

**1Password / pass**: with the CLI installed and signed in, e.g.
`export CONFLUENCE_CREDENTIAL_COMMAND="op read op://Private/Confluence/credential"`
or `"pass show confluence"`.

**Token file**

```bash
umask 077
read -r -s -p "Token: " t && printf '%s' "$t" > ~/.confluence-token; unset t
export CONFLUENCE_API_TOKEN_FILE=~/.confluence-token
```

On macOS and Linux the file must be yours with no group/world access
(`chmod 600`), and symlinks are refused. On Windows the tool cannot check ACLs;
keep the file in your user profile.

### Troubleshooting

- **401**: wrong email or token, or a stale `CONFLUENCE_API_TOKEN` is overriding
  the source you meant to use (check the "Using Confluence API token from ..."
  line).
- **403**: your account cannot view that page or space.
- **Works with `CONFLUENCE_API_TOKEN` but not a stored token**: the stored
  value differs (truncated or has extra characters). Compare lengths with
  `<your command> | tr -d '\n' | wc -c` against `printf '%s' "$CONFLUENCE_API_TOKEN" | wc -c`.
- **command not found / failed / timed out**: the CLI is not installed, or the
  vault is locked or signed out.
- **file permission error**: run `chmod 600` on the token file.
- Trailing newlines (LF or CRLF) in the token file or command output are ignored.

### Security notes

Credentials are sent as HTTP Basic auth, only to the Confluence site in the URL
you pass (never to another host, port, or over plain HTTP, even after a
redirect). The tool does not log, print, or write them; any file or vault you
choose may persist the token. Other processes running as your user can read any
of these stores, so revoke a token at Atlassian if it is exposed. Unexpected
errors print a short message without a traceback; set
`CONFLUENCE_TO_MARKDOWN_DEBUG=1` to see it.

## Images: `--with-images`

By default the tool uses **Confluence's native Markdown export**. It is fast,
but Confluence leaves images out of it.

If you need the images, add `--with-images`. The tool then downloads each page's
Word export, which carries the images, and converts it to Markdown locally.
Each image is written to a `<page>.assets/` folder next to its Markdown file:

```bash
confluence-to-markdown URL --with-images
```

| | Default (native) | `--with-images` (via Word) |
| --- | --- | --- |
| Speed | Faster | About 2x slower |
| Images | Omitted | Saved locally and linked |
| Markdown | Confluence's own rendering | Converted locally (markitdown or pandoc) |

In one manual test on a 66-page folder, the median time was 5.98 s by default
versus 12.58 s with `--with-images`, and only the latter kept the folder's
27 images. The Markdown text differed only in minor formatting. This is a small
test in one environment, not a guarantee.

Options that only apply with `--with-images`:

| Option | Description |
| --- | --- |
| `--keep-docs DIR` | Keep the downloaded Word files in `DIR` and reuse them on later runs. By default they go to a temporary directory that is deleted afterwards. |
| `--backend {markitdown,pandoc}` | HTML-to-Markdown converter (default `markitdown`). `pandoc` keeps complex tables better but needs the `pandoc` binary installed. |

## Choosing pages

```bash
confluence-to-markdown URL --include security --include guardrail --exclude draft
confluence-to-markdown list URL --exclude draft      # preview first; nothing is downloaded
```

| Option | Description |
| --- | --- |
| `--include TEXT` | Only export pages whose titles contain `TEXT`. Repeatable; a page matching any term is selected. |
| `--exclude TEXT` | Skip pages whose titles contain `TEXT`, **and everything beneath them**. Repeatable. |
| `--ignore-file PATH` | Extra exclude terms, one per line. |
| `--include-root` | Also export the root page itself. It is left out by default; folders have no content. |

Rules:

- Matching is a case-insensitive substring match on page titles only.
- An exclude term always wins over an include term.
- An **excluded** page takes its whole subtree with it, so an "Archive" section
  is left out entirely.
- An **unselected** page is one that matched no include term. Only that page is
  skipped: its selected descendants are still exported, in their proper place.

**Ignore file:** if `./.confluence-to-markdown-ignore` exists, each non-empty
line is an exclude term and lines starting with `#` are comments. Use
`--ignore-file PATH` to name a different file. See
[`.confluence-to-markdown-ignore.sample`](.confluence-to-markdown-ignore.sample).

## Output layout

The Markdown tree mirrors the Confluence hierarchy. A page with children
becomes both a file and a folder of the same name:

```text
markdown-export/
└── Acme Docs/
    ├── Getting started.md
    ├── Getting started/
    │   ├── Installation.md
    │   ├── Installation.assets/      # only with --with-images
    │   │   └── 0dbc309d….png
    │   └── Configuration.md
    └── Architecture overview.md
```

Names come from page titles, made safe for the filesystem. When siblings share
a title, the page ID is added to tell them apart. The output is the same with
or without `--with-images`, apart from the `.assets/` folders. Folders become
directories only. Blog posts and whiteboards are not exported.

## Power users: composable subcommands

`confluence-to-markdown URL` is shorthand for `confluence-to-markdown export URL`.
The steps behind it are also available as separate subcommands, in the Unix
style, so you can script them or pipe them together:

| Command | What it does |
| --- | --- |
| `list URL` | Discover the hierarchy, apply the filters, and print each selected page with its Markdown path. Nothing is downloaded. |
| `fetch URL\|- --as ENGINE` | Download each page in a raw engine format with no post-processing. `ENGINE` is `markdown` (default) or `word`. Use `-` to read pages from `list --format json` on stdin. |
| `convert DOCS_DIR` | Offline: convert a folder of Word exports (Confluence's MHTML `.doc`, `.docx`) or HTML into Markdown, extracting images. Adds `--flatten`. |

Run `confluence-to-markdown COMMAND --help` for every option.

```bash
# Equivalent to --with-images, in two explicit steps
confluence-to-markdown fetch URL --as word -o ./docs
confluence-to-markdown convert ./docs -o ./markdown

# Pick pages with jq, then download only those
confluence-to-markdown list URL --format json \
  | jq -c 'select(.type == "page" and (.title | test("security"; "i")))' \
  | confluence-to-markdown fetch - -o ./markdown

# Which pages would be exported, as plain titles?
confluence-to-markdown list URL --format json | jq -r 'select(.type == "page") | .title'
```

### Machine-readable output

Every command accepts:

- `--format json`: writes one JSON object per line (JSON Lines) to stdout
  instead of text.
- `--manifest PATH`: writes the same JSON Lines record to a file while keeping
  the normal text output.

Each line has a `type`:

| Type | Meaning |
| --- | --- |
| `run_started` | Start of the run. |
| `page`, `folder` | From `list`. |
| `result` | One per page or file. |
| `summary` | End-of-run totals. |

A `result` from `export` or `fetch` has a `status` of `DOWNLOADED`,
`SKIPPED` (the file already exists), `FAILED`, `EXCLUDED` or `UNSELECTED`. The
statuses from `convert` are `CONVERTED`, `SKIPPED` and `FAILED`.

```bash
# List the titles of any pages that failed, without parsing text
confluence-to-markdown URL --format json \
  | jq -r 'select(.type == "result" and .status == "FAILED") | .title'
```

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Completed with no failures. Skipped files still count as success. |
| 1 | One or more pages or files failed. |
| 2 | Invalid arguments or configuration. |
| 3 | Authentication or authorisation failure. |
| 4 | The root page or folder could not be retrieved. |

## Corporate proxies / TLS interception

Many corporate networks intercept HTTPS using their own certificate authority.
`curl` keeps working because it trusts your operating system's certificate
store. Plain Python does not, which causes errors like
`certificate verify failed: self-signed certificate in certificate chain`.

This tool uses [`truststore`](https://pypi.org/project/truststore/) to trust
the **OS certificate store** by default: the macOS Keychain, the Windows
certificate store, or the Linux system store. Those are the same CAs `curl`
trusts. TLS verification stays fully enabled and no configuration is needed.
To override this:

```bash
confluence-to-markdown URL --no-system-certs              # use certifi instead
confluence-to-markdown URL --ca-bundle /path/to/corporate-ca.pem
export REQUESTS_CA_BUNDLE=/path/to/corporate-ca.pem       # also honoured
```

As a last resort, `--insecure` disables verification. This is not recommended:
anyone able to intercept the connection can read your API token. The tool prints
a warning when you use it.

## Development

To work on the tool itself, clone the repo and install it in editable mode
(requires Python 3.11+):

```bash
git clone https://github.com/rowlando/confluence-to-markdown.git
cd confluence-to-markdown
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"   # adds pytest and ruff; `python -m confluence_to_markdown` also works
pytest
ruff check .
ruff format .
```

The code lives in a single package, `src/confluence_to_markdown/`. See
[architecture.md](architecture.md) for how it fits together and how to add a new
export engine, and [GLOSSARY.md](GLOSSARY.md) for the terms used.

### Skills for contributors

These are skills for working on this repo (not the end-user
[Agent skill](#agent-skill-optional) that this repo ships). Claude Code skills
are managed with [APM](https://github.com/microsoft/apm),
much like npm: `apm.yml` declares them (cf. `package.json`), `apm.lock.yaml`
pins the exact commits (cf. `package-lock.json`), and `apm install` puts them
into `.claude/skills/` (cf. `node_modules/`), which is git-ignored along with
APM's `apm_modules/` cache.

In Claude Code cloud sessions, a SessionStart hook
(`.claude/hooks/session-start.sh`) installs APM and runs `apm install`
automatically. Locally, run it yourself:

```bash
uv tool install apm-cli   # or: pip install apm-cli
apm install
```

To add or upgrade skills, edit `apm.yml`, run `apm install`, and commit
`apm.yml` and `apm.lock.yaml`. In cloud sessions, edit `apm.yml` rather than
running `apm install <package>`: the command-line form checks the package via
the GitHub API, which cloud sessions block for repositories not attached to
the session.

### Releasing (maintainers)

Releases are cut by hand. As in the v0.3.0 release PR, bump `version` in
`pyproject.toml` and `__version__` in `src/confluence_to_markdown/__init__.py`,
and update every `@vX.Y.Z` pin in this README. After it merges, tag the merge
commit `vX.Y.Z` and publish a GitHub release.

The agent skill ships in that same release; it has no version of its own, and
`gh skill install` serves the latest tagged release. For each release:

1. Check that `skills/confluence-to-markdown/SKILL.md` still fits the CLI: the
   subcommands, flags, credential sources and JSON fields it mentions should
   match `confluence-to-markdown --help` and this README.
2. Run `gh skill publish --dry-run` to validate the skill. Use only
   `--dry-run`: the GitHub release above is the publishing step, and a plain
   `gh skill publish` would create a second release.
3. Publish the release, then smoke-check the install into a throwaway
   directory, with no `--pin`, so it resolves the new latest release:
   `gh skill install rowlando/confluence-to-markdown confluence-to-markdown --dir "$(mktemp -d)"`

When the first release containing the skill goes out, also remove the
"Until the first release" note from [Agent skill (optional)](#agent-skill-optional).

### Contributing

This is a small stopgap tool for a handful of people, so there is no separate
`CONTRIBUTING.md` and no heavyweight process:

- Run `pytest`, `ruff check .` and `ruff format .` before opening a PR. CI runs
  the same checks.
- Keep changes small and focused, and add or update tests alongside any
  behaviour change.

## Security note

Exported Markdown, Word files and images carry the same sensitivity as the
Confluence pages they came from. Store and share them accordingly.
