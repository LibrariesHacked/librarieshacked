# Libraries Hacked Publishing & "The 100" Setup

## Architecture

- **Weeknotes**: Handwriting -> `writings-sync` -> `DaveBathnes/my-writings` (`Markdown/reMarkable/2. Libraries/Weeknotes/`) -> GitHub Action -> `LibrariesHacked/librarieshacked` (`_weeknotes/`) -> `/weeknotes/` and `/weeknotes/feed.xml` when `Published` is at the end, and Buttondown (`The 100`) when `Send` or `SEND` is at the end.
- **News**: `_posts/*.md` in `LibrariesHacked/librarieshacked` -> website + `/feed.xml`, and Buttondown (`The 100`) when `email: true` is in front matter.
- **The 100 Capacity**: Hourly GitHub Action checks Buttondown `GET /v1/subscribers?type=regular` count only, updates `_data/mailing_list.json` if changed, and opens/closes the homepage form automatically.

## Annual Renewal (Deliberately Omitted in v1)

Annual reconfirmation is deliberately omitted because Buttondown's free tier does not include Automations/Surveys/reply-body webhooks, and adding a custom confirmation endpoint/database would violate the zero-infrastructure, zero-cost design. Subscribers leave via the standard unsubscribe link in every email.

## Capacity Race Condition

Buttondown has no native "reject 101st signup" setting on the free tier. Between hourly syncs (or simultaneous submissions at 99), 101 subscribers could occur. The sync flags `over_capacity: true` without removing anyone, and closes the form immediately.

## One-Time Buttondown Setup

1. Create a free Buttondown account (username e.g. `librarieshacked`; update `buttondown_username` in `_config.yml` if different).
2. Set sender name (`Libraries Hacked`) and sending address (`info@librarieshacked.org`), and verify your domain's SPF/DKIM DNS records in Buttondown Settings.
3. Enable **Double Opt-In** in Buttondown Settings -> Subscribers.
4. Disable **Open tracking** and **Click tracking** in Buttondown Settings -> Analytics.
5. Verify the default unsubscribe footer is enabled.
6. Copy your API key from Buttondown Settings -> API.

## One-Time GitHub Setup

1. In `LibrariesHacked/librarieshacked` -> Settings -> Secrets and variables -> Actions:
   - Secret `BUTTONDOWN_API_KEY`: your Buttondown API key.
   - Variable `PRODUCTION_EMAIL_ENABLED`: set to `false` initially (dry-run mode).
2. Create a Fine-Grained Personal Access Token (or GitHub App) scoped **only** to `LibrariesHacked/librarieshacked` with **Contents: Read and write** permission.
3. In `DaveBathnes/my-writings`:
   - Add Secret `LIBRARIESHACKED_SYNC_TOKEN` with that token.
   - Copy `docs/my-writings-sync-weeknotes.yml` to `.github/workflows/sync-weeknotes.yml`.

## Controlled Production Activation

1. Keep `PRODUCTION_EMAIL_ENABLED` = `false` and push a test Weeknote (or run `Send Eligible Emails` workflow manually) to verify dry-run logs.
2. Subscribe only your own test email to Buttondown, set `PRODUCTION_EMAIL_ENABLED` = `true`, and trigger one real test send.
3. Verify the email, canonical link, unsubscribe link, and `_data/sent_emails.json` commit.
