# Libraries Hacked

Public website for [Libraries Hacked](https://www.librarieshacked.org), built with [Jekyll](https://jekyllrb.com/), the [Alembic](https://github.com/daviddarnes/alembic) theme, and GitHub Pages.

## Repository Layout

| Path | Purpose |
| :--- | :--- |
| `_posts/` | News and release posts (Jekyll blog) |
| `_weeknotes/` | Handwritten Weeknotes synced from `DaveBathnes/my-writings` |
| `_projects/` | Project metadata rendered on the homepage and `/projects/` |
| `_data/mailing_list.json` | Aggregate subscriber count for **The 100** (updated hourly) |
| `_data/sent_emails.json` | Durable send ledger preventing duplicate emails |
| `_includes/`, `_layouts/` | Site components and the minimal `weeknote` layout |
| `weeknotes/` | `/weeknotes/` index and `/weeknotes/feed.xml` Atom feed |
| `scripts/` | Zero-dependency Python scripts for Weeknotes sync, capacity, and Buttondown |
| `tests/` | Automated unit tests (mocked Buttondown API) |
| `docs/` | Setup guide ([PUBLISHING_SETUP.md](docs/PUBLISHING_SETUP.md)) and `my-writings` workflow |

## Publishing

### Weeknotes

1. Handwrite a note in reMarkable under `2. Libraries/Weeknotes`.
2. `writings-sync` pushes Markdown to `DaveBathnes/my-writings`, which automatically syncs into `_weeknotes/` and publishes to `/weeknotes/` and `/weeknotes/feed.xml`.
3. Add `SEND` on its own line at the end of the note when ready to email subscribers. Later handwriting edits update the website and RSS without resending.

### News

1. Add a Markdown post in `_posts/YYYY-MM-DD-slug.md` (with `<!-- more -->` after the lead summary).
2. Add `email: true` to front matter if it should be emailed to **The 100**.
3. Push to `main`. Later edits update the site without resending.

### Projects

Add or edit Markdown files in `_projects/`. Set `featured: true` and `order` to show a project on the homepage.

## Testing

Run the Python test suite locally (all Buttondown calls are mocked):

```bash
python -m unittest discover -s tests -v
```

For one-time Buttondown and GitHub configuration, see [docs/PUBLISHING_SETUP.md](docs/PUBLISHING_SETUP.md).

## Deployment & Licence

Changes pushed to `main` are built and deployed automatically by GitHub Pages.

- Theme: [Alembic](https://github.com/daviddarnes/alembic) (MIT Licence)
- Site content: [Creative Commons Attribution 4.0 Licence](https://creativecommons.org/licenses/by/4.0/)
