"""Send eligible Weeknotes and News items to Buttondown with a durable one-send guarantee."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from buttondown_client import (  # noqa: E402
    ButtondownAmbiguousError,
    ButtondownError,
    send_email,
)
from sync_weeknotes import parse_front_matter  # noqa: E402

SITE_URL = "https://www.librarieshacked.org"
POST_FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)\.md$")


def format_uk_date(date_str: str) -> str:
    if not date_str:
        return ""
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
        return f"{dt.day} {dt.strftime('%B %Y')}"
    except (ValueError, TypeError):
        return date_str


def load_ledger(ledger_path: Path) -> dict:
    if not ledger_path.exists():
        return {"sent": {}}
    data = json.loads(ledger_path.read_text(encoding="utf-8"))
    if "sent" not in data or not isinstance(data["sent"], dict):
        data["sent"] = {}
    return data


def save_ledger(ledger_path: Path, ledger: dict) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def already_sent(ledger: dict, key: str, canonical_url: str, content_hash: str) -> bool:
    sent_map = ledger.get("sent", {})
    if key in sent_map:
        return True
    for entry in sent_map.values():
        if entry.get("canonical_url") == canonical_url:
            return True
        if content_hash and entry.get("content_sha256") == content_hash:
            return True
    return False


def build_weeknote_email(title: str, date_str: str, body: str, canonical_url: str) -> tuple[str, str]:
    subject = f"Weeknotes: {title}"
    date_display = format_uk_date(date_str)
    date_line = f"*{date_display}*\n\n" if date_display else ""
    email_body = (
        f"# {title}\n\n"
        f"{date_line}"
        f"{body.strip()}\n\n"
        "---\n\n"
        f"Read online: {canonical_url}\n\n"
        f"Libraries Hacked — {SITE_URL}\n"
    )
    return subject, email_body


def build_news_email(title: str, date_str: str, body: str, canonical_url: str) -> tuple[str, str]:
    # Strip Jekyll Liquid includes and variables from email body
    clean_body = re.sub(r"\{%.*?%\}", "", body, flags=re.DOTALL)
    clean_body = re.sub(r"\{\{.*?\}\}", "", clean_body).strip()
    if "<!-- more -->" in clean_body:
        excerpt, rest = clean_body.split("<!-- more -->", 1)
        summary = excerpt.strip()
        if not summary:
            summary = rest.strip()
    else:
        summary = clean_body

    date_display = format_uk_date(date_str)
    date_line = f"*{date_display}*\n\n" if date_display else ""
    subject = title
    email_body = (
        f"# {title}\n\n"
        f"{date_line}"
        f"{summary}\n\n"
        "---\n\n"
        f"Read the full post: {canonical_url}\n\n"
        f"Libraries Hacked — {SITE_URL}\n"
    )
    return subject, email_body


def collect_eligible_items(weeknotes_dir: Path, posts_dir: Path) -> list[dict]:
    items: list[dict] = []

    if weeknotes_dir.exists():
        for path in sorted(weeknotes_dir.glob("*.md")):
            meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
            if meta.get("published", "true").lower() == "false":
                continue
            if meta.get("send_email", "").lower() != "true":
                continue
            wid = meta.get("weeknote_id") or path.stem
            title = meta.get("title") or path.stem
            date_match = re.search(r"\d{4}-\d{2}-\d{2}", path.stem)
            date_str = meta.get("date", "")[:10] or (date_match.group(0) if date_match else "")
            slug = path.stem
            if meta.get("permalink"):
                p = meta["permalink"]
                canonical_url = p if p.startswith("http") else f"{SITE_URL}{p}"
                if not canonical_url.endswith("/"):
                    canonical_url += "/"
            else:
                canonical_url = f"{SITE_URL}/weeknotes/{slug}/"
            content_hash = meta.get("content_sha256") or hashlib.sha256(
                f"{title}\n{body.strip()}".encode("utf-8")
            ).hexdigest()
            subject, email_body = build_weeknote_email(title, date_str, body, canonical_url)
            items.append(
                {
                    "ledger_key": f"weeknote:{wid}",
                    "content_type": "weeknote",
                    "content_id": wid,
                    "canonical_url": canonical_url,
                    "content_sha256": content_hash,
                    "subject": subject,
                    "body": email_body,
                }
            )

    if posts_dir.exists():
        for path in sorted(posts_dir.glob("*.md")):
            meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
            if meta.get("email", "").lower() != "true":
                continue
            m = POST_FILENAME_RE.match(path.name)
            if not m:
                continue
            date_str, slug = m.group(1), m.group(2)
            year, month, day = date_str.split("-")
            title = meta.get("title") or slug
            if meta.get("permalink"):
                p = meta["permalink"]
                canonical_url = p if p.startswith("http") else f"{SITE_URL}{p}"
                if not canonical_url.endswith("/"):
                    canonical_url += "/"
            else:
                cats = meta.get("categories") or meta.get("category") or ""
                cat_list = [c.strip().lower() for c in cats.split(",") if c.strip()]
                cat_path = f"/{'/'.join(cat_list)}" if cat_list else ""
                canonical_url = f"{SITE_URL}{cat_path}/{year}/{month}/{day}/{slug}/"
            content_id = f"post-{date_str}-{slug}"
            content_hash = hashlib.sha256(
                f"{title}\n{body.strip()}".encode("utf-8")
            ).hexdigest()
            subject, email_body = build_news_email(title, date_str, body, canonical_url)
            items.append(
                {
                    "ledger_key": f"news:{content_id}",
                    "content_type": "news",
                    "content_id": content_id,
                    "canonical_url": canonical_url,
                    "content_sha256": content_hash,
                    "subject": subject,
                    "body": email_body,
                }
            )

    return items


def process_sends(
    weeknotes_dir: Path,
    posts_dir: Path,
    ledger_path: Path,
    api_key: str,
    production_enabled: bool,
) -> dict[str, list[str]]:
    ledger = load_ledger(ledger_path)
    items = collect_eligible_items(weeknotes_dir, posts_dir)
    results: dict[str, list[str]] = {"sent": [], "dry_run": [], "skipped": [], "failed": []}

    for item in items:
        key = item["ledger_key"]
        if already_sent(ledger, key, item["canonical_url"], item["content_sha256"]):
            results["skipped"].append(key)
            continue

        if not production_enabled:
            print(f"[DRY RUN] Would send {key}: '{item['subject']}' -> {item['canonical_url']}")
            results["dry_run"].append(key)
            continue

        try:
            email_id = send_email(api_key, item["subject"], item["body"])
            ledger["sent"][key] = {
                "content_type": item["content_type"],
                "content_id": item["content_id"],
                "canonical_url": item["canonical_url"],
                "content_sha256": item["content_sha256"],
                "buttondown_email_id": email_id,
                "sent_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "status": "sent",
            }
            save_ledger(ledger_path, ledger)
            results["sent"].append(key)
        except ButtondownAmbiguousError as exc:
            # Record ambiguous state so automatic retries never blindly double-send
            ledger["sent"][key] = {
                "content_type": item["content_type"],
                "content_id": item["content_id"],
                "canonical_url": item["canonical_url"],
                "content_sha256": item["content_sha256"],
                "buttondown_email_id": None,
                "sent_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "status": "ambiguous",
                "error": str(exc),
            }
            save_ledger(ledger_path, ledger)
            results["failed"].append(key)
            print(f"ERROR (ambiguous): {exc}", file=sys.stderr)
        except ButtondownError as exc:
            # Clean failure: NOT recorded as sent, safe to retry later
            results["failed"].append(key)
            print(f"ERROR (safe to retry): {exc}", file=sys.stderr)

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Send eligible Weeknotes and News via Buttondown.")
    parser.add_argument("--weeknotes-dir", type=Path, default=Path("_weeknotes"))
    parser.add_argument("--posts-dir", type=Path, default=Path("_posts"))
    parser.add_argument("--ledger", type=Path, default=Path("_data/sent_emails.json"))
    args = parser.parse_args()

    api_key = os.environ.get("BUTTONDOWN_API_KEY", "")
    production_enabled = os.environ.get("PRODUCTION_EMAIL_ENABLED", "false").lower() == "true"

    res = process_sends(
        args.weeknotes_dir,
        args.posts_dir,
        args.ledger,
        api_key=api_key,
        production_enabled=production_enabled,
    )
    print(json.dumps(res, indent=2))
    return 1 if res["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
