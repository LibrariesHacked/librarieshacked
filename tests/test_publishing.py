"""Automated tests for Libraries Hacked Weeknotes, News emails, and The 100."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import buttondown_client  # noqa: E402
import send_emails  # noqa: E402
import sync_capacity  # noqa: E402
import sync_weeknotes  # noqa: E402


class TestWeeknotesSync(unittest.TestCase):
    def test_boundary_ignores_subdirs_hidden_and_non_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "subdir").mkdir()
            (src / "subdir" / "2026-11-01-secret.md").write_text("# Secret\nHi\n\nPublished", encoding="utf-8")
            (src / ".hidden.md").write_text("# Hidden\nHi\n\nPublished", encoding="utf-8")
            (src / "notes.txt").write_text("Not markdown\n\nPublished", encoding="utf-8")
            (src / "2026-11-29.md").write_text("# Valid Note\n\nHello world.\n\nPublished", encoding="utf-8")

            res = sync_weeknotes.sync_weeknotes(src, dest)
            self.assertEqual(res["updated"], ["2026-11-29-valid-note.md"])
            files = [p.name for p in dest.glob("*.md")]
            self.assertEqual(files, ["2026-11-29-valid-note.md"])

    def test_unpublished_draft_not_copied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "2026-12-01.md").write_text("# Draft Note\n\nStill working on this.\n", encoding="utf-8")
            res = sync_weeknotes.sync_weeknotes(src, dest)
            self.assertEqual(res["updated"], [])
            self.assertEqual(list(dest.glob("*.md")), [])

    def test_send_detection_and_removal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "2026-11-29.md").write_text(
                "---\ntitle: \"Draft\"\nsource: reMarkable\n---\n\n"
                "# What I've been thinking about\n\nBody paragraph.\n\nPublished\n\nSEND\n\n",
                encoding="utf-8",
            )

            sync_weeknotes.sync_weeknotes(src, dest)
            out = (dest / "2026-11-29-what-i-ve-been-thinking-about.md").read_text(encoding="utf-8")
            self.assertIn("send_email: true", out)
            self.assertIn("published: true", out)
            self.assertIn('title: "What I\'ve been thinking about"', out)
            self.assertIn("Body paragraph.", out)
            self.assertNotIn("\nSEND", out)

    def test_send_mixed_case_detection_and_removal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "2026-11-29.md").write_text(
                "# Send Note\n\nSome text here.\n\nPublished\n\nSend\n",
                encoding="utf-8",
            )

            sync_weeknotes.sync_weeknotes(src, dest)
            out = (dest / "2026-11-29-send-note.md").read_text(encoding="utf-8")
            self.assertIn("send_email: true", out)
            self.assertIn("published: true", out)
            self.assertNotIn("Send", out.split("---")[-1])

    def test_published_detection_and_removal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "2026-11-29.md").write_text(
                "# Published Note\n\nPublic thoughts on libraries.\n\nPublished\n\n",
                encoding="utf-8",
            )

            sync_weeknotes.sync_weeknotes(src, dest)
            out = (dest / "2026-11-29-published-note.md").read_text(encoding="utf-8")
            self.assertIn("published: true", out)
            self.assertIn("send_email: false", out)
            self.assertIn("Public thoughts on libraries.", out)
            self.assertNotIn("Published", out.split("---")[-1])

    def test_both_published_and_send_directives_supported_either_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            # Order 1: Published then Send
            (src / "2026-11-28.md").write_text(
                "# Order One\n\nFirst body.\n\nPublished\n\nSend\n",
                encoding="utf-8",
            )
            # Order 2: Send then Published
            (src / "2026-11-29.md").write_text(
                "# Order Two\n\nSecond body.\n\nSEND\n\nPublished\n",
                encoding="utf-8",
            )

            sync_weeknotes.sync_weeknotes(src, dest)

            out1 = (dest / "2026-11-28-order-one.md").read_text(encoding="utf-8")
            self.assertIn("published: true", out1)
            self.assertIn("send_email: true", out1)
            self.assertEqual(out1.split("---")[-1].strip(), "First body.")

            out2 = (dest / "2026-11-29-order-two.md").read_text(encoding="utf-8")
            self.assertIn("published: true", out2)
            self.assertIn("send_email: true", out2)
            self.assertEqual(out2.split("---")[-1].strip(), "Second body.")

    def test_remarkable_dotted_filename_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "2026.11.29.My First Note.md").write_text("Just handwritten text.\n\nPublished", encoding="utf-8")
            (src / "2026.11.30.Dotted.Title.md").write_text("# Explicit H1 Title\n\nSome text.\n\nPublished", encoding="utf-8")

            res = sync_weeknotes.sync_weeknotes(src, dest)
            self.assertEqual(sorted(res["updated"]), ["2026-11-29-my-first-note.md", "2026-11-30-explicit-h1-title.md"])
            note1 = (dest / "2026-11-29-my-first-note.md").read_text(encoding="utf-8")
            self.assertIn('date: 2026-11-29', note1)
            self.assertIn('title: "My First Note"', note1)
            self.assertIn('weeknote_id: "weeknote-2026-11-29"', note1)

            note2 = (dest / "2026-11-30-explicit-h1-title.md").read_text(encoding="utf-8")
            self.assertIn('date: 2026-11-30', note2)
            self.assertIn('title: "Explicit H1 Title"', note2)
            self.assertIn('weeknote_id: "weeknote-2026-11-30"', note2)

    def test_scrybble_warning_removed_and_title_date_cleaned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "2026.12.01.Introduction.md").write_text(
                "---\ntitle: 2026.12.01.Introduction\nsource: reMarkable\n---\n\n"
                "> [!WARNING] **Do not modify** this file\n"
                "> This file is automatically generated by Scrybble and will be overwritten whenever this file in synchronized.\n"
                "> Treat it as a reference.\n\n"
                "---\n\n"
                "This is my first weeknote in a series.\n\n"
                "Published\n",
                encoding="utf-8",
            )
            sync_weeknotes.sync_weeknotes(src, dest)
            out = (dest / "2026-12-01-introduction.md").read_text(encoding="utf-8")
            self.assertIn('title: "Introduction"', out)
            self.assertIn('date: 2026-12-01', out)
            self.assertIn("published: true", out)
            self.assertIn("This is my first weeknote in a series.", out)
            self.assertNotIn("Do not modify", out)
            self.assertNotIn("Scrybble", out)
            self.assertNotIn("[!WARNING]", out)

    def test_unpublishing_removes_from_dest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            note = src / "2026-12-01.md"
            note.write_text("# My Note\n\nBody.\n\nPublished", encoding="utf-8")
            sync_weeknotes.sync_weeknotes(src, dest)
            self.assertTrue((dest / "2026-12-01-my-note.md").exists())

            # Now remove Published directive
            note.write_text("# My Note\n\nDraft again.\n", encoding="utf-8")
            sync_weeknotes.sync_weeknotes(src, dest)
            self.assertFalse((dest / "2026-12-01-my-note.md").exists())

    def test_updates_and_deleted_source_never_deletes_published(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            note = src / "2026-11-22.md"
            note.write_text("# Libraries and maps\n\nFirst version.\n\nPublished", encoding="utf-8")
            sync_weeknotes.sync_weeknotes(src, dest)

            # Update
            note.write_text("# Libraries and maps\n\nCorrected version.\n\nPublished", encoding="utf-8")
            sync_weeknotes.sync_weeknotes(src, dest)
            out = (dest / "2026-11-22-libraries-and-maps.md").read_text(encoding="utf-8")
            self.assertIn("Corrected version.", out)

            # Delete source: published file must remain
            note.unlink()
            sync_weeknotes.sync_weeknotes(src, dest)
            self.assertTrue((dest / "2026-11-22-libraries-and-maps.md").exists())

    def test_unsafe_input_sanitized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Weeknotes"
            dest = Path(tmp) / "_weeknotes"
            src.mkdir()
            (src / "2026-11-15.md").write_text(
                "# Safe Title\n\n"
                "<script>alert(1)</script>"
                "<iframe src='https://evil.test'></iframe>"
                "<a href='javascript:alert(2)' onclick='evil()'>Click</a>\n\n"
                "![tracker](https://evil.test/pixel.png)\n\n"
                "Liquid: {{ site.github.private }} {% include bad.html %}\n\n"
                "Published\n",
                encoding="utf-8",
            )
            sync_weeknotes.sync_weeknotes(src, dest)
            out = (dest / "2026-11-15-safe-title.md").read_text(encoding="utf-8")
            self.assertNotIn("<script", out.lower())
            self.assertNotIn("<iframe", out.lower())
            self.assertNotIn("onclick=", out.lower())
            self.assertNotIn("javascript:", out.lower())
            self.assertNotIn("pixel.png", out)
            self.assertNotIn("{{", out)
            self.assertNotIn("{%", out)


class TestThe100Capacity(unittest.TestCase):
    def test_capacity_open_closed_reopen_and_over(self) -> None:
        prev = {"active_subscribers": 72, "subscriptions_open": True}
        with patch.object(sync_capacity, "get_active_subscriber_count", return_value=73):
            state, changed = sync_capacity.compute_mailing_list_state("key", prev)
        self.assertTrue(changed)
        self.assertEqual(state["active_subscribers"], 73)
        self.assertTrue(state["subscriptions_open"])
        self.assertFalse(state["over_capacity"])
        # Aggregate keys only — no emails or subscriber lists
        self.assertNotIn("results", state)
        self.assertNotIn("subscribers", state)

        # At 100 -> closed
        with patch.object(sync_capacity, "get_active_subscriber_count", return_value=100):
            state100, _ = sync_capacity.compute_mailing_list_state("key", state)
        self.assertFalse(state100["subscriptions_open"])
        self.assertFalse(state100["over_capacity"])

        # Decreases to 99 -> reopens
        with patch.object(sync_capacity, "get_active_subscriber_count", return_value=99):
            state99, _ = sync_capacity.compute_mailing_list_state("key", state100)
        self.assertTrue(state99["subscriptions_open"])

        # Over capacity 101 -> closed and flagged, never deletes
        with patch.object(sync_capacity, "get_active_subscriber_count", return_value=101):
            state101, _ = sync_capacity.compute_mailing_list_state("key", state99)
        self.assertFalse(state101["subscriptions_open"])
        self.assertTrue(state101["over_capacity"])

    def test_stale_near_capacity_fails_conservatively(self) -> None:
        prev = {"active_subscribers": 99, "subscriptions_open": True}
        with patch.object(
            sync_capacity,
            "get_active_subscriber_count",
            side_effect=buttondown_client.ButtondownError("timeout"),
        ):
            state, changed = sync_capacity.compute_mailing_list_state("key", prev)
        self.assertTrue(changed)
        self.assertTrue(state["stale"])
        self.assertFalse(state["subscriptions_open"])

    def test_missing_token_fails_safely(self) -> None:
        prev = {"active_subscribers": 10, "subscriptions_open": True}
        state, _ = sync_capacity.compute_mailing_list_state("", prev)
        self.assertTrue(state["stale"])
        self.assertTrue(state["subscriptions_open"])


class TestEmailSending(unittest.TestCase):
    def _setup_dirs(self, tmp: str) -> tuple[Path, Path, Path]:
        base = Path(tmp)
        wn = base / "_weeknotes"
        posts = base / "_posts"
        ledger = base / "_data" / "sent_emails.json"
        wn.mkdir()
        posts.mkdir()
        return wn, posts, ledger

    def test_dry_run_does_not_send_or_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wn, posts, ledger = self._setup_dirs(tmp)
            (wn / "2026-11-29-test.md").write_text(
                "---\nlayout: weeknote\ntitle: \"Test\"\ndate: 2026-11-29\nweeknote_id: \"weeknote-2026-11-29\"\nsend_email: true\n---\n\nHello.\n",
                encoding="utf-8",
            )
            # Unpublished note with send_email: true should be skipped
            (wn / "2026-11-30-unpublished.md").write_text(
                "---\nlayout: weeknote\ntitle: \"Unpublished\"\ndate: 2026-11-30\nweeknote_id: \"weeknote-2026-11-30\"\npublished: false\nsend_email: true\n---\n\nSkip me.\n",
                encoding="utf-8",
            )
            with patch.object(send_emails, "send_email") as mock_send:
                res = send_emails.process_sends(wn, posts, ledger, "key", production_enabled=False)
            mock_send.assert_not_called()
            self.assertEqual(res["dry_run"], ["weeknote:weeknote-2026-11-29"])
            self.assertFalse(ledger.exists())

    def test_one_send_guarantee_and_corrections_never_resend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wn, posts, ledger = self._setup_dirs(tmp)
            wn_file = wn / "2026-11-29-test.md"
            wn_file.write_text(
                "---\nlayout: weeknote\ntitle: \"Test\"\ndate: 2026-11-29\nweeknote_id: \"weeknote-2026-11-29\"\nsend_email: true\n---\n\nFirst text.\n",
                encoding="utf-8",
            )
            # News post WITHOUT email: true -> ignored; WITH email: true -> sent
            (posts / "2026-11-12-no-email.md").write_text(
                "---\nlayout: post\ntitle: \"Silent\"\ndate: 2026-11-12\n---\n\nSilent post.",
                encoding="utf-8",
            )
            (posts / "2026-12-01-release.md").write_text(
                "---\nlayout: post\ntitle: \"Release\"\ndate: 2026-12-01\nemail: true\n---\n\nBig news.\n\n<!-- more -->\n\nDetails.",
                encoding="utf-8",
            )

            with patch.object(send_emails, "send_email", return_value="bd_email_123") as mock_send:
                res1 = send_emails.process_sends(wn, posts, ledger, "key", production_enabled=True)
            self.assertEqual(mock_send.call_count, 2)
            self.assertEqual(len(res1["sent"]), 2)

            # Edit both files (corrections) and re-run -> MUST NOT resend
            wn_file.write_text(
                "---\nlayout: weeknote\ntitle: \"Test\"\ndate: 2026-11-29\nweeknote_id: \"weeknote-2026-11-29\"\nsend_email: true\n---\n\nCorrected text.\n",
                encoding="utf-8",
            )
            with patch.object(send_emails, "send_email", return_value="bd_email_999") as mock_send2:
                res2 = send_emails.process_sends(wn, posts, ledger, "key", production_enabled=True)
            mock_send2.assert_not_called()
            self.assertEqual(len(res2["skipped"]), 2)

    def test_clean_failure_retries_safely_ambiguous_blocks_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wn, posts, ledger = self._setup_dirs(tmp)
            (wn / "2026-11-29-test.md").write_text(
                "---\nlayout: weeknote\ntitle: \"Test\"\ndate: 2026-11-29\nweeknote_id: \"weeknote-2026-11-29\"\nsend_email: true\n---\n\nBody.\n",
                encoding="utf-8",
            )
            # Clean failure -> not recorded -> retry succeeds
            with patch.object(send_emails, "send_email", side_effect=buttondown_client.ButtondownError("HTTP 503")):
                res_fail = send_emails.process_sends(wn, posts, ledger, "key", production_enabled=True)
            self.assertEqual(res_fail["failed"], ["weeknote:weeknote-2026-11-29"])
            self.assertFalse(ledger.exists())

            # Ambiguous failure -> recorded as ambiguous -> retry skipped
            with patch.object(send_emails, "send_email", side_effect=buttondown_client.ButtondownAmbiguousError("timeout")):
                res_amb = send_emails.process_sends(wn, posts, ledger, "key", production_enabled=True)
            self.assertEqual(res_amb["failed"], ["weeknote:weeknote-2026-11-29"])
            data = json.loads(ledger.read_text(encoding="utf-8"))
            self.assertEqual(data["sent"]["weeknote:weeknote-2026-11-29"]["status"], "ambiguous")

            with patch.object(send_emails, "send_email") as mock_retry:
                res_retry = send_emails.process_sends(wn, posts, ledger, "key", production_enabled=True)
            mock_retry.assert_not_called()
            self.assertEqual(res_retry["skipped"], ["weeknote:weeknote-2026-11-29"])

    def test_news_post_with_category_generates_correct_canonical_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wn, posts, ledger = self._setup_dirs(tmp)
            (posts / "2026-11-12-librarycommons.md").write_text(
                "---\nlayout: post\ntitle: \"LibraryCommons\"\ndate: 2026-11-12\ncategories:\n  - News\nemail: true\n---\n\nSummary text.\n",
                encoding="utf-8",
            )
            items = send_emails.collect_eligible_items(wn, posts)
            self.assertEqual(len(items), 1)
            self.assertEqual(
                items[0]["canonical_url"],
                "https://www.librarieshacked.org/news/2026/11/12/librarycommons/",
            )

    def test_format_uk_date_graceful_on_empty(self) -> None:
        self.assertEqual(send_emails.format_uk_date(""), "")
        self.assertEqual(send_emails.format_uk_date("invalid-date"), "invalid-date")
        self.assertEqual(send_emails.format_uk_date("2026-11-29"), "29 November 2026")


if __name__ == "__main__":
    unittest.main()
