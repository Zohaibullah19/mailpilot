"""MailPilot core logic: contact parsing, templating, validation, sending.

Pure functions where possible so everything is unit-testable without a
network or a real SMTP server. Real sending only happens through
``send_batch`` with ``dry_run=False`` AND demo mode off.
"""
from __future__ import annotations

import csv
import io
import os
import re
import smtplib
import time
from dataclasses import dataclass, field
from email.message import EmailMessage

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([A-Za-z0-9_ ]+?)\s*\}\}")

DEFAULT_UNSUBSCRIBE = "Don't want these emails? Reply with UNSUBSCRIBE and we'll remove you."


def normalize_key(key: str) -> str:
    return re.sub(r"\s+", "_", str(key).strip().lower())


def validate_email(email: str) -> bool:
    return bool(EMAIL_RE.match((email or "").strip()))


def parse_contacts(data: bytes, filename: str = "contacts.csv") -> dict:
    """Parse CSV or XLSX bytes into {columns, rows}. Rows are dicts keyed by
    normalized column names; every value is a stripped string."""
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        rows_raw = _parse_xlsx(data)
    elif name.endswith(".csv") or name.endswith(".txt"):
        text = data.decode("utf-8-sig", errors="replace")
        rows_raw = list(csv.reader(io.StringIO(text)))
    else:
        raise ValueError("Unsupported file type. Upload a .csv or .xlsx file.")
    rows_raw = [r for r in rows_raw if any(str(c).strip() for c in r)]
    if not rows_raw:
        raise ValueError("The file is empty.")
    header = [normalize_key(c) for c in rows_raw[0]]
    if "email" not in header:
        raise ValueError("No 'email' column found. Your file needs at least name and email columns.")
    rows = []
    for raw in rows_raw[1:]:
        row = {header[i]: (str(raw[i]).strip() if i < len(raw) else "") for i in range(len(header))}
        rows.append(row)
    return {"columns": header, "rows": rows}


def _parse_xlsx(data: bytes):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover
        raise ValueError("Excel support needs openpyxl (pip install openpyxl).") from exc
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    return [[("" if c is None else c) for c in row] for row in ws.iter_rows(values_only=True)]


def analyze_contacts(rows: list[dict]) -> dict:
    """Tag each row ok / invalid / duplicate and return counts."""
    seen: dict[str, int] = {}
    analyzed = []
    counts = {"total": len(rows), "ok": 0, "invalid": 0, "duplicate": 0}
    for i, row in enumerate(rows):
        email = (row.get("email") or "").strip().lower()
        if not validate_email(email):
            status, reason = "invalid", "Invalid email address"
        elif email in seen:
            status, reason = "duplicate", f"Duplicate of row {seen[email] + 1}"
        else:
            status, reason = "ok", ""
            seen[email] = i
        counts[status] += 1
        analyzed.append({**row, "_status": status, "_reason": reason, "_row": i + 1})
    return {"rows": analyzed, "counts": counts}


def placeholders_in(template: str) -> list[str]:
    return sorted({normalize_key(m) for m in PLACEHOLDER_RE.findall(template or "")})


def render_template(template: str, row: dict) -> tuple[str, list[str]]:
    """Replace {{column}} placeholders from row. Returns (text, missing_keys)."""
    missing: list[str] = []

    def repl(match: re.Match) -> str:
        key = normalize_key(match.group(1))
        value = row.get(key, "")
        if value == "" and key not in row:
            missing.append(key)
            return match.group(0)
        return str(value)

    return PLACEHOLDER_RE.sub(repl, template or ""), sorted(set(missing))


def build_message(row: dict, subject_t: str, body_t: str, unsubscribe: bool = False,
                  unsubscribe_text: str = DEFAULT_UNSUBSCRIBE) -> dict:
    subject, miss_s = render_template(subject_t, row)
    body, miss_b = render_template(body_t, row)
    if unsubscribe:
        body = body.rstrip() + "\n\n—\n" + unsubscribe_text
    return {"to": (row.get("email") or "").strip(), "subject": subject, "body": body,
            "missing": sorted(set(miss_s + miss_b))}


@dataclass
class SmtpConfig:
    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    from_addr: str = ""
    use_tls: bool = True

    @classmethod
    def from_env(cls, env=None) -> "SmtpConfig":
        env = os.environ if env is None else env
        return cls(
            host=env.get("SMTP_HOST", ""),
            port=int(env.get("SMTP_PORT", "587") or 587),
            username=env.get("SMTP_USERNAME", ""),
            password=env.get("SMTP_PASSWORD", ""),
            from_addr=env.get("SMTP_FROM", "") or env.get("SMTP_USERNAME", ""),
            use_tls=env.get("SMTP_USE_TLS", "1") not in ("0", "false", "False"),
        )

    @property
    def configured(self) -> bool:
        return bool(self.host and self.from_addr)


def demo_mode(env=None) -> bool:
    env = os.environ if env is None else env
    return env.get("MAILPILOT_DEMO_MODE", "0") in ("1", "true", "True")


class RateLimiter:
    """Enforces a minimum gap between sends. Sleep/clock injectable for tests."""

    def __init__(self, seconds_per_email: float = 0, sleep=time.sleep, clock=time.monotonic):
        self.gap = max(0.0, float(seconds_per_email or 0))
        self.sleep, self.clock = sleep, clock
        self._last = None

    def wait(self):
        if self.gap <= 0:
            return
        now = self.clock()
        if self._last is not None:
            remaining = self.gap - (now - self._last)
            if remaining > 0:
                self.sleep(remaining)
                now = self.clock()
        self._last = now


@dataclass
class SendResult:
    log: list = field(default_factory=list)

    @property
    def counts(self) -> dict:
        c = {"sent": 0, "failed": 0, "skipped": 0, "dry_run": 0}
        for entry in self.log:
            c[entry["status"]] = c.get(entry["status"], 0) + 1
        return c

    def report_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["row", "email", "name", "status", "subject", "detail"])
        for e in self.log:
            writer.writerow([e["row"], e["email"], e.get("name", ""), e["status"],
                             e.get("subject", ""), e.get("detail", "")])
        return buf.getvalue()


def _default_smtp_factory(config: SmtpConfig):
    server = smtplib.SMTP(config.host, config.port, timeout=30)
    if config.use_tls:
        server.starttls()
    if config.username:
        server.login(config.username, config.password)
    return server


def send_batch(rows, subject_t, body_t, *, dry_run=True, demo=False, config=None,
               seconds_per_email=0, daily_cap=0, unsubscribe=False,
               smtp_factory=None, sleep=time.sleep, clock=time.monotonic) -> SendResult:
    """Send (or dry-run) one personalized email per valid, non-duplicate row.

    Safety: if ``demo`` is True, real sending is hard-disabled regardless of
    ``dry_run`` — every sendable row is reported as a dry run instead.
    """
    result = SendResult()
    analyzed = analyze_contacts(rows)["rows"]
    effective_dry = dry_run or demo
    limiter = RateLimiter(seconds_per_email, sleep=sleep, clock=clock)
    server = None
    sent_count = 0
    try:
        for row in analyzed:
            entry = {"row": row["_row"], "email": row.get("email", ""),
                     "name": row.get("name", ""), "subject": "", "detail": ""}
            if row["_status"] != "ok":
                entry.update(status="skipped", detail=row["_reason"])
                result.log.append(entry)
                continue
            if daily_cap and sent_count >= daily_cap:
                entry.update(status="skipped", detail=f"Daily cap of {daily_cap} reached")
                result.log.append(entry)
                continue
            msg = build_message(row, subject_t, body_t, unsubscribe=unsubscribe)
            entry["subject"] = msg["subject"]
            if msg["missing"]:
                entry.update(status="skipped",
                             detail="Missing data for: " + ", ".join(msg["missing"]))
                result.log.append(entry)
                continue
            if effective_dry:
                entry.update(status="dry_run",
                             detail="Demo mode: nothing was sent" if demo and not dry_run
                             else "Dry run: nothing was sent",
                             body=msg["body"])
                sent_count += 1
                result.log.append(entry)
                continue
            if config is None or not config.configured:
                entry.update(status="failed",
                             detail="SMTP is not configured (set SMTP_* in .env)")
                result.log.append(entry)
                continue
            try:
                limiter.wait()
                if server is None:
                    server = (smtp_factory or _default_smtp_factory)(config)
                email = EmailMessage()
                email["From"] = config.from_addr
                email["To"] = msg["to"]
                email["Subject"] = msg["subject"]
                email.set_content(msg["body"])
                server.send_message(email)
                entry.update(status="sent", detail="Delivered to SMTP server")
                sent_count += 1
            except Exception as exc:  # per-row failure must not kill the batch
                entry.update(status="failed", detail=f"{type(exc).__name__}: {exc}")
            result.log.append(entry)
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass
    return result


def send_test_email(to_addr, subject_t, body_t, sample_row, *, demo=False, config=None,
                    smtp_factory=None) -> dict:
    """Send one rendered sample to the user's own address (blocked in demo mode)."""
    if demo:
        return {"status": "dry_run", "detail": "Demo mode: test email was not sent"}
    if not validate_email(to_addr):
        return {"status": "failed", "detail": "Enter a valid test email address"}
    if config is None or not config.configured:
        return {"status": "failed", "detail": "SMTP is not configured (set SMTP_* in .env)"}
    msg = build_message({**sample_row, "email": to_addr}, subject_t, body_t)
    server = None
    try:
        server = (smtp_factory or _default_smtp_factory)(config)
        email = EmailMessage()
        email["From"] = config.from_addr
        email["To"] = to_addr
        email["Subject"] = "[MailPilot test] " + msg["subject"]
        email.set_content(msg["body"])
        server.send_message(email)
        return {"status": "sent", "detail": f"Test email sent to {to_addr}"}
    except Exception as exc:
        return {"status": "failed", "detail": f"{type(exc).__name__}: {exc}"}
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass
