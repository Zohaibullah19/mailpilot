# MailPilot: social post drafts

Attach `docs/mailpilot-demo.mp4`. Repo: https://github.com/Zohaibullah19/mailpilot

## LinkedIn post

Sending the same invoice reminder to 100 clients, one copy-paste at a time? 📧

That was the problem I picked for today's build. Mail-merge tools exist, but they're usually paid — and not everyone wants to hand their client list to a bulk-email platform.

So I built **MailPilot** — personal bulk email from your own mailbox, with a dry run first. ✈️

What it does:
1️⃣ Upload contacts from CSV or Excel — name, email, plus any custom columns
2️⃣ Duplicates and invalid addresses are flagged before anything sends
3️⃣ Write one template with {{name}}, {{company}} placeholders and preview every personalized email live
4️⃣ Dry-run the whole batch to see exactly what would go out — sending nothing
5️⃣ Test-send to yourself, then send for real through your own SMTP

Safety I focused on:
✅ Rate limit (e.g. one email every 5 seconds) and a daily cap, so your mailbox doesn't get flagged
✅ Send log with sent / failed / skipped per row, plus a downloadable CSV report
✅ Optional unsubscribe line
✅ Contacts processed in memory, never stored; SMTP credentials only from a local .env file
✅ 21 automated tests, including mocked SMTP

🛠️ Tech stack: Python · Flask · openpyxl

Honest note: the public demo is dry-run only by design — real sending is hard-disabled there, and free hosting sleeps when idle, so the first load can take a few seconds. Run it locally with your own SMTP settings to send for real.

🎥 Demo in the video below
💻 Code (MIT licensed): https://github.com/Zohaibullah19/mailpilot

Day 4 of building one small tool a day that solves a real business problem. Before MailPilot: InvoiceFlow, UptimeGuard and PDFKit Pro.

What repetitive task eats your time? Tell me in the comments — it might be tomorrow's build. 👇

#Python #Flask #WebDevelopment #OpenSource #Automation #SmallBusiness #FullStackDeveloper #buildinpublic

## X post

Still copy-pasting the same email to every client? 📧

I built MailPilot: upload CSV/Excel contacts, write one {{name}} template, preview each email, dry-run the batch, then send via your own SMTP — rate-limited, with a full send log.

Python · Flask · open source 👇
https://github.com/Zohaibullah19/mailpilot

#buildinpublic #Python
