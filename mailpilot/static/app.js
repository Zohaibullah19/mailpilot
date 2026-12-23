const $ = id => document.getElementById(id);
let columns = [], rows = [], previewIdx = 0;

const SAMPLE = `name,email,company,invoice_no,amount,due_date
Ayesha Khan,ayesha@brightstudio.example.com,Bright Studio,INV-1042,"Rs. 45,000",5 Jan 2027
Bilal Ahmed,bilal@northpeak.example.com,NorthPeak Traders,INV-1043,"Rs. 78,500",7 Jan 2027
Sara Malik,sara@lumenlabs.example.com,Lumen Labs,INV-1044,"Rs. 32,000",9 Jan 2027
Ayesha Khan,ayesha@brightstudio.example.com,Bright Studio,INV-1042,"Rs. 45,000",5 Jan 2027
Omar Farooq,omar-at-cedarworks.example.com,CedarWorks,INV-1045,"Rs. 51,250",10 Jan 2027
Hina Tariq,hina@fernandco.example.com,Fern & Co,INV-1046,"Rs. 19,900",12 Jan 2027`;

function toast(msg) {
  const t = $('toast'); t.textContent = msg; t.hidden = false;
  setTimeout(() => t.hidden = true, 3400);
}
const esc = s => String(s ?? '').replace(/[&<>"]/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

async function loadContacts(file) {
  const fd = new FormData(); fd.append('file', file);
  const res = await fetch('/api/contacts', {method: 'POST', body: fd});
  const data = await res.json();
  if (!res.ok) return toast(data.error || 'Could not read that file');
  columns = data.columns; rows = data.rows; previewIdx = 0;
  renderContacts(data.counts); renderChips(); updatePreview();
  toast(`${data.counts.total} contacts loaded — ${data.counts.ok} ready to send`);
}

function renderContacts(counts) {
  $('contactStats').hidden = false;
  $('contactStats').innerHTML =
    `<div class="stat"><b>${counts.total}</b><span>contacts</span></div>
     <div class="stat ok"><b>${counts.ok}</b><span>ready</span></div>
     <div class="stat warn"><b>${counts.duplicate}</b><span>duplicates skipped</span></div>
     <div class="stat bad"><b>${counts.invalid}</b><span>invalid skipped</span></div>`;
  $('tableWrap').hidden = false;
  $('contactTable').querySelector('thead').innerHTML =
    '<tr>' + columns.map(c => `<th>${esc(c)}</th>`).join('') + '<th>status</th></tr>';
  $('contactTable').querySelector('tbody').innerHTML = rows.map(r =>
    '<tr>' + columns.map(c => `<td>${esc(r[c])}</td>`).join('') +
    `<td><span class="pill ${r._status}">${r._status}</span></td></tr>`).join('');
}

function renderChips() {
  $('chips').innerHTML = columns.map(c =>
    `<button type="button" class="chip" data-col="${esc(c)}">{{${esc(c)}}}</button>`).join('');
  document.querySelectorAll('.chip').forEach(chip => chip.onclick = () => {
    const body = $('body');
    body.setRangeText(`{{${chip.dataset.col}}}`, body.selectionStart, body.selectionEnd, 'end');
    body.focus(); updatePreview();
  });
}

async function updatePreview() {
  if (!rows.length) return;
  const okRows = rows.filter(r => r._status === 'ok');
  const list = okRows.length ? okRows : rows;
  previewIdx = ((previewIdx % list.length) + list.length) % list.length;
  const row = list[previewIdx];
  const res = await fetch('/api/preview', {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({row, subject: $('subject').value, body: $('body').value,
                          unsubscribe: $('unsubscribe').checked})});
  const msg = await res.json();
  $('previewFor').textContent = `contact ${previewIdx + 1} of ${list.length} ready`;
  $('previewSubject').textContent = msg.subject || '(no subject)';
  $('previewTo').textContent = 'To: ' + msg.to;
  $('previewBody').textContent = msg.body;
  $('previewWarn').hidden = !msg.missing.length;
  if (msg.missing.length)
    $('previewWarn').textContent = '⚠️ No data for: ' + msg.missing.map(m => '{{' + m + '}}').join(', ') +
      ' — those rows will be skipped.';
}

function payload(dryRun) {
  return {rows: rows.map(({_status, _reason, _row, ...r}) => r),
    subject: $('subject').value, body: $('body').value,
    unsubscribe: $('unsubscribe').checked,
    seconds_per_email: Number($('rate').value || 0),
    daily_cap: Number($('cap').value || 0), dry_run: dryRun};
}

async function runBatch(dryRun) {
  if (!rows.length) return toast('Load contacts first');
  if (!dryRun && !confirm('Send real emails now? A dry run first is strongly recommended.')) return;
  const res = await fetch('/api/send', {method: 'POST',
    headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload(dryRun))});
  const data = await res.json();
  if (!res.ok) return toast(data.error || 'Something went wrong');
  const c = data.counts;
  $('sendStats').hidden = false;
  $('sendStats').innerHTML =
    `<div class="stat ok"><b>${c.sent}</b><span>sent</span></div>
     <div class="stat"><b>${c.dry_run}</b><span>dry-run (nothing sent)</span></div>
     <div class="stat warn"><b>${c.skipped}</b><span>skipped</span></div>
     <div class="stat bad"><b>${c.failed}</b><span>failed</span></div>`;
  $('logWrap').hidden = false;
  $('logTable').querySelector('tbody').innerHTML = data.log.map(e =>
    `<tr><td>${e.row}</td><td>${esc(e.email)}</td>
     <td><span class="pill ${e.status}">${e.status.replace('_', ' ')}</span></td>
     <td>${esc(e.subject)}</td><td>${esc(e.detail)}</td></tr>`).join('');
  const btn = $('reportBtn');
  btn.href = '/api/report/' + data.report_id; btn.hidden = false;
  $('step-send').scrollIntoView({behavior: 'smooth'});
  toast(dryRun ? 'Dry run complete — nothing was sent' : 'Batch finished');
}

$('picker').addEventListener('change', e => e.target.files[0] && loadContacts(e.target.files[0]));
const dz = $('dropzone');
['dragover', 'dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => {
  e.preventDefault(); dz.classList.toggle('drag', ev === 'dragover');
  if (ev === 'drop' && e.dataTransfer.files[0]) loadContacts(e.dataTransfer.files[0]);
}));
$('sampleBtn').onclick = () =>
  loadContacts(new File([SAMPLE], 'sample-contacts.csv', {type: 'text/csv'}));
['subject', 'body', 'unsubscribe'].forEach(id =>
  $(id).addEventListener('input', updatePreview));
$('prevRow').onclick = () => { previewIdx--; updatePreview(); };
$('nextRow').onclick = () => { previewIdx++; updatePreview(); };
$('dryBtn').onclick = () => runBatch(true);
$('sendBtn').onclick = () => runBatch(false);
$('testBtn').onclick = async () => {
  const res = await fetch('/api/test-send', {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({to: $('testTo').value, subject: $('subject').value,
      body: $('body').value, row: rows.find(r => r._status === 'ok') || {}})});
  const data = await res.json();
  toast(data.detail);
};
