"""Sync handwritten Weeknotes from my-writings into Jekyll _weeknotes/ safely."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


DATE_PREFIX_RE = re.compile(r"^(\d{4})[-.](\d{2})[-.](\d{2})(?:[.\s_-]+(.*))?$")
HEADING_RE = re.compile(r"^\s*#\s+(.+?)\s*$")

# Unsafe HTML / XSS / tracking patterns
SCRIPT_STYLE_RE = re.compile(
    r"<\s*(script|style|iframe|object|embed|form)[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
DANGEROUS_SINGLE_TAG_RE = re.compile(
    r"<\s*/?\s*(script|style|iframe|object|embed|form|input|button|textarea|select|meta|link|base|img)[^>]*>",
    re.IGNORECASE,
)
EVENT_HANDLER_RE = re.compile(r"\bon[a-z]+\s*=\s*(['\"]).*?\1", re.IGNORECASE | re.DOTALL)
EVENT_HANDLER_UNQUOTED_RE = re.compile(r"\bon[a-z]+\s*=[^\s>]+", re.IGNORECASE)
DANGEROUS_URI_RE = re.compile(r"(?:javascript|vbscript|data\s*:\s*text/html)\s*:", re.IGNORECASE)
MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")

# Scrybble automatic notice callouts (e.g., "> [!WARNING] **Do not modify** this file...")
SCRYBBLE_NOTICE_RE = re.compile(
    r"^\s*>\s*(?:\[![A-Z]+\]\s*)?(?:\*\*Do not modify\*\*|[^\n]*Scrybble)[^\n]*\n(?:>[^\n]*\n)*\s*(?:---\s*(?:\n|$))?",
    re.IGNORECASE | re.MULTILINE,
)


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Safely parse simple YAML front matter without executing arbitrary YAML tags."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.startswith("---\n"):
        return {}, normalized

    end_idx = normalized.find("\n---\n", 4)
    if end_idx == -1:
        if normalized.endswith("\n---"):
            end_idx = len(normalized) - 3
        else:
            return {}, normalized

    raw_fm = normalized[4:end_idx]
    body = normalized[end_idx + 5 :] if normalized[end_idx : end_idx + 5] == "\n---\n" else ""
    meta: dict[str, str] = {}
    current_key: str | None = None
    for line in raw_fm.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_key:
            item = stripped[2:].strip()
            if (item.startswith('"') and item.endswith('"')) or (
                item.startswith("'") and item.endswith("'")
            ):
                item = item[1:-1]
            existing = meta.get(current_key, "")
            meta[current_key] = f"{existing},{item}".strip(",")
            continue
        if ":" in stripped:
            key, val = stripped.split(":", 1)
            key = key.strip()
            val = val.strip()
            if (val.startswith('"') and val.endswith('"')) or (
                val.startswith("'") and val.endswith("'")
            ):
                val = val[1:-1]
            meta[key] = val
            current_key = key
        else:
            current_key = None
    return meta, body


def sanitize_markdown(body: str) -> str:
    """Sanitize untrusted Markdown for Jekyll and email output."""
    cleaned = body.replace("\r\n", "\n").replace("\r", "\n")
    # Remove Scrybble automatic notice callouts
    cleaned = SCRYBBLE_NOTICE_RE.sub("", cleaned)
    # Remove dangerous HTML blocks and tags
    cleaned = SCRIPT_STYLE_RE.sub("", cleaned)
    cleaned = DANGEROUS_SINGLE_TAG_RE.sub("", cleaned)
    cleaned = EVENT_HANDLER_RE.sub("", cleaned)
    cleaned = EVENT_HANDLER_UNQUOTED_RE.sub("", cleaned)
    cleaned = DANGEROUS_URI_RE.sub("blocked:", cleaned)
    # Remove markdown images (prevents remote tracking pixels; Weeknotes are text-only)
    cleaned = MARKDOWN_IMAGE_RE.sub("", cleaned)
    # Neutralize Jekyll/Liquid template injection
    cleaned = cleaned.replace("{%", "&#123;&#37;").replace("%}", "&#37;&#125;")
    cleaned = cleaned.replace("{{", "&#123;&#123;").replace("}}", "&#125;&#125;")
    return cleaned.strip()


def extract_directives(body: str) -> tuple[str, bool, bool]:
    """Detect and strip standalone final 'Published' and 'SEND'/'Send' directive lines.

    Directives are evaluated from the end of the post (after trailing blank lines).
    Supports either directive or both directives in any order at the end of the post.

    Returns (cleaned_body, is_published, send_requested).
    """
    lines = body.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    is_published = False
    send_requested = False

    while True:
        while lines and not lines[-1].strip():
            lines.pop()
        if not lines:
            break
        last_line = lines[-1].strip()
        if last_line in ("SEND", "Send") or last_line.lower() == "send":
            send_requested = True
            lines.pop()
        elif last_line in ("Published", "published", "PUBLISHED"):
            is_published = True
            lines.pop()
        else:
            break

    while lines and not lines[-1].strip():
        lines.pop()

    return "\n".join(lines).strip(), is_published, send_requested


def extract_send_directive(body: str) -> tuple[str, bool]:
    """Detect and strip a standalone final 'SEND' / 'Send' line."""
    cleaned, _, send_req = extract_directives(body)
    return cleaned, send_req


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "weeknote"


def clean_title_candidate(text: str) -> str:
    """Strip leading date prefix and normalize dots to spaces if applicable."""
    cleaned = text.strip()
    m = DATE_PREFIX_RE.match(cleaned)
    if m:
        rem = (m.group(4) or "").strip()
        if rem and "." in rem and " " not in rem:
            rem = rem.replace(".", " ")
        return rem
    if cleaned and "." in cleaned and " " not in cleaned:
        cleaned = cleaned.replace(".", " ")
    return cleaned


def get_git_first_commit_date(source_dir: Path, file_path: Path) -> str | None:
    """Return YYYY-MM-DD of the first commit that added file_path, if available."""
    try:
        res = subprocess.run(
            [
                "git",
                "-C",
                str(source_dir),
                "log",
                "--diff-filter=A",
                "--follow",
                "--format=%cs",
                "--",
                file_path.name,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            last_line = res.stdout.strip().splitlines()[-1].strip()
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", last_line):
                return last_line
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def derive_metadata(
    file_path: Path,
    source_meta: dict[str, str],
    body: str,
    git_date: str | None = None,
) -> tuple[str, str, str, str]:
    """Derive (date_str, title, slug, cleaned_body_without_duplicate_h1)."""
    stem = file_path.stem
    m = DATE_PREFIX_RE.match(stem)

    if m:
        date_str = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        remainder = clean_title_candidate(stem)
    else:
        fm_date = source_meta.get("date", "").strip()
        if re.fullmatch(r"\d{4}[-.]\d{2}[-.]\d{2}", fm_date):
            date_str = fm_date.replace(".", "-")
        elif git_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", git_date):
            date_str = git_date
        else:
            date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        remainder = clean_title_candidate(stem)

    lines = body.splitlines()
    title = ""
    body_lines = list(lines)

    # Prefer first H1 heading if present
    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        hm = HEADING_RE.match(line)
        if hm:
            candidate = hm.group(1).strip()
            candidate_cleaned = clean_title_candidate(candidate)
            if candidate_cleaned:
                title = candidate_cleaned
                del body_lines[idx]
                while idx < len(body_lines) and not body_lines[idx].strip():
                    del body_lines[idx]
        break

    if not title:
        fm_title = clean_title_candidate(source_meta.get("title", "").strip())
        if fm_title and fm_title != date_str and fm_title != date_str.replace("-", "."):
            title = fm_title
        elif remainder:
            title = remainder
        else:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            title = f"Weeknote — {dt.strftime('%-d %B %Y')}" if sys.platform != "win32" else f"Weeknote — {dt.day} {dt.strftime('%B %Y')}"

    slug = f"{date_str}-{slugify(title)}" if not slugify(title).startswith(date_str) else slugify(title)
    if slug == date_str or not slug:
        slug = date_str

    return date_str, title, slug, "\n".join(body_lines).strip()


def format_yaml_string(val: str) -> str:
    escaped = val.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def sync_weeknotes(source_dir: Path, dest_dir: Path) -> dict[str, list[str]]:
    """Sync all valid Markdown files from source_dir into dest_dir without deleting existing files."""
    if not source_dir.exists() or not source_dir.is_dir():
        raise RuntimeError(f"Weeknotes source directory not found: {source_dir}")

    dest_dir.mkdir(parents=True, exist_ok=True)
    source_resolved = source_dir.resolve()

    candidates: list[Path] = []
    for entry in sorted(source_dir.iterdir()):
        # Strict boundary: only regular .md files directly inside Weeknotes/, no symlinks or hidden files
        if entry.is_symlink() or not entry.is_file():
            continue
        if entry.name.startswith(".") or entry.suffix.lower() != ".md":
            continue
        if entry.resolve().parent != source_resolved:
            continue
        candidates.append(entry)

    # Track existing destination files by weeknote_id to detect renames safely
    existing_by_id: dict[str, Path] = {}
    for existing in sorted(dest_dir.glob("*.md")):
        emeta, _ = parse_front_matter(existing.read_text(encoding="utf-8"))
        wid = emeta.get("weeknote_id")
        if wid:
            existing_by_id[wid] = existing

    seen_dates: dict[str, int] = {}
    prepared: list[tuple[Path, str, str, str, str, bool, bool]] = []

    for src in candidates:
        raw_text = src.read_text(encoding="utf-8")
        src_meta, raw_body = parse_front_matter(raw_text)
        body_no_directives, is_published, send_requested = extract_directives(raw_body)
        safe_body = sanitize_markdown(body_no_directives)
        if not safe_body:
            continue

        git_date = get_git_first_commit_date(source_dir, src)
        date_str, title, slug, final_body = derive_metadata(
            src, src_meta, safe_body, git_date=git_date
        )

        # Do not copy notes across unless they are marked Published
        if not is_published:
            # If an unpublished draft was previously in dest_dir, remove it
            for candidate_id in (f"weeknote-{date_str}", f"weeknote-{slug}"):
                if candidate_id in existing_by_id:
                    old_path = existing_by_id.pop(candidate_id)
                    if old_path.exists():
                        old_path.unlink()
            continue

        seen_dates[date_str] = seen_dates.get(date_str, 0) + 1
        prepared.append((src, date_str, title, slug, final_body, is_published, send_requested))

    updated: list[str] = []
    unchanged: list[str] = []
    ambiguous: list[str] = []

    for src, date_str, title, slug, final_body, is_published, send_requested in prepared:
        # Stable ID: date-based when unique on that date (handles renames cleanly!)
        if seen_dates[date_str] == 1:
            weeknote_id = f"weeknote-{date_str}"
        else:
            # Multiple notes on same date: disambiguate with slug, but never auto-send if ambiguous
            weeknote_id = f"weeknote-{slug}"
            if send_requested:
                ambiguous.append(src.name)
                send_requested = False

        # If this weeknote_id already exists under an older filename (rename!), update that canonical file
        target_path = existing_by_id.get(weeknote_id, dest_dir / f"{slug}.md")
        content_hash = hashlib.sha256(
            f"{title}\n{final_body}".encode("utf-8")
        ).hexdigest()

        output = (
            "---\n"
            "layout: weeknote\n"
            f"title: {format_yaml_string(title)}\n"
            f"date: {date_str}\n"
            f"weeknote_id: {format_yaml_string(weeknote_id)}\n"
            f"published: true\n"
            f"send_email: {'true' if send_requested else 'false'}\n"
            f"content_sha256: {format_yaml_string(content_hash)}\n"
            "---\n\n"
            f"{final_body}\n"
        )

        if target_path.exists() and target_path.read_text(encoding="utf-8") == output:
            unchanged.append(target_path.name)
        else:
            target_path.write_text(output, encoding="utf-8")
            updated.append(target_path.name)

    return {"updated": updated, "unchanged": unchanged, "ambiguous": ambiguous}


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync Weeknotes safely into _weeknotes/.")
    parser.add_argument("--source", required=True, type=Path, help="Path to Weeknotes directory")
    parser.add_argument("--dest", required=True, type=Path, help="Path to _weeknotes directory")
    args = parser.parse_args()

    result = sync_weeknotes(args.source, args.dest)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
