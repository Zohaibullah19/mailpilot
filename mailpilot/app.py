"""MailPilot Flask app. Contacts and templates live only in the browser /
request memory — nothing is stored on the server."""
from __future__ import annotations

import os
import uuid

from flask import Flask, jsonify, render_template, request, Response

from . import core

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_UPLOAD_MB", "10")) * 1024 * 1024

_reports: dict[str, str] = {}


@app.get("/health")
def health():
    return jsonify(status="ok", demo_mode=core.demo_mode())


@app.get("/")
def index():
    return render_template("index.html", demo_mode=core.demo_mode(),
                           smtp_configured=core.SmtpConfig.from_env().configured)


@app.post("/api/contacts")
def upload_contacts():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="Choose a .csv or .xlsx contacts file first."), 400
    try:
        parsed = core.parse_contacts(f.read(), f.filename)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    analyzed = core.analyze_contacts(parsed["rows"])
    return jsonify(columns=parsed["columns"], rows=analyzed["rows"],
                   counts=analyzed["counts"])


@app.post("/api/preview")
def preview():
    data = request.get_json(force=True)
    row = data.get("row") or {}
    msg = core.build_message(row, data.get("subject", ""), data.get("body", ""),
                             unsubscribe=bool(data.get("unsubscribe")))
    return jsonify(msg)


def _batch_args(data):
    return dict(
        rows=data.get("rows") or [],
        subject_t=data.get("subject", ""),
        body_t=data.get("body", ""),
        seconds_per_email=float(data.get("seconds_per_email") or 0),
        daily_cap=int(data.get("daily_cap") or 0),
        unsubscribe=bool(data.get("unsubscribe")),
    )


@app.post("/api/send")
def send():
    data = request.get_json(force=True)
    if not data.get("rows"):
        return jsonify(error="Upload contacts first."), 400
    if not (data.get("subject") or "").strip() or not (data.get("body") or "").strip():
        return jsonify(error="Write a subject and body template first."), 400
    result = core.send_batch(**_batch_args(data), dry_run=bool(data.get("dry_run", True)),
                             demo=core.demo_mode(), config=core.SmtpConfig.from_env())
    report_id = uuid.uuid4().hex[:12]
    _reports[report_id] = result.report_csv()
    if len(_reports) > 20:
        _reports.pop(next(iter(_reports)))
    return jsonify(log=result.log, counts=result.counts, report_id=report_id,
                   demo_mode=core.demo_mode())


@app.post("/api/test-send")
def test_send():
    data = request.get_json(force=True)
    result = core.send_test_email(data.get("to", ""), data.get("subject", ""),
                                  data.get("body", ""), data.get("row") or {},
                                  demo=core.demo_mode(),
                                  config=core.SmtpConfig.from_env())
    return jsonify(result)


@app.get("/api/report/<report_id>")
def report(report_id):
    csv_text = _reports.get(report_id)
    if csv_text is None:
        return jsonify(error="Report expired — run the batch again."), 404
    return Response(csv_text, mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=mailpilot-report.csv"})
