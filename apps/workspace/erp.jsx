import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {AgentActions} from './actions.jsx';

const session = () => window.aadhiSession;
const inr = new Intl.NumberFormat('en-IN', {maximumFractionDigits: 0});
const money = (value, currency = 'INR') => value == null ? '—'
  : currency === 'INR' ? (value < 0 ? '-₹' : '₹') + inr.format(Math.abs(value))
  : new Intl.NumberFormat('en-IN', {style: 'currency', currency, maximumFractionDigits: 0}).format(value);
const number = value => value == null ? '—' : inr.format(value);
const pct = value => value == null ? '—' : value.toFixed(1).replace(/\.0$/, '') + '%';
const label = value => String(value).replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());

const QUESTIONS = [
  'Which invoices should we hold before this week’s payment run?',
  'What should we reorder this week, and from which vendor?',
  'Which suppliers are hurting our delivery performance?',
  'Give me the month-end procurement and inventory summary.',
];

const TABLES = {
  vendors: ['vendor_id', 'name', 'category', 'payment_terms_days'],
  items: ['sku', 'description', 'category', 'unit', 'unit_cost', 'on_hand', 'counted', 'reorder_point', 'reorder_qty', 'lead_time_days', 'preferred_vendor'],
  po_lines: ['po_number', 'line', 'vendor_id', 'sku', 'qty_ordered', 'unit_price', 'order_date', 'promised_date'],
  receipts: ['receipt_id', 'po_number', 'line', 'qty_received', 'received_date'],
  invoice_lines: ['invoice_number', 'vendor_id', 'po_number', 'line', 'qty_invoiced', 'unit_price', 'invoice_date'],
};
const TABLE_NAMES = {vendors: 'Vendors', items: 'Items and stock', po_lines: 'Purchase-order lines', receipts: 'Goods receipts', invoice_lines: 'Invoice lines'};
const REQUIRED = new Set(['vendors', 'items', 'po_lines']);

const CHECKS = [
  ['Verify the approved dataset', 'Confirms the data matches the fingerprint approved in this plan.'],
  ['Purchase orders and receipts', 'Outstanding quantities, partial and over-receipts, overdue lines.'],
  ['Invoice three-way match', 'Invoice against purchase order and goods receipt: quantity, price (2% tolerance), duplicates.'],
  ['Stock and replenishment', 'Count variance, items at reorder point, quantities net of incoming supply.'],
  ['Vendor performance', 'On-time delivery, overdue lines and invoice exceptions per vendor.'],
  ['Executive summary', 'Answers your question using only the computed figures.'],
];

function parseCsv(text) {
  const rows = [];
  let row = [], field = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ',') { row.push(field); field = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(field); field = '';
      if (row.some(v => v.trim())) rows.push(row);
      row = [];
    } else field += c;
  }
  row.push(field);
  if (row.some(v => v.trim())) rows.push(row);
  if (!rows.length) return [];
  const header = rows[0].map(h => h.trim().toLowerCase().replace(/^\ufeff/, ''));
  return rows.slice(1).map(values => Object.fromEntries(header.map((h, i) => [h, (values[i] ?? '').trim()])));
}

function toCsv(columns, rows) {
  const cell = value => {
    const text = value == null ? '' : Array.isArray(value) ? value.join('; ') : String(value);
    return /[",\n]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text;
  };
  return [columns.map(c => c[0]).join(','), ...rows.map(r => columns.map(([key]) => cell(r[key])).join(','))].join('\n');
}

function download(name, content, type = 'text/csv') {
  const url = URL.createObjectURL(new Blob([content], {type}));
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Badge({tone, children}) {
  return <span className="erp-badge" data-tone={tone}>{children}</span>;
}

const STATUS_TONE = {
  matched: 'good', complete: 'good', healthy: 'good', exception: 'bad', overdue: 'bad', stock_out: 'bad',
  over_received: 'warn', partially_received: 'info', open: 'info', below_reorder_point: 'warn',
  high: 'bad', medium: 'warn', low: 'info',
};

function DataTable({caption, columns, rows, empty, fileName, currency, selectable}) {
  const [query, setQuery] = useState('');
  const visible = rows.filter(r => !query || JSON.stringify(r).toLowerCase().includes(query.toLowerCase()));
  const render = (column, row) => {
    const [key, , kind] = column;
    const value = row[key];
    if (kind === 'money') return money(value, currency);
    if (kind === 'number') return number(value);
    if (kind === 'pct') return pct(value);
    if (kind === 'status') return <Badge tone={STATUS_TONE[value] || 'info'}>{label(value)}</Badge>;
    if (kind === 'issues') return value?.length ? <ul className="erp-issues">{value.map(v => <li key={v}>{v}</li>)}</ul> : '—';
    return value ?? '—';
  };
  return <div className="erp-table-block">
    <div className="erp-table-tools">
      <label>Filter {caption.toLowerCase()}<input type="search" value={query} placeholder="Search" onChange={e => setQuery(e.target.value)} /></label>
      <button type="button" onClick={() => download(fileName, toCsv(columns, visible))}>Export CSV</button>
    </div>
    <div className="erp-table-scroll" tabIndex={0} role="region" aria-label={caption}>
      <table className="erp-table">
        <caption className="visually-hidden">{caption}</caption>
        <thead><tr>{selectable && <th scope="col"><span className="visually-hidden">Select</span></th>}{columns.map(([key, title, kind]) => <th scope="col" key={key} data-kind={kind}>{title}</th>)}</tr></thead>
        <tbody>
          {visible.map((row, index) => <tr key={index}>
            {selectable && <td>{selectable(row)}</td>}
            {columns.map(column => <td key={column[0]} data-kind={column[2]}>{render(column, row)}</td>)}
          </tr>)}
          {!visible.length && <tr><td colSpan={columns.length + (selectable ? 1 : 0)}>{empty}</td></tr>}
        </tbody>
      </table>
    </div>
    <p className="erp-table-count">{visible.length} of {rows.length} rows</p>
  </div>;
}

function ImportPanel({onImported, onClose}) {
  const [files, setFiles] = useState({});
  const [meta, setMeta] = useState({name: '', company: '', as_of: new Date().toISOString().slice(0, 10)});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function readFile(table, file) {
    if (!file) return setFiles(current => { const next = {...current}; delete next[table]; return next; });
    if (file.size > 900000) return setError(TABLE_NAMES[table] + ' file is larger than 900 KB.');
    const rows = parseCsv(await file.text());
    const missing = TABLES[table].filter(c => !['counted', 'preferred_vendor'].includes(c) && rows.length && !(c in rows[0]));
    setError(missing.length ? `${TABLE_NAMES[table]} is missing columns: ${missing.join(', ')}` : '');
    setFiles(current => ({...current, [table]: {name: file.name, rows}}));
  }
  async function submit(event) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      const data = {company: meta.company || meta.name, as_of: meta.as_of, currency: 'INR'};
      for (const table of Object.keys(TABLES)) data[table] = files[table]?.rows || [];
      const result = await session().api('tenants/' + encodeURIComponent(session().tenant()) + '/erp/datasets', 'POST', {name: meta.name, data});
      onImported(result);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  return <form className="erp-import" onSubmit={submit} aria-labelledby="erp-import-title">
    <div className="erp-section-head"><h3 id="erp-import-title">Import your ERP data</h3><button type="button" onClick={onClose}>Cancel</button></div>
    <p>Upload CSV exports from Tally, SAP, Oracle, Zoho or any ERP. Vendors, items and purchase-order lines are required. Download a template to see the columns.</p>
    <div className="erp-import-meta">
      <label>Dataset name<input required maxLength={120} value={meta.name} onChange={e => setMeta({...meta, name: e.target.value})} placeholder="e.g. December close – Plant 1" /></label>
      <label>Company<input maxLength={200} value={meta.company} onChange={e => setMeta({...meta, company: e.target.value})} /></label>
      <label>Position as of<input type="date" required value={meta.as_of} onChange={e => setMeta({...meta, as_of: e.target.value})} /></label>
    </div>
    <div className="erp-import-files">
      {Object.entries(TABLES).map(([table, columns]) => <div className="erp-file" key={table}>
        <label>{TABLE_NAMES[table]}{REQUIRED.has(table) ? ' (required)' : ' (optional)'}
          <input type="file" accept=".csv,text/csv" onChange={e => readFile(table, e.target.files[0])} />
        </label>
        <small>{files[table] ? `${files[table].rows.length} rows from ${files[table].name}` : columns.join(', ')}</small>
        <button type="button" className="erp-link-button" onClick={() => download(table + '-template.csv', columns.join(',') + '\n')}>Download template</button>
      </div>)}
    </div>
    {error && <p role="alert" className="erp-error">{error}</p>}
    <button type="submit" className="erp-primary" disabled={busy || [...REQUIRED].some(t => !files[t]?.rows.length)}>{busy ? 'Validating…' : 'Validate and save dataset'}</button>
  </form>;
}

function Kpis({review}) {
  const k = review.kpis, c = review.currency;
  const tiles = [
    ['Open purchase orders', money(k.open_po_value, c), `${k.open_po_lines} lines outstanding`, 'info'],
    ['Overdue deliveries', number(k.overdue_lines), `${money(k.overdue_value, c)} still open`, k.overdue_lines ? 'bad' : 'good'],
    ['Payments at risk', money(k.amount_at_risk, c), `${k.invoice_exceptions} invoice lines failed the match`, k.invoice_exceptions ? 'bad' : 'good'],
    ['Items to replenish', number(k.items_below_reorder), `${money(k.reorder_value, c)} recommended`, k.items_below_reorder ? 'warn' : 'good'],
    ['On-time delivery', pct(k.on_time_pct), 'Lines due to date', k.on_time_pct != null && k.on_time_pct < 85 ? 'warn' : 'good'],
    ['Stock value', money(k.stock_value, c), `Count variance ${money(k.stock_variance_value, c)}`, 'info'],
  ];
  return <div className="erp-kpis">{tiles.map(([title, value, note, tone]) =>
    <article key={title} data-tone={tone}><p>{title}</p><strong>{value}</strong><small>{note}</small></article>)}</div>;
}

function SpendChart({review}) {
  const rows = review.spend_by_category;
  const max = Math.max(...rows.map(r => r.value), 1);
  return <div className="erp-chart" role="list" aria-label="Purchase value by category">
    {rows.map(r => <div className="erp-bar" role="listitem" key={r.category}>
      <span>{r.category}</span>
      <span className="erp-bar-track"><span className="erp-bar-fill" style={{width: Math.max(2, 100 * r.value / max) + '%'}} /></span>
      <strong>{money(r.value, review.currency)}</strong>
    </div>)}
  </div>;
}

function Results({review, run, canManage, requisitions, onRequisitions}) {
  const [tab, setTab] = useState('actions');
  const [selected, setSelected] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const c = review.currency;
  const raised = new Set(requisitions.filter(r => r.run_id === run.id).map(r => r.sku));
  const tabs = [
    ['actions', 'Recommended actions', review.actions.length],
    ['invoices', 'Invoice match', review.kpis.invoice_exceptions],
    ['orders', 'Purchase orders', review.kpis.overdue_lines],
    ['reorders', 'Replenishment', review.reorders.length],
    ['inventory', 'Inventory', review.inventory.length],
    ['vendors', 'Vendors', review.vendors.length],
  ];
  async function approve() {
    setBusy(true); setMessage('');
    try {
      const result = await session().api(`tenants/${encodeURIComponent(session().tenant())}/erp/runs/${run.id}/requisitions`, 'POST', {skus: [...selected]});
      setMessage(`${result.created.length} purchase requisition${result.created.length === 1 ? '' : 's'} approved and recorded.`);
      setSelected(new Set());
      onRequisitions(result.requisitions);
    } catch (e) { setMessage(e.message); }
    finally { setBusy(false); }
  }
  const toggle = sku => setSelected(current => { const next = new Set(current); next.has(sku) ? next.delete(sku) : next.add(sku); return next; });
  return <section className="erp-results" aria-labelledby="erp-results-title">
    <div className="erp-section-head">
      <div><h2 id="erp-results-title">Operations review: {review.company}</h2>
        <p className="erp-muted">Position as of {review.as_of} · run {run.id.slice(0, 8)} · read-only analysis, nothing was changed in your ERP</p></div>
      <button type="button" onClick={() => download(`erp-review-${review.as_of}.json`, JSON.stringify(review, null, 2), 'application/json')}>Download full report</button>
    </div>
    <article className="erp-summary">
      <div className="erp-summary-head"><h3>Agent summary</h3><Badge tone={review.summary?.generated_by === 'model' ? 'ai' : 'info'}>{review.summary?.generated_by === 'model' ? 'Written by AI from computed figures' : 'Rules-based summary'}</Badge></div>
      {review.question && <p className="erp-question">“{review.question}”</p>}
      <p>{review.summary?.text}</p>
    </article>
    <Kpis review={review} />
    <div className="erp-tabs" role="tablist" aria-label="Review sections">
      {tabs.map(([id, title, count]) => <button key={id} role="tab" type="button" id={'erp-tab-' + id} aria-selected={tab === id} aria-controls={'erp-panel-' + id} onClick={() => setTab(id)}>{title}<span>{count}</span></button>)}
    </div>
    <div role="tabpanel" id={'erp-panel-' + tab} aria-labelledby={'erp-tab-' + tab} className="erp-panel">
      {tab === 'actions' && <>
        <ol className="erp-actions">{review.actions.map((a, i) => <li key={i}><Badge tone={STATUS_TONE[a.priority]}>{label(a.priority)}</Badge><div><strong>{a.title}</strong><p>{a.detail}</p></div></li>)}</ol>
        {!review.actions.length && <p>No actions needed. Everything matched.</p>}
        <h3>Purchase value by category</h3>
        <SpendChart review={review} />
      </>}
      {tab === 'invoices' && <DataTable caption="Invoice three-way match" currency={c} fileName="invoice-match.csv" empty="No invoice lines in this dataset." rows={review.invoices}
        columns={[['invoice_number', 'Invoice'], ['vendor', 'Vendor'], ['po_number', 'PO'], ['line', 'Line'], ['quantity', 'Billed qty', 'number'], ['received', 'Received qty', 'number'], ['unit_price', 'Invoice price', 'money'], ['po_unit_price', 'PO price', 'money'], ['amount', 'Amount', 'money'], ['status', 'Match', 'status'], ['issues', 'Issues', 'issues'], ['amount_at_risk', 'At risk', 'money']]} />}
      {tab === 'orders' && <DataTable caption="Purchase-order lines" currency={c} fileName="purchase-orders.csv" empty="No purchase-order lines." rows={review.purchase_orders}
        columns={[['po_number', 'PO'], ['line', 'Line'], ['vendor', 'Vendor'], ['sku', 'SKU'], ['description', 'Item'], ['ordered', 'Ordered', 'number'], ['received', 'Received', 'number'], ['outstanding', 'Outstanding', 'number'], ['promised_date', 'Promised'], ['overdue_days', 'Days late', 'number'], ['open_value', 'Open value', 'money'], ['status', 'Status', 'status']]} />}
      {tab === 'reorders' && <>
        <p className="erp-muted">Quantities are net of open purchase orders. Approving records purchase requisitions in AADHI for your buyer; no order is sent to a vendor.</p>
        <DataTable caption="Replenishment recommendations" currency={c} fileName="replenishment.csv" empty="No item needs replenishment." rows={review.reorders}
          selectable={canManage ? row => raised.has(row.sku) ? <Badge tone="good">Raised</Badge>
            : <input type="checkbox" aria-label={'Select ' + row.sku} checked={selected.has(row.sku)} onChange={() => toggle(row.sku)} /> : null}
          columns={[['sku', 'SKU'], ['description', 'Item'], ['available', 'Available', 'number'], ['incoming', 'Incoming', 'number'], ['reorder_point', 'Reorder point', 'number'], ['quantity', 'Suggested qty', 'number'], ['unit', 'Unit'], ['vendor', 'Vendor'], ['estimated_value', 'Est. value', 'money'], ['reason', 'Reason']]} />
        {canManage && <div className="erp-approve-row">
          <button type="button" disabled={busy} onClick={() => setSelected(new Set(review.reorders.filter(r => !raised.has(r.sku)).map(r => r.sku)))}>Select all</button>
          <button type="button" className="erp-primary" disabled={!selected.size || busy} onClick={approve}>{busy ? 'Recording…' : `Approve ${selected.size || ''} requisition${selected.size === 1 ? '' : 's'}`}</button>
          {message && <p role="status">{message}</p>}
        </div>}
        {!canManage && <p className="erp-muted">An owner or admin approves requisitions.</p>}
      </>}
      {tab === 'inventory' && <DataTable caption="Inventory position" currency={c} fileName="inventory.csv" empty="No items." rows={review.inventory}
        columns={[['sku', 'SKU'], ['description', 'Item'], ['category', 'Category'], ['system_qty', 'System qty', 'number'], ['counted_qty', 'Counted', 'number'], ['variance', 'Variance', 'number'], ['variance_value', 'Variance value', 'money'], ['incoming', 'Incoming', 'number'], ['stock_value', 'Stock value', 'money'], ['status', 'Status', 'status']]} />}
      {tab === 'vendors' && <DataTable caption="Vendor scorecard" currency={c} fileName="vendor-scorecard.csv" empty="No vendors." rows={review.vendors}
        columns={[['vendor', 'Vendor'], ['category', 'Category'], ['po_lines', 'PO lines', 'number'], ['spend', 'Ordered value', 'money'], ['on_time_pct', 'On-time', 'pct'], ['overdue_lines', 'Overdue lines', 'number'], ['invoice_exceptions', 'Invoice exceptions', 'number'], ['exception_value', 'Value at risk', 'money']]} />}
    </div>
  </section>;
}

export function ErpAgent() {
  const [ready, setReady] = useState(false);
  const [mode, setMode] = useState(new URLSearchParams(location.search).get('mode') === 'review' ? 'review' : 'act');
  const [tenant, setTenant] = useState('');
  const [datasets, setDatasets] = useState(null);
  const [datasetId, setDatasetId] = useState('');
  const [importing, setImporting] = useState(false);
  const [question, setQuestion] = useState(QUESTIONS[0]);
  const [plan, setPlan] = useState(null);
  const [run, setRun] = useState(null);
  const [history, setHistory] = useState([]);
  const [requisitions, setRequisitions] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const poll = useRef(0);
  const role = ready ? session()?.role() : '';
  const canManage = role === 'owner' || role === 'admin';
  const base = 'tenants/' + encodeURIComponent(tenant);

  useEffect(() => {
    const sync = () => {
      const signedIn = Boolean(session()?.signedIn());
      setReady(signedIn);
      setTenant(signedIn ? session().tenant() : '');
    };
    sync();
    document.addEventListener('aadhi-session', sync);
    document.addEventListener('aadhi-tenant', sync);
    return () => { document.removeEventListener('aadhi-session', sync); document.removeEventListener('aadhi-tenant', sync); };
  }, []);

  const load = useCallback(async () => {
    if (!tenant) return;
    setError('');
    try {
      const [sets, runs, reqs] = await Promise.all([
        session().api(base + '/erp/datasets'), session().api(base + '/runs?status=succeeded'), session().api(base + '/erp/requisitions')]);
      setDatasets(sets);
      setDatasetId(current => sets.some(s => s.id === current) ? current : sets[0]?.id || '');
      setHistory(runs.map(r => { try { return {...r, review: JSON.parse(r.results).find(x => x?.scope === 'erp_operations_review')}; } catch { return null; } })
        .filter(r => r?.review).slice(0, 6));
      setRequisitions(reqs);
    } catch (e) { setError(e.message); setDatasets([]); }
  }, [tenant]);

  useEffect(() => { setPlan(null); setRun(null); setDatasets(null); load(); }, [load]);
  useEffect(() => () => clearTimeout(poll.current), []);

  async function loadSample() {
    setBusy('sample'); setError('');
    try {
      const created = await session().api(base + '/erp/datasets/sample', 'POST');
      await load(); setDatasetId(created.id);
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function createPlan(event) {
    event.preventDefault();
    const dataset = datasets.find(d => d.id === datasetId);
    if (!dataset) return;
    setBusy('plan'); setError(''); setRun(null);
    try {
      const task = JSON.stringify({dataset_id: dataset.id, digest: dataset.digest, question: question.trim()});
      const job = await session().api(base + '/jobs', 'POST', {description: task, source: 'erp'});
      const created = await session().api(`${base}/jobs/${job.id}/plans`, 'POST', {agent_id: '27'});
      setPlan({...created, dataset});
      document.dispatchEvent(new Event('aadhi-data-changed'));
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function watch(runId) {
    clearTimeout(poll.current);
    try {
      const current = await session().api(`${base}/runs/${runId}`);
      setRun(current);
      if (['queued', 'running'].includes(current.status)) poll.current = setTimeout(() => watch(runId), 1500);
      else if (current.status === 'succeeded') load();
    } catch (e) { setError(e.message); }
  }

  async function decide(decision) {
    setBusy(decision); setError('');
    try {
      await session().api(`${base}/plans/${plan.id}/review`, 'POST', {decision});
      if (decision === 'rejected') { setPlan({...plan, status: 'rejected'}); return; }
      const queued = await session().api(`${base}/plans/${plan.id}/execute`, 'POST');
      setPlan({...plan, status: 'approved'});
      setRun({id: queued.id, status: queued.status, results: []});
      watch(queued.id);
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  const review = run?.results?.find?.(r => r?.scope === 'erp_operations_review');
  const dataset = datasets?.find(d => d.id === datasetId);

  if (!ready) return <div className="erp-hero"><h1>ERP Operations Agent</h1><p>Sign in to run the ERP agent on your organization’s data.</p><a className="cta" data-page href="/workspace">Sign in</a></div>;

  return <div className="erp">
    <div className="erp-hero">
      <div>
        <p className="erp-eyebrow">Agent · Finance & Operations</p>
        <h1>ERP Operations Agent</h1>
        <p>Review purchasing, payables and inventory, or let the agent create customers, suppliers, products and orders directly in your own ERP. Every run waits for approval and is logged.</p>
      </div>
      <ul className="erp-trust">
        <li><Badge tone="good">Your ERP</Badge>Works with any web ERP, API or not</li>
        <li><Badge tone="info">Approval gate</Badge>Owner or admin approves each run</li>
        <li><Badge tone="info">Audit trail</Badge>Every run is logged</li>
      </ul>
    </div>
    <div className="erp-tabs erp-mode" role="tablist" aria-label="What the ERP Agent does">
      <button type="button" role="tab" aria-selected={mode === 'review'} onClick={() => setMode('review')}>Review ERP data<span>read-only</span></button>
      <button type="button" role="tab" aria-selected={mode === 'act'} onClick={() => setMode('act')}>Work in your own ERP<span>post records</span></button>
    </div>
    {mode === 'act' && <AgentActions fixedAgent="erp" embedded />}
    {mode === 'review' && <>
    {error && <p role="alert" className="erp-error">{error}</p>}

    <ol className="erp-steps">
      <li className="erp-step" data-done={Boolean(dataset)}>
        <div className="erp-step-head"><span className="erp-step-number">1</span><h2>Choose the data</h2></div>
        {datasets === null ? <p role="status">Loading datasets…</p> : <>
          {datasets.length > 0 && <label className="erp-dataset-select">Dataset
            <select value={datasetId} onChange={e => { setDatasetId(e.target.value); setPlan(null); }}>
              {datasets.map(d => <option key={d.id} value={d.id}>{d.name} · as of {d.summary.as_of}</option>)}
            </select></label>}
          {dataset && <dl className="erp-dataset-facts">
            {[['Vendors', 'vendors'], ['Items', 'items'], ['PO lines', 'po_lines'], ['Receipts', 'receipts'], ['Invoice lines', 'invoice_lines']].map(([t, k]) =>
              <div key={k}><dt>{t}</dt><dd>{number(dataset.summary[k])}</dd></div>)}
            <div><dt>Source</dt><dd>{dataset.source === 'sample' ? 'Sample data' : 'Imported'}</dd></div>
          </dl>}
          {!datasets.length && <p>No ERP data yet. Load the sample manufacturing company to see the agent in action, or import CSV exports from your ERP.</p>}
          <div className="erp-row">
            <button type="button" onClick={loadSample} disabled={busy === 'sample'}>{busy === 'sample' ? 'Loading…' : 'Load sample company'}</button>
            <button type="button" onClick={() => setImporting(!importing)} aria-expanded={importing}>Import CSV files</button>
          </div>
          {importing && <ImportPanel onClose={() => setImporting(false)} onImported={async created => { setImporting(false); await load(); setDatasetId(created.id); }} />}
        </>}
      </li>

      <li className="erp-step" data-done={Boolean(plan)}>
        <div className="erp-step-head"><span className="erp-step-number">2</span><h2>Ask the agent</h2></div>
        <form onSubmit={createPlan} className="erp-ask">
          <label htmlFor="erp-question">Your question</label>
          <textarea id="erp-question" rows={2} maxLength={1000} value={question} onChange={e => setQuestion(e.target.value)} />
          <div className="erp-chips" role="group" aria-label="Suggested questions">
            {QUESTIONS.map(q => <button type="button" key={q} aria-pressed={q === question} onClick={() => setQuestion(q)}>{q}</button>)}
          </div>
          <button type="submit" className="erp-primary" disabled={!dataset || busy === 'plan'}>{busy === 'plan' ? 'Planning…' : 'Plan the review'}</button>
        </form>
      </li>

      {plan && <li className="erp-step" data-done={plan.status !== 'requires_review'}>
        <div className="erp-step-head"><span className="erp-step-number">3</span><h2>Review and approve the plan</h2>
          <Badge tone={plan.status === 'approved' ? 'good' : plan.status === 'rejected' ? 'bad' : 'warn'}>{plan.status === 'requires_review' ? 'Awaiting approval' : label(plan.status)}</Badge></div>
        <div className="erp-plan">
          <ol className="erp-checks">{CHECKS.map(([title, detail]) => <li key={title}><strong>{title}</strong><span>{detail}</span></li>)}</ol>
          <dl className="erp-plan-facts">
            <div><dt>Agent</dt><dd>ERP Agent (catalogue #27)</dd></div>
            <div><dt>Data</dt><dd>{plan.dataset.name}</dd></div>
            <div><dt>Fingerprint</dt><dd><code>{plan.dataset.digest.slice(0, 16)}…</code></dd></div>
            <div><dt>Access</dt><dd>Read-only · no external side effects</dd></div>
          </dl>
        </div>
        {plan.status === 'requires_review' && (canManage ? <div className="erp-row">
          <button type="button" className="erp-primary" onClick={() => decide('approved')} disabled={Boolean(busy)}>{busy === 'approved' ? 'Starting…' : 'Approve and run'}</button>
          <button type="button" onClick={() => decide('rejected')} disabled={Boolean(busy)}>Reject</button>
        </div> : <p className="erp-muted">An owner or admin of this organization needs to approve this plan.</p>)}
      </li>}

      {run && <li className="erp-step" data-done={run.status === 'succeeded'}>
        <div className="erp-step-head"><span className="erp-step-number">4</span><h2>Execution</h2>
          <Badge tone={run.status === 'succeeded' ? 'good' : run.status === 'failed' || run.status === 'cancelled' ? 'bad' : 'info'}>{label(run.status)}</Badge></div>
        {['queued', 'running'].includes(run.status) && <div className="erp-progress" role="status"><span className="erp-spinner" aria-hidden="true" />The agent worker is reconciling your data{run.attempts > 1 ? ` (attempt ${run.attempts})` : ''}…</div>}
        {run.status === 'failed' && <p role="alert" className="erp-error">The run failed: {run.error || 'unknown error'}. Check that the dataset still exists, then plan again.</p>}
      </li>}
    </ol>

    {review && <Results review={review} run={run} canManage={canManage} requisitions={requisitions} onRequisitions={setRequisitions} />}

    {!review && history.length > 0 && <section className="erp-history" aria-labelledby="erp-history-title">
      <h2 id="erp-history-title">Previous reviews</h2>
      <ul>{history.map(h => <li key={h.id}><button type="button" onClick={() => { setPlan(null); setRun({...h, results: [h.review]}); }}>
        <strong>{h.review.company}</strong><span>{h.review.question || 'Operations review'}</span><small>As of {h.review.as_of} · {money(h.review.kpis.amount_at_risk, h.review.currency)} at risk</small>
      </button></li>)}</ul>
    </section>}

    {requisitions.length > 0 && <section className="erp-history" aria-labelledby="erp-req-title">
      <div className="erp-section-head"><h2 id="erp-req-title">Approved purchase requisitions</h2>
        <button type="button" onClick={() => download('purchase-requisitions.csv', toCsv([['id'], ['sku'], ['vendor_id'], ['quantity'], ['estimated_value'], ['status'], ['approved_by'], ['created_at']], requisitions))}>Export CSV</button></div>
      <DataTable caption="Purchase requisitions" fileName="purchase-requisitions.csv" empty="None" rows={requisitions}
        columns={[['id', 'Requisition'], ['sku', 'SKU'], ['vendor_id', 'Vendor'], ['quantity', 'Quantity', 'number'], ['estimated_value', 'Est. value', 'money'], ['status', 'Status', 'status'], ['approved_by', 'Approved by'], ['created_at', 'Created']]} />
    </section>}
    </>}
  </div>;
}
