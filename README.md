# MailPilot

Send the same email to a hundred clients — personalized for each one —
from your own mailbox, with a dry run first so nothing goes out by mistake.

![MailPilot contacts screen](docs/screenshot-home.png)

## Why

Small businesses and freelancers send the same follow-up, offer or invoice
reminder to client after client, one copy-paste at a time. Mail-merge tools
that fix this are usually paid, and handing your client list to a bulk-email
platform isn't always what you want. MailPilot is a small self-hostable tool:
upload your contacts, write one template, preview every personalized email,
dry-run the whole batch, then send through your own SMTP account at a safe
pace.

## Features

- **CSV and Excel contacts** — `name`, `email` plus any custom columns
  (company, invoice number, amount, city…)
- **Duplicate & invalid detection** — flagged before anything sends, with
  clear per-row status
- **Template placeholders** — `{{name}}`, `{{company}}`, any column; click a
  chip to insert, live preview per contact with Prev/Next
- **Dry-run mode (default)** — shows exactly what would go out, sends nothing
- **Test send to yourself** before the real batch
- **Rate limit + daily cap** — e.g. one email every 5 seconds, max 200/day,
  so your mailbox doesn't get flagged
- **Send log + downloadable CSV report** — sent / failed / skipped per row
- **Optional unsubscribe line**
- **Private by design** — contacts are processed in memory and never stored;
  SMTP credentials come only from your local `.env`

![Template with live preview](docs/screenshot-template.png)

![Dry-run results and send log](docs/screenshot-dryrun.png)

## Tech stack

Python · Flask · openpyxl (Excel) · vanilla JS single-page UI · pytest

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env     # fill in your SMTP settings (Gmail: use an App Password)
python run.py            # http://127.0.0.1:5000
```

Try it with `sample_data/sample-contacts.csv` (fictional `example.com`
addresses — it deliberately includes one duplicate and one invalid row), or
click **Load sample contacts** in the app. Start with a dry run, send a test
to yourself, then send for real.

Only email people who expect to hear from you, and respect your provider's
sending limits — the rate limit and daily cap help, but they don't replace
good practice.

## Tests

```bash
pip install pytest
python -m pytest tests -q
```

21 tests cover CSV/Excel parsing, validation and deduplication, template
rendering (including missing data), dry-run, the demo-mode safety switch,
rate limiting, daily caps, mocked SMTP sending and failures, the CSV report,
and the HTTP API.

## Deploy

`render.yaml` is included for a free Render web service. Two honest notes:

- Free hosting **sleeps when idle**, so the first request after a quiet spell
  takes a few seconds to wake.
- The public demo is **dry-run only**: `MAILPILOT_DEMO_MODE=1` hard-disables
  real SMTP sending on the server, whatever the UI asks for. To actually send
  email, run MailPilot locally (or on your own server) with your SMTP
  settings in `.env` and demo mode off.

## License

MIT — see [LICENSE](LICENSE). Built by Zohaib Ullah, Full-Stack Developer.
