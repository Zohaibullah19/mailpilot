import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from mailpilot import core
from mailpilot.app import app

CSV = (b"name,email,company,invoice_no\n"
       b"Ayesha Khan,ayesha@brightstudio.example.com,Bright Studio,INV-1\n"
       b"Bilal Ahmed,bilal@northpeak.example.com,NorthPeak,INV-2\n"
       b"Ayesha Again,AYESHA@brightstudio.example.com,Bright Studio,INV-3\n"
       b"Omar,omar-at-cedarworks.example.com,CedarWorks,INV-4\n")


def rows():
    return core.parse_contacts(CSV, "contacts.csv")["rows"]


class FakeSMTP:
    def __init__(self):
        self.sent = []
        self.quit_called = False

    def send_message(self, msg):
        self.sent.append(msg)

    def quit(self):
        self.quit_called = True


def fake_config():
    return core.SmtpConfig(host="smtp.example.com", username="u",
                           password="p", from_addr="me@example.com")


# --- parsing ---------------------------------------------------------------
def test_parse_csv_columns_and_rows():
    parsed = core.parse_contacts(CSV, "contacts.csv")
    assert parsed["columns"] == ["name", "email", "company", "invoice_no"]
    assert len(parsed["rows"]) == 4
    assert parsed["rows"][0]["company"] == "Bright Studio"


def test_parse_xlsx():
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(["Name", "Email", "Company"])
    ws.append(["Sara Malik", "sara@lumenlabs.example.com", "Lumen Labs"])
    buf = io.BytesIO(); wb.save(buf)
    parsed = core.parse_contacts(buf.getvalue(), "contacts.xlsx")
    assert parsed["rows"][0]["email"] == "sara@lumenlabs.example.com"


def test_parse_requires_email_column():
    try:
        core.parse_contacts(b"name,company\nAyesha,Bright\n", "x.csv")
        assert False, "should have raised"
    except ValueError as exc:
        assert "email" in str(exc)


# --- validation / dedup ------------------------------------------------------
def test_validation_and_dedup_counts():
    result = core.analyze_contacts(rows())
    assert result["counts"] == {"total": 4, "ok": 2, "invalid": 1, "duplicate": 1}
    statuses = [r["_status"] for r in result["rows"]]
    assert statuses == ["ok", "ok", "duplicate", "invalid"]


def test_validate_email():
    assert core.validate_email("a@b.example.com")
    assert not core.validate_email("a-at-b.example.com")
    assert not core.validate_email("a@b")
    assert not core.validate_email("")


# --- templating --------------------------------------------------------------
def test_render_template_placeholders():
    text, missing = core.render_template(
        "Hi {{name}} at {{ company }} ({{invoice_no}})", rows()[0])
    assert text == "Hi Ayesha Khan at Bright Studio (INV-1)"
    assert missing == []


def test_render_template_reports_missing():
    text, missing = core.render_template("Hi {{name}}, {{city}}", rows()[0])
    assert missing == ["city"]
    assert "{{city}}" in text


def test_build_message_unsubscribe_line():
    msg = core.build_message(rows()[0], "Hi {{name}}", "Body", unsubscribe=True)
    assert msg["subject"] == "Hi Ayesha Khan"
    assert "UNSUBSCRIBE" in msg["body"]


# --- dry run / demo safety -----------------------------------------------------
def test_dry_run_sends_nothing():
    fake = FakeSMTP()
    result = core.send_batch(rows(), "Hi {{name}}", "Invoice {{invoice_no}}",
                             dry_run=True, smtp_factory=lambda c: fake)
    assert fake.sent == []
    assert result.counts == {"sent": 0, "failed": 0, "skipped": 2, "dry_run": 2}
    assert "INV-1" in result.log[0]["body"]


def test_demo_mode_hard_disables_real_sending():
    fake = FakeSMTP()
    result = core.send_batch(rows(), "Hi {{name}}", "Body", dry_run=False,
                             demo=True, config=fake_config(),
                             smtp_factory=lambda c: fake)
    assert fake.sent == []
    assert result.counts["dry_run"] == 2 and result.counts["sent"] == 0


def test_missing_placeholder_row_is_skipped():
    result = core.send_batch(rows(), "Hi {{name}}", "City: {{city}}", dry_run=True)
    assert result.counts["skipped"] == 4  # 2 invalid/dup + 2 missing data


# --- real send with mocked SMTP ------------------------------------------------
def test_real_send_uses_smtp_and_logs():
    fake = FakeSMTP()
    result = core.send_batch(rows(), "Hi {{name}}", "Invoice {{invoice_no}}",
                             dry_run=False, config=fake_config(),
                             smtp_factory=lambda c: fake)
    assert result.counts["sent"] == 2
    assert len(fake.sent) == 2 and fake.quit_called
    assert fake.sent[0]["To"] == "ayesha@brightstudio.example.com"
    assert fake.sent[0]["Subject"] == "Hi Ayesha Khan"


def test_smtp_failure_is_logged_not_raised():
    class Boom(FakeSMTP):
        def send_message(self, msg):
            raise OSError("connection refused")
    result = core.send_batch(rows(), "Hi", "Body", dry_run=False,
                             config=fake_config(), smtp_factory=lambda c: Boom())
    assert result.counts["failed"] == 2
    assert "connection refused" in result.log[0]["detail"]


def test_daily_cap_skips_extra_rows():
    fake = FakeSMTP()
    result = core.send_batch(rows(), "Hi", "Body", dry_run=False, daily_cap=1,
                             config=fake_config(), smtp_factory=lambda c: fake)
    assert result.counts["sent"] == 1
    assert any("Daily cap" in e["detail"] for e in result.log)


def test_unconfigured_smtp_fails_cleanly():
    result = core.send_batch(rows(), "Hi", "Body", dry_run=False,
                             config=core.SmtpConfig())
    assert result.counts["failed"] == 2


# --- rate limiter ---------------------------------------------------------------
def test_rate_limiter_waits_between_sends():
    sleeps, now = [], [100.0]
    limiter = core.RateLimiter(5, sleep=lambda s: sleeps.append(s),
                               clock=lambda: now[0])
    limiter.wait()               # first send: no wait
    now[0] += 2                  # only 2s passed
    limiter.wait()               # must wait the remaining 3s
    assert sleeps == [3.0]


def test_rate_limiter_zero_gap_never_sleeps():
    limiter = core.RateLimiter(0, sleep=lambda s: (_ for _ in ()).throw(AssertionError))
    limiter.wait(); limiter.wait()


# --- report + config -------------------------------------------------------------
def test_report_csv_contents():
    result = core.send_batch(rows(), "Hi {{name}}", "Body", dry_run=True)
    report = result.report_csv()
    assert report.splitlines()[0] == "row,email,name,status,subject,detail"
    assert "dry_run" in report and "duplicate" not in report.splitlines()[1]


def test_smtp_config_from_env():
    cfg = core.SmtpConfig.from_env({"SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587",
                                    "SMTP_USERNAME": "me@gmail.com",
                                    "SMTP_PASSWORD": "app-password"})
    assert cfg.configured and cfg.from_addr == "me@gmail.com" and cfg.use_tls


def test_test_send_blocked_in_demo():
    out = core.send_test_email("me@example.com", "Hi", "Body", {}, demo=True)
    assert out["status"] == "dry_run"


# --- API -------------------------------------------------------------------------
def test_api_contacts_and_dry_run(monkeypatch):
    monkeypatch.setenv("MAILPILOT_DEMO_MODE", "1")
    client = app.test_client()
    assert client.get("/health").get_json()["demo_mode"] is True
    up = client.post("/api/contacts",
                     data={"file": (io.BytesIO(CSV), "contacts.csv")},
                     content_type="multipart/form-data")
    assert up.status_code == 200
    data = up.get_json()
    assert data["counts"]["ok"] == 2
    send = client.post("/api/send", json={
        "rows": [{k: v for k, v in r.items() if not k.startswith("_")}
                 for r in data["rows"]],
        "subject": "Hi {{name}}", "body": "Invoice {{invoice_no}}",
        "dry_run": False})  # even asking for real send, demo forces dry run
    assert send.get_json()["counts"]["sent"] == 0
    assert send.get_json()["counts"]["dry_run"] == 2
    report = client.get("/api/report/" + send.get_json()["report_id"])
    assert report.status_code == 200 and b"dry_run" in report.data
