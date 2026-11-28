#!/usr/bin/env bash
#
# export-to-markdown.sh — end-to-end orchestrator.
#
# Selects the Word download/conversion pipeline or beta native Markdown export.
#
# Usage:
#   scripts/export-to-markdown.sh ROOT_PAGE_URL [OPTIONS]
#
# Options:
#   --export-format FORMAT  word (default) | native (beta)
#   --docs DIR       Where to download the Word .doc files
#                    (default: ./confluence-export)
#   --markdown DIR   Where to write the Markdown tree
#                    (default: ./markdown-export)
#   --backend NAME   HTML->Markdown backend: markitdown (default) | pandoc
#   --clean-names    Turn Confluence "+"-encoded names into spaced names
#   --overwrite      Replace existing files in both steps
#
# --docs and --backend are only valid with --export-format word.
# Any additional arguments after `--` are passed to the selected exporter, e.g.:
#   scripts/export-to-markdown.sh URL --clean-names -- --include security
#
# Authentication is read from CONFLUENCE_EMAIL and CONFLUENCE_API_TOKEN.

set -euo pipefail

DOCS_DIR="./confluence-export"
MARKDOWN_DIR="./markdown-export"
BACKEND="markitdown"
EXPORT_FORMAT="word"
DOCS_SET=""
BACKEND_SET=""
CLEAN_NAMES=""
OVERWRITE=""
ROOT_URL=""
EXPORT_PASSTHROUGH=()

usage() {
  sed -n '3,/^set -euo pipefail/{ /^set -euo pipefail/d; s/^# \{0,1\}//; p; }' "$0"
  exit "${1:-0}"
}

# --- Parse arguments --------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case "$1" in
    --export-format|--docs|--markdown|--backend)
      if [[ $# -lt 2 || "$2" == --* ]]; then
        echo "error: $1 requires a value" >&2
        exit 2
      fi
      case "$1" in
        --export-format) EXPORT_FORMAT="$2" ;;
        --docs) DOCS_DIR="$2"; DOCS_SET=1 ;;
        --markdown) MARKDOWN_DIR="$2" ;;
        --backend) BACKEND="$2"; BACKEND_SET=1 ;;
      esac
      shift 2 ;;
    --clean-names) CLEAN_NAMES="--clean-names"; shift ;;
    --overwrite)   OVERWRITE="--overwrite"; shift ;;
    -h|--help)     usage 0 ;;
    --)            shift; EXPORT_PASSTHROUGH=("$@"); break ;;
    -*)            echo "error: unknown option: $1" >&2; usage 2 ;;
    *)
      if [[ -z "$ROOT_URL" ]]; then
        ROOT_URL="$1"; shift
      else
        echo "error: unexpected argument: $1" >&2; usage 2
      fi
      ;;
  esac
done

if [[ -z "$ROOT_URL" ]]; then
  echo "error: ROOT_PAGE_URL is required" >&2
  usage 2
fi

if [[ "$EXPORT_FORMAT" != "word" && "$EXPORT_FORMAT" != "native" ]]; then
  echo "error: --export-format must be word or native" >&2
  exit 2
fi

if [[ "$EXPORT_FORMAT" == "native" ]]; then
  if [[ -n "$DOCS_SET" || -n "$BACKEND_SET" ]]; then
    echo "error: --docs and --backend are only valid with --export-format word" >&2
    exit 2
  fi
  echo ">> Downloading native Markdown exports from Confluence (beta)..."
  confluence-markdown-export "$ROOT_URL" \
    --output "$MARKDOWN_DIR" \
    ${CLEAN_NAMES:+$CLEAN_NAMES} \
    ${OVERWRITE:+$OVERWRITE} \
    ${EXPORT_PASSTHROUGH[@]+"${EXPORT_PASSTHROUGH[@]}"}
  echo ">> Done. Native Markdown export completed."
  exit 0
fi

# --- Step 1: download -------------------------------------------------------
echo ">> [1/2] Downloading Word exports from Confluence..."
confluence-word-export "$ROOT_URL" \
  --output "$DOCS_DIR" \
  ${OVERWRITE:+$OVERWRITE} \
  ${EXPORT_PASSTHROUGH[@]+"${EXPORT_PASSTHROUGH[@]}"}

# --- Step 2: convert --------------------------------------------------------
echo ">> [2/2] Converting Word exports to Markdown..."
word-to-markdown "$DOCS_DIR" \
  --output "$MARKDOWN_DIR" \
  --backend "$BACKEND" \
  ${CLEAN_NAMES:+$CLEAN_NAMES} \
  ${OVERWRITE:+$OVERWRITE}

echo ">> Done. Markdown written to: $MARKDOWN_DIR"
