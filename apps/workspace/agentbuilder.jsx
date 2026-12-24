import React, {useCallback, useEffect, useRef, useState} from 'react';
import {Markdown} from './results.jsx';
import {APP_TEMPLATES, AppSelect, AppSettings, ChooseApp, appsOf, listSetting, suggestApp} from './app-picker.jsx';
import {UseCases} from './use-cases.jsx';
import {Sources} from './sources.jsx';
import {defaultsOf, loadSamples} from './demo-agents.jsx';

const session = () => window.aadhiSession;
const inr = value => value == null ? '' : '₹' + Math.round(value).toLocaleString('en-IN');
const when = seconds => seconds ? new Date(seconds * 1000).toLocaleString('en-IN', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata'}) + ' IST' : '—';
const STEP_ICON = {read: '⇣', check: '✓', plan: '◇', approve: '✋', act: '▶', report: '▤'};
const TEMPLATE_LABEL = {bill_pay: 'Payments', collections: 'Receivables', procurement: 'Procurement', expense_audit: 'Spend control', gst_compliance: 'Tax & compliance', cashflow: 'Treasury', sales_followup: 'Sales', support_triage: 'Customer support', payroll_audit: 'Payroll', web_monitor: 'Websites (live)', fx_watch: 'Exchange rates (live)', email_report: 'Email (sends for real)', custom: 'Custom (does the task)'};
const CONNECT_NAMES = {rest_razorpayx: 'RazorpayX', sample_erp: 'an ERP', smtp_email: 'email (SMTP)', rest_salesforce: 'a CRM', rest_servicenow: 'a helpdesk',
  rest_slack: 'Slack', rest_whatsapp: 'WhatsApp', rest_google_sheets: 'Google Sheets', mcp_custom: 'your application'};

const ANSWER_LABEL = {app: 'Application', task: 'Each run', outcome: 'Flag or send', schedule: 'Runs'};

// A vague request ("handle operations for my app") gets a few questions before it is deployed;
// the answers are added to the request and the agent is designed again.
function Clarify({questions, busy, onAnswer, connectors, app, onApp}) {
  const [answers, setAnswers] = useState({});
  const apps = appsOf(connectors);
  const filled = questions.filter(q => (answers[q.key] || '').trim());
  function chooseApp(id) {
    onApp(id);
    setAnswers({...answers, app: apps.find(c => c.id === id)?.name || ''});
  }
  function submit(event) {
    event.preventDefault();
    onAnswer(filled.map(q => `${ANSWER_LABEL[q.key] || q.label}: ${answers[q.key].trim().replace(/[.\s]+$/, '')}.`).join(' '));
  }
  return <form className="agb-clarify" onSubmit={submit} aria-label="A few details before deploying">
    <h3>A few details first</h3>
    <p className="erp-muted">Your request doesn't say yet what the agent should do, so it would only reply with questions on every run. Answer these and Aadhi designs it again.</p>
    {questions.map(q => q.key === 'app' && apps.length > 0 ? <label key={q.key}>{q.label}
      <AppSelect connectors={connectors} value={app} onChange={chooseApp} none="Choose a connected application" />
      {!app && <input aria-label="Or type its name" placeholder="Not in the list? Type its name" value={answers.app || ''} maxLength={400} onChange={e => setAnswers({...answers, app: e.target.value})} />}
      <small className="erp-muted">Not in the list yet? <a data-page href="/integrations?connect=webapp_forms">Connect a web app (no API needed)</a>.</small></label>
    : <label key={q.key}>{q.label}
      <input value={answers[q.key] || ''} maxLength={400} onChange={e => setAnswers({...answers, [q.key]: e.target.value})} />
      <small className="erp-muted">{q.hint}</small></label>)}
    <div className="erp-row"><button type="submit" className="erp-primary" disabled={busy || !filled.some(q => q.key === 'task')}>{busy ? 'Designing…' : 'Add to my request and design again'}</button></div>
  </form>;
}

// What the agent needs connected to work on the organization's own systems, with what is connected now.
function Connections({needs, live, own}) {
  if (!needs?.length) return null;
  const missing = needs.filter(n => n.required && !n.ready);
  return <section className="agb-connections" aria-label="Systems this agent needs">
    <h3>{live ? 'Optional connections' : 'Connect your systems'}</h3>
    <p className="erp-muted">{own ? `Works on your data from ${own.connector} (${own.tool_title}). Every item still waits for your approval.` : live ? 'This agent already works on live public data.' : missing.length
      ? `Runs on sample data in the sandbox now. To run on your own systems, connect the ${missing.length === 1 ? 'one item' : missing.length + ' items'} marked Required.`
      : 'Every required system is connected. Every item still waits for your approval before anything is done.'}</p>
    <ul>{needs.map(n => <li key={n.key} data-ready={n.ready}>
      <span className="agb-conn-icon" aria-hidden="true">{n.ready ? '✓' : n.required ? '!' : '○'}</span>
      <div><strong>{n.label}</strong>{n.required ? <Badge tone={n.ready ? 'good' : 'warn'}>{n.ready ? 'Connected' : 'Required'}</Badge> : <Badge tone="info">{n.ready ? 'Connected' : 'Optional'}</Badge>}
        <small>{n.why}{n.connected?.length ? ' · Using ' + n.connected.map(c => c.name).join(', ') : ''}</small></div>
      {!n.ready && <a className="agb-conn-link" data-page href={'/integrations?connect=' + n.connect}>Connect {CONNECT_NAMES[n.connect] || ''}</a>}
    </li>)}</ul>
    <p className="agb-responsibility">You stay in control and responsible for actions on accounts you connect: agents act only on items you approve (or within an autopilot limit you set), and every step is in the audit log. Credentials are encrypted and only used for this organization. See the <a href="/privacy" target="_blank" rel="noopener">privacy and data policy</a>.</p>
  </section>;
}

const EMAIL_TEMPLATES = ['smtp_email', 'rest_resend', 'rest_brevo', 'rest_sendgrid', 'rest_microsoft_graph'];

// Point a finance agent at the organization's own data and payout/email account.
function OwnData({agent, connectors, base, onSaved}) {
  const settings = agent.blueprint?.settings || {};
  const active = (connectors || []).filter(c => c.status === 'active');
  const [source, setSource] = useState(settings.data_source?.connector_id || '');
  const [tools, setTools] = useState([]);
  const [tool, setTool] = useState(settings.data_source?.tool || '');
  const [payout, setPayout] = useState(settings.payout?.connector_id || '');
  const [account, setAccount] = useState(settings.payout?.account_number || '');
  const [email, setEmail] = useState(settings.email?.connector_id || '');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  useEffect(() => {
    if (!source) { setTools([]); return; }
    session().api(`${base}/connectors/${source}`).then(c => setTools(c.tools.filter(t => t.access === 'read' && t.enabled))).catch(() => setTools([]));
  }, [source]);
  const isBills = agent.template === 'bill_pay';
  async function save(change) {
    setBusy(true); setMessage('');
    try { await session().api(`${base}/custom-agents/${agent.id}`, 'PATCH', {settings: change}); setMessage('Saved.'); onSaved(); }
    catch (e) { setMessage(e.message); } finally { setBusy(false); }
  }
  function submit(event) {
    event.preventDefault();
    const change = {data_source: {connector_id: source, tool}};
    if (isBills && payout) change.payout = {connector_id: payout, account_number: account.trim()};
    if (!isBills && email) change.email = {connector_id: email};
    save(change);
  }
  return <details className="agb-own" open={!settings.data_source}>
    <summary>{settings.data_source ? <>Working on your data: <strong>{settings.data_source.connector} · {settings.data_source.tool_title}</strong></> : 'Use your own data instead of the sample data'}</summary>
    <form onSubmit={submit} className="agb-own-form">
      <label>{isBills ? 'Where your bills are' : 'Where your customer invoices are'}
        <select required value={source} onChange={e => { setSource(e.target.value); setTool(''); }}>
          <option value="">Choose a connected system</option>
          {active.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
      <label>List to read
        <select required value={tool} onChange={e => setTool(e.target.value)} disabled={!tools.length}>
          <option value="">{source && !tools.length ? 'No enabled read tools' : 'Choose a list'}</option>
          {tools.map(t => <option key={t.name} value={t.name}>{t.title || t.name}</option>)}</select></label>
      {isBills ? <>
        <label>Pay from (RazorpayX)
          <select value={payout} onChange={e => setPayout(e.target.value)}>
            <option value="">Approve only, we pay manually</option>
            {active.filter(c => c.template === 'rest_razorpayx').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        {payout && <label>RazorpayX account number<input inputMode="numeric" pattern="[0-9]{6,20}" required value={account} onChange={e => setAccount(e.target.value)} /></label>}
      </> : <label>Send reminders from
        <select value={email} onChange={e => setEmail(e.target.value)}>
          <option value="">Approve only, we send them ourselves</option>
          {active.filter(c => EMAIL_TEMPLATES.includes(c.template)).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>}
      <div className="erp-row">
        <button type="submit" className="erp-primary" disabled={busy || !source || !tool}>{busy ? 'Saving…' : 'Use this data'}</button>
        {settings.data_source && <button type="button" disabled={busy} onClick={() => save({data_source: null, ...(isBills ? {payout: null} : {email: null})})}>Back to sample data</button>}
      </div>
      <p className="erp-muted">Rows are matched by their column names ({isBills ? 'vendor or payee, amount, due date, bill number, and a fund_account_id column for payouts' : 'customer, amount, due date, invoice number and email'}). Every item waits for your approval; autopilot is off when an agent works on your own systems.{isBills ? ' Bills without a fund account are approved for manual payment.' : ''}</p>
      {message && <p className="erp-muted" role="status">{message}</p>}
    </form>
  </details>;
}

function needsFor(requirements, connectors) {
  return (requirements || []).map(r => {
    const matches = (connectors || []).filter(c => c.status === 'active' && (r.templates || []).includes(c.template));
    return {...r, connected: matches, ready: matches.length > 0, connect: r.connect || (r.templates || [])[0]};
  });
}
const EVENT_LABEL = {'agent.deployed': 'Deployed', 'agent.updated': 'Settings changed', 'agent.paused': 'Paused', 'agent.resumed': 'Resumed',
  'agent.retired': 'Retired', 'run.started': 'Run started', 'run.approved': 'Approved', 'run.rejected': 'Rejected'};
const RUN_LABEL = {awaiting_approval: ['Awaiting approval', 'warn'], completed: ['Completed', 'good'], rejected: ['Rejected', 'bad'],
  no_action: ['Nothing to do', 'info'], cancelled: ['Cancelled', 'info'], running: ['Sending…', 'info'], failed: ['Interrupted', 'bad']};

function Badge({tone, children}) {
  return <span className="erp-badge" data-tone={tone}>{children}</span>;
}

function Step({id, number, title, done, badge, children}) {
  return <li id={id} className="erp-step" data-done={Boolean(done)}>
    <div className="erp-step-head"><span className="erp-step-number">{number}</span><h2>{title}</h2>{badge}</div>
    {children}
  </li>;
}

function Blueprint({blueprint}) {
  return <div className="agb-blueprint">
    <p>{blueprint.summary}</p>
    {blueprint.preview && <p className="erp-muted"><Badge tone="ai">Preview</Badge> This agent does the task itself: it reads live data when the request needs it (weather, exchange rates, website status, news, lists in your connected systems), otherwise Aadhi AI writes the result. It asks you before it adds or sends anything.</p>}
    <ol className="agb-pipeline" aria-label="What the agent does">
      {blueprint.steps.map((s, i) => <li key={i} data-kind={s.kind}>
        <span aria-hidden="true">{STEP_ICON[s.kind] || '•'}</span><strong>{s.title}</strong><small>{s.detail}</small>
      </li>)}
    </ol>
    <div className="agb-columns">
      <section><h3>Reads from</h3><ul>{blueprint.sources.map(s => <li key={s}>{s}</li>)}</ul></section>
      <section><h3>Guardrails</h3><ul>{blueprint.guardrails.map(g => <li key={g}>{g}</li>)}</ul></section>
      <section><h3>Settings understood from your request</h3><dl className="erp-plan-facts">
        <div><dt>Runs</dt><dd>{blueprint.schedule_label}</dd></div>
        {blueprint.settings.due_within_days != null && <div><dt>Looks ahead</dt><dd>{blueprint.settings.due_within_days} days</dd></div>}
        {blueprint.settings.categories && <div><dt>Bill types</dt><dd>{blueprint.settings.categories.length === 6 ? 'All' : blueprint.settings.categories.join(', ')}</dd></div>}
        {blueprint.settings.auto_approve_limit && <div><dt>Autopilot</dt><dd>Acts on its own up to {inr(blueprint.settings.auto_approve_limit)} per item</dd></div>}
        {'per_item_limit' in blueprint.settings && <div><dt>Amount limit</dt><dd>{blueprint.settings.per_item_limit ? inr(blueprint.settings.per_item_limit) + ' per item' : 'None set'}</dd></div>}
        {blueprint.settings.escalate_after_days != null && <div><dt>Escalate after</dt><dd>{blueprint.settings.escalate_after_days} days overdue</dd></div>}
        {blueprint.settings.urls && <div><dt>Checks</dt><dd>{blueprint.settings.urls.join(', ')}</dd></div>}
        {blueprint.settings.must_contain && <div><dt>Must show</dt><dd>“{blueprint.settings.must_contain}”</dd></div>}
        {blueprint.settings.slow_ms && <div><dt>Slow above</dt><dd>{(blueprint.settings.slow_ms / 1000).toFixed(1)} s</dd></div>}
        {blueprint.settings.currencies && <div><dt>Currencies</dt><dd>{blueprint.settings.currencies.join(', ')} against {blueprint.settings.base}</dd></div>}
        {blueprint.settings.threshold_percent != null && <div><dt>Alert on a move of</dt><dd>{blueprint.settings.threshold_percent}% or more in a day</dd></div>}
        <div><dt>Mode</dt><dd>{blueprint.mode === 'live' ? blueprint.settings.app?.connector ? `Live: reads ${blueprint.settings.app.connector}, changes nothing` : blueprint.settings.sample ? 'Live: reads real public data, changes nothing' : 'Live: reads real public data, alerts after your approval' : blueprint.template === 'custom' ? 'Writes a result for you to read, changes nothing' : 'Sandbox: sample data, no real money or messages'}</dd></div>
      </dl></section>
    </div>
  </div>;
}

function Channels({agent}) {
  return <ul className="agb-channels" aria-label="Where this agent runs">
    {agent.channels.map(c => <li key={c.channel}><strong>{c.label}</strong><span>{c.detail}</span>{c.path && <code>{c.path}</code>}</li>)}
  </ul>;
}

function Autopilot({agent, busy, onSave}) {
  const current = agent.blueprint?.settings?.auto_approve_limit || 0;
  const [value, setValue] = useState(current ? String(current) : '');
  useEffect(() => setValue(current ? String(current) : ''), [agent.id, current]);
  return <form className="agb-autopilot" onSubmit={e => { e.preventDefault(); onSave(Number(value) || null); }}>
    <div><strong>Autopilot {current ? <Badge tone="good">On</Badge> : <Badge tone="info">Off</Badge>}</strong>
      <small>The agent runs on its schedule and acts on routine, non-urgent items up to this amount by itself, then reports. Everything else still waits for your approval.</small></div>
    <label><span>Up to ₹ per item</span><input type="number" min="0" step="1000" inputMode="numeric" value={value} placeholder="Off" onChange={e => setValue(e.target.value)} /></label>
    <button type="submit" disabled={Boolean(busy)}>{busy === 'autopilot' ? 'Saving…' : 'Save'}</button>
    {current > 0 && <button type="button" disabled={Boolean(busy)} onClick={() => onSave(null)}>Turn off</button>}
  </form>;
}

function ForecastChart({weeks}) {
  const high = Math.max(...weeks.map(w => w.close), 0);
  const low = Math.min(...weeks.map(w => w.close), 0);
  const span = (high - low) || 1;
  const inr = v => (v < 0 ? '-' : '') + '₹' + (Math.abs(v) / 1e5).toFixed(1) + 'L';
  return <figure className="agb-forecast">
    <figcaption>Cash balance, next 13 weeks <span>{inr(high)} high · {inr(low)} low</span></figcaption>
    <div className="agb-forecast-bars" role="list">
      {weeks.map(w => <div key={w.week} role="listitem" className="agb-forecast-col" data-negative={w.close < 0}
        title={`Week of ${w.week}: in ${inr(w.in)}, out ${inr(w.out)}, closing ${inr(w.close)}`}>
        <div className="agb-forecast-track">
          <span className="agb-forecast-bar" style={{
            top: ((high - Math.max(w.close, 0)) / span * 100) + '%',
            height: Math.max(1.5, Math.abs(w.close) / span * 100) + '%'}} />
          <span className="agb-forecast-zero" style={{top: (high / span * 100) + '%'}} />
        </div>
        <small>{w.week.slice(5)}</small>
        <span className="visually-hidden">Week of {w.week}: closing {inr(w.close)}</span>
      </div>)}
    </div>
  </figure>;
}

const JOB_TONE = {done: 'good', needs_you: 'warn', failed: 'bad'};

// A result to read: one block per job, saying what the agent read, what it found and what it needs from you.
function ReportView({run}) {
  const [label, tone] = run.status === 'failed' ? ['Interrupted', 'bad'] : RUN_LABEL[run.status] || [run.status, 'info'];
  const emailed = run.totals?.emailed || [];
  return <div className="agb-run">
    <div className="erp-summary-head"><p>{run.summary}</p><Badge tone={tone}>{label}</Badge></div>
    <p className="erp-muted">Run on {when(run.created_at)}{run.totals?.source && !run.totals.sources ? ` · read from ${run.totals.source}` : ''}</p>
    {run.totals?.advice && <div className="agb-advice"><h3>What needs attention</h3><Markdown text={run.totals.advice} /></div>}
    <ol className="agb-jobs">{run.items.map(item => <li key={item.id}>
      <div className="erp-summary-head"><h3>{item.title}</h3>{item.state && <Badge tone={JOB_TONE[item.state]}>{item.due_label}</Badge>}</div>
      {item.state && <p>{item.subtitle}</p>}
      {item.draft && <div className="agb-result"><Markdown text={item.draft} /></div>}
    </li>)}</ol>
    <Sources sources={run.totals?.sources} />
    {emailed.length > 0 && <ul className="erp-muted agb-emailed">{emailed.map(e => <li key={e.to}>{e.ok ? '✓' : '!'} {e.message}</li>)}</ul>}
  </div>;
}

function RunView({run, canManage, busy, onDecide, live}) {
  const actionable = run.items.filter(i => i.recommendation === 'act');
  const [picked, setPicked] = useState(() => new Set(actionable.map(i => i.id)));
  const [overrides, setOverrides] = useState(() => new Set());
  useEffect(() => { setPicked(new Set(run.items.filter(i => i.recommendation === 'act').map(i => i.id))); setOverrides(new Set()); }, [run.id]);
  const open = run.status === 'awaiting_approval';
  const toggle = (set, setter, id) => { const next = new Set(set); next.has(id) ? next.delete(id) : next.add(id); setter(next); };
  const chosen = run.items.filter(i => picked.has(i.id) || overrides.has(i.id));
  const total = chosen.reduce((sum, i) => sum + (i.amount || 0), 0);
  const [label, tone] = RUN_LABEL[run.status] || [run.status, 'info'];
  const priced = run.items.some(i => i.amount != null);
  const acted = !open && run.items.some(i => i.outcome);
  return <div className="agb-run">
    <div className="erp-summary-head"><p>{run.summary}</p><Badge tone={tone}>{label}</Badge></div>
    {run.totals?.note && <p className="erp-muted">{run.totals.note}</p>}
    {Array.isArray(run.totals?.forecast) && <ForecastChart weeks={run.totals.forecast} />}
    {run.items.length > 0 && <div className="erp-table-scroll"><table className="erp-table agb-items">
      <thead><tr><th scope="col"><span className="visually-hidden">Select</span></th><th scope="col">Item</th><th scope="col">Source</th><th scope="col">When</th>{priced && <th scope="col" className="num">Amount</th>}<th scope="col">Checks</th>{acted && <th scope="col">Outcome</th>}</tr></thead>
      <tbody>{run.items.map(item => <tr key={item.id} data-hold={item.recommendation === 'hold'}>
        <td>{item.recommendation === 'auto' ? <Badge tone="good">Autopilot</Badge> : open && canManage && (item.recommendation === 'act'
          ? <input type="checkbox" aria-label={`Approve ${item.title}`} checked={picked.has(item.id)} onChange={() => toggle(picked, setPicked, item.id)} />
          : item.overridable ? <input type="checkbox" aria-label={`Approve ${item.title} over the limit`} checked={overrides.has(item.id)} onChange={() => toggle(overrides, setOverrides, item.id)} /> : null)}</td>
        <td><strong>{item.url ? <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a> : item.title}</strong><small>{item.subtitle}</small>{item.draft && (item.to
          ? <details><summary>Email</summary><p className="agb-draft">{item.draft}</p><small>To: {item.to}</small></details>
          : <details open><summary>Result</summary><div className="agb-result"><Markdown text={item.draft} /></div></details>)}</td>
        <td>{item.source}</td>
        <td><span data-priority={item.priority}>{item.due_label}</span></td>
        {priced && <td className="num">{inr(item.amount)}</td>}
        <td>{item.recommendation === 'hold'
          ? <><Badge tone={item.overridable ? 'warn' : 'bad'}>{item.overridable ? 'Needs your call' : 'Held'}</Badge><small>{item.reasons.join('; ')}</small></>
          : <small>{[...item.reasons, ...item.checks].join(' · ') || 'Ready'}</small>}</td>
        {acted && <td>{item.outcome ? <><span>{item.outcome.status}</span>{item.outcome.confirmation && <code>{item.outcome.confirmation}</code>}</> : '—'}</td>}
      </tr>)}</tbody>
    </table></div>}
    <Sources sources={run.totals?.sources} />
    {open && (canManage ? <div className="erp-approve-row agb-approve">
      <p><strong>{chosen.length}</strong> selected · <strong>{inr(total)}</strong>{overrides.size > 0 && <> · {overrides.size} over your limit</>}</p>
      <button type="button" className="erp-primary" disabled={!chosen.length || Boolean(busy)}
        onClick={() => onDecide({approve: chosen.map(i => i.id), override: [...overrides]})}>{busy === 'decide' ? 'Approving…' : `Approve ${chosen.length} selected · ${run.action || 'act'}${live ? '' : ' (sandbox)'}`}</button>
      <button type="button" disabled={Boolean(busy)} onClick={() => onDecide({reject: true})}>Reject run</button>
    </div> : <p className="erp-muted">An owner or admin approves this run in the workspace.</p>)}
    {run.status === 'completed' && run.actions?.length > 0 && <p className="erp-muted">{run.totals?.recipients ? `${run.totals.sent} of ${run.totals.recipients} emails sent via ${run.totals.via}.` : live ? `${run.actions.length} alerts raised to your organization.` : `${run.actions.length} actions completed in the Aadhi sandbox. No real money moved and no message left the platform.`}</p>}
  </div>;
}

export function ShowRun(props) {
  const {run} = props;
  const report = run.totals?.app_report || (run.items.length > 0 && run.items.every(i => i.recommendation === 'info' && i.draft && !i.to));
  return report ? <ReportView run={run} /> : <RunView {...props} />;
}

function Tower({tower, canManage, busy, onStatus, onRetire, onOpen}) {
  if (!tower) return null;
  const t = tower.totals;
  const tiles = [['Agents', t.agents, `${t.active} active · ${t.paused} paused`, 'info'], ['Awaiting approval', t.pending_approvals, 'Runs waiting for a decision', t.pending_approvals ? 'warn' : 'good'],
    ['Runs', t.runs, 'All triggers', 'info'], ['Actioned (sandbox)', inr(t.actioned_value), `${t.actions} approved actions`, 'good']];
  return <section className="erp-history agb-tower" aria-labelledby="agb-tower-title">
    <div className="erp-section-head"><h2 id="agb-tower-title">Your agents</h2><a data-page href="/runs">See activity or stop all agents</a></div>
    {tower.automation_stopped && <p role="alert" className="erp-error">All agents are stopped for your organization. An owner or admin can turn them back on in <a href="/runs" data-page>Activity</a>.</p>}
    <div className="erp-kpis">{tiles.map(([title, value, note, tone]) => <article key={title} data-tone={tone}><p>{title}</p><strong>{value}</strong><small>{note}</small></article>)}</div>
    {tower.agents.length > 0 && <div className="erp-table-scroll"><table className="erp-table">
      <thead><tr><th scope="col">Agent</th><th scope="col">Type</th><th scope="col">Status</th><th scope="col">Schedule</th><th scope="col">Last run</th><th scope="col" className="num">Pending</th><th scope="col" className="num">Actioned</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
      <tbody>{tower.agents.map(a => <tr key={a.id}>
        <td><button type="button" className="erp-link-button" onClick={() => onOpen(a.id)}>{a.name}</button></td>
        <td>{TEMPLATE_LABEL[a.template] || a.template}</td>
        <td><Badge tone={a.status === 'active' ? 'good' : 'warn'}>{a.status === 'active' ? 'Active' : 'Paused'}</Badge></td>
        <td>{a.schedule_label}{a.next_run_at && a.status === 'active' ? <small>Next {when(a.next_run_at)}</small> : null}</td>
        <td>{when(a.last_run_at)}</td>
        <td className="num">{a.pending_approvals}</td>
        <td className="num">{inr(a.actioned_value)}</td>
        <td className="agb-actions">{canManage && <>
          <button type="button" disabled={Boolean(busy)} onClick={() => onStatus(a, a.status === 'active' ? 'paused' : 'active')}>{a.status === 'active' ? 'Pause' : 'Resume'}</button>
          <button type="button" disabled={Boolean(busy)} onClick={() => onRetire(a)}>Retire</button>
        </>}</td>
      </tr>)}</tbody>
    </table></div>}
    {tower.events.length > 0 && <details className="agb-audit"><summary>Audit log ({tower.events.length} latest)</summary><ul>
      {tower.events.map((e, i) => <li key={i}><time>{when(e.created_at)}</time><strong>{EVENT_LABEL[e.action] || e.action}</strong><span>{e.agent_name || ''}</span><small>{e.channel}{e.detail ? ' · ' + e.detail : ''}</small></li>)}
    </ul></details>}
  </section>;
}

export function AgentBuilder() {
  const [ready, setReady] = useState(false);
  const [tenant, setTenant] = useState('');
  const [examples, setExamples] = useState([]);
  const [purpose, setPurpose] = useState('');
  const [blueprint, setBlueprint] = useState(null);
  const [name, setName] = useState('');
  const [agents, setAgents] = useState([]);
  const [selected, setSelected] = useState(null);
  const [runs, setRuns] = useState([]);
  const [run, setRun] = useState(null);
  const [tower, setTower] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [connectors, setConnectors] = useState(null); // null until loaded
  const [list, setList] = useState({url: '', tool: '', open: false});
  const [chosenApp, setApp] = useState(null); // null until the owner picks one; '' when they pick none
  // Worked out on every render, so it is right even when the applications load after the design.
  const app = chosenApp ?? suggestApp(purpose, connectors);
  const [sample, setSample] = useState(null); // the demo agent this request started from: {id, options, source}
  const opened = useRef('');
  const role = ready ? session()?.role() : '';
  const canManage = role === 'owner' || role === 'admin';
  const base = 'tenants/' + encodeURIComponent(tenant);
  const agent = agents.find(a => a.id === selected);

  useEffect(() => {
    const sync = () => {
      const signedIn = Boolean(session()?.signedIn());
      setReady(signedIn);
      setTenant(signedIn ? session().tenant() : '');
    };
    sync();
    document.addEventListener('aadhi-session', sync);
    document.addEventListener('aadhi-tenant', sync);
    let list = [];
    const pickExample = () => {
      const wanted = new URLSearchParams(location.search).get('example');
      const found = wanted && list.find(e => e.template === wanted);
      if (found && location.pathname === '/agent-builder') { setPurpose(found.text); setBlueprint(null); }
    };
    fetch('/api/agent-builder/examples').then(r => r.json()).then(data => {
      list = data; setExamples(data); setPurpose(p => p || data[0]?.text || ''); pickExample();
    }).catch(() => {});
    document.addEventListener('aadhi-route', pickExample);
    return () => { document.removeEventListener('aadhi-session', sync); document.removeEventListener('aadhi-tenant', sync); document.removeEventListener('aadhi-route', pickExample); };
  }, []);

  const refresh = useCallback(async (keep) => {
    if (!tenant) return;
    try {
      const [list, t] = await Promise.all([session().api(base + '/custom-agents'), session().api(base + '/custom-agents/tower')]);
      setAgents(list); setTower(t);
      session().api(base + '/connectors').then(setConnectors).catch(() => setConnectors([]));
      const wanted = keep || new URLSearchParams(location.search).get('agent');
      if (wanted && list.some(a => a.id === wanted)) setSelected(wanted);
    } catch (e) { setError(e.message); }
  }, [tenant]);
  useEffect(() => { setSelected(null); setRun(null); setBlueprint(null); refresh(); }, [refresh]);
  // Coming back to this page (from My agents, or after connecting a system) shows the current agent and connections.
  useEffect(() => {
    const onRoute = async () => {
      if (location.pathname !== '/agent-builder') return;
      await refresh();
      if (new URLSearchParams(location.search).get('agent')) document.getElementById('agb-agent')?.scrollIntoView({block: 'start'});
    };
    document.addEventListener('aadhi-route', onRoute);
    return () => document.removeEventListener('aadhi-route', onRoute);
  }, [refresh]);

  const loadRuns = useCallback(async () => {
    if (!selected) { setRuns([]); return; }
    try {
      const list = await session().api(`${base}/custom-agents/runs?agent=${encodeURIComponent(selected)}`);
      setRuns(list);
      if (list[0]) setRun(await session().api(`${base}/custom-agents/runs/${list[0].id}`)); else setRun(null);
    } catch (e) { setError(e.message); }
  }, [selected, tenant]);
  useEffect(() => { loadRuns(); }, [loadRuns]);

  async function designAgent(event, text = purpose, title = '', from = sample) {
    event?.preventDefault();
    setBusy('design'); setError('');
    try { const b = await session().api('agent-builder/design', 'POST', {purpose: text, ...(from ? {sample: {id: from.id, options: from.options}} : {})}); setBlueprint(b); setName(title || b.name);
      setTimeout(() => document.getElementById('agb-review')?.scrollIntoView({block: 'start', behavior: 'smooth'}), 60); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  // "Make my own" on a demo agent opens it here with its request, its choices and its public source.
  useEffect(() => {
    const openSample = async () => {
      const params = new URLSearchParams(location.search);
      if (location.pathname !== '/agent-builder' || !params.get('sample')) { opened.current = ''; return; }
      if (!session()?.signedIn() || opened.current === location.search) return;
      opened.current = location.search;
      try {
        const found = (await loadSamples()).find(s => s.id === params.get('sample'));
        if (!found) return;
        const options = Object.fromEntries(Object.entries(defaultsOf(found)).map(([key, value]) => [key, params.get(key) || value]));
        const from = {id: found.id, options, title: found.title, source: found.source, live: found.live};
        setPurpose(found.text); setSample(from);
        designAgent(null, found.text, 'My ' + found.agent, from);
      } catch (e) { setError(e.message); }
    };
    openSample();
    document.addEventListener('aadhi-route', openSample);
    return () => document.removeEventListener('aadhi-route', openSample);
  }, []);
  // An agent with a demo source reads that source, not an application.
  const sampled = Boolean(sample && !sample.live);

  // A ready-made use case names the application, so the agent and its application always belong together.
  function pickUseCase(useCase) {
    const own = appsOf(connectors);
    const id = useCase.app ? app || (own.length === 1 ? own[0].id : '') : '';
    const text = useCase.text.replace('{app}', own.find(c => c.id === id)?.name.replace(/[.,:;]/g, ' ').trim() || 'our application');
    setPurpose(text); setSample(null); setList({url: '', tool: '', open: useCase.adds});
    if (useCase.app && id) setApp(id);
    designAgent(null, text, useCase.name, null);
  }

  function addDetails(details) {
    const text = (purpose.trim() + '\n' + details).slice(0, 2000);
    setPurpose(text);
    designAgent(null, text);
  }

  async function deploy() {
    setError('');
    const custom = blueprint.template === 'custom';
    if (custom && app && list.url.trim() && !list.tool) { setError('Choose what each row of your list should be added as.'); return; }
    setBusy('deploy');
    try {
      const created = await session().api(base + '/custom-agents', 'POST', {purpose, name, schedule: blueprint.schedule,
        settings: APP_TEMPLATES.includes(blueprint.template) && !blueprint.settings.sample ? {...blueprint.settings, ...(app || connectors ? {app: {connector_id: app || null}} : {}),
          ...(custom && listSetting(app, list) ? {list: listSetting(app, list)} : {})} : blueprint.settings});
      setApp(null); setSample(null); setList({url: '', tool: '', open: false});
      setBlueprint(null); await refresh(created.id); setSelected(created.id);
      history.replaceState(null, '', '/agent-builder?agent=' + created.id);
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function runNow() {
    setBusy('run'); setError('');
    try { const r = await session().api(`${base}/custom-agents/${selected}/runs`, 'POST'); setRun(r); await Promise.all([loadRunsQuiet(), refresh(selected)]); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  // Email agents write and send in the background: follow a run until it finishes.
  useEffect(() => {
    if (run?.status !== 'running') return undefined;
    const timer = setTimeout(async () => {
      try { setRun(await session().api(`${base}/custom-agents/runs/${run.id}`)); await loadRunsQuiet(); } catch { /* next tick retries */ }
    }, 2500);
    return () => clearTimeout(timer);
  }, [run, base]);
  async function loadRunsQuiet() { setRuns(await session().api(`${base}/custom-agents/runs?agent=${encodeURIComponent(selected)}`)); }

  async function decide(body) {
    setBusy('decide'); setError('');
    try { setRun(await session().api(`${base}/custom-agents/runs/${run.id}/decision`, 'POST', body)); await Promise.all([loadRunsQuiet(), refresh(selected)]); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function setStatus(a, status) {
    setBusy('status'); setError('');
    try { await session().api(`${base}/custom-agents/${a.id}`, 'PATCH', {status}); await refresh(selected); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function saveAutopilot(limit) {
    setBusy('autopilot'); setError('');
    try { await session().api(`${base}/custom-agents/${selected}`, 'PATCH', {settings: {auto_approve_limit: limit}}); await refresh(selected); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function saveApp(settings) {
    setBusy('app'); setError('');
    try { await session().api(`${base}/custom-agents/${selected}`, 'PATCH', {settings}); await refresh(selected); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function retireAgent(a) {
    if (!confirm(`Retire ${a.name}? Its pending runs are cancelled. Its history stays in the audit log.`)) return;
    setBusy('retire'); setError('');
    try { await session().api(`${base}/custom-agents/${a.id}`, 'DELETE'); if (selected === a.id) { setSelected(null); setRun(null); } await refresh(); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function openRun(id) {
    try { setRun(await session().api(`${base}/custom-agents/runs/${id}`)); } catch (e) { setError(e.message); }
  }

  if (!ready) return <div className="erp-hero"><div><h1>Agent Builder</h1><p>Sign in to build your own agents.</p><a className="cta" data-page href="/workspace">Sign in</a></div></div>;

  return <div className="erp agb">
    <div className="erp-hero">
      <div>
        <p className="erp-eyebrow">Build · Your own agents</p>
        <h1>Agent Builder</h1>
        <p>Describe the agent you need in your own words. Aadhi designs it, shows you exactly what it will do, and deploys it to your workspace, desktop, phone, API and AI assistants. It prepares the work; you approve it.</p>
      </div>
      <ul className="erp-trust">
        <li><Badge tone="info">Approval gate</Badge>Nothing happens until you approve the items</li>
        <li><Badge tone="good">Sandbox or live</Badge>Try on sample data, then connect your own systems</li>
        <li><Badge tone="good">Governed</Badge>Every agent is in the Agent Tower and audit log</li>
      </ul>
    </div>
    {error && <p role="alert" className="erp-error">{error}</p>}

    <ol className="erp-steps">
      <Step number="1" title="Describe the agent you need" done={Boolean(blueprint || agent)}>
        <p className="da-invite">New to agents? <a data-page href="/demo-agents">Try a demo agent on real data first</a>.</p>
        <UseCases connectors={connectors} app={app} onApp={setApp} onPick={pickUseCase} busy={Boolean(busy)} />
        <h3>Or describe your own</h3>
        <div className="erp-chips" role="group" aria-label="Start from an example">
          {examples.map(e => <button type="button" key={e.title} aria-pressed={purpose === e.text} onClick={() => { setPurpose(e.text); setSample(null); setBlueprint(null); }}>{e.title}</button>)}
        </div>
        <form className="erp-ask" onSubmit={designAgent}>
          {sampled && <p className="ax-note">Started from the demo “{sample.title}”. It reads <a href={sample.source.url} target="_blank" rel="noopener noreferrer">{sample.source.name}</a>. <button type="button" className="ax-link" onClick={() => { setSample(null); setBlueprint(null); }}>Use my own data instead</button></p>}
          <label htmlFor="agb-purpose">What should the agent do?</label>
          <textarea id="agb-purpose" rows={4} required minLength={10} maxLength={2000} value={purpose} onChange={e => setPurpose(e.target.value)}
            placeholder="e.g. Pay all our bills before they are due and hold anything over ₹2 lakh for me" />
          <button type="submit" className="erp-primary" disabled={busy === 'design'}>{busy === 'design' ? 'Designing…' : 'Design my agent'}</button>
        </form>
      </Step>

      {blueprint && <Step id="agb-review" number="2" title="Review and deploy" badge={<Badge tone={blueprint.preview ? 'ai' : 'info'}>{TEMPLATE_LABEL[blueprint.template]}</Badge>}>
        {!blueprint.needs_details && <label className="agb-name">Agent name<input required maxLength={80} value={name} onChange={e => setName(e.target.value)} /></label>}
        {!blueprint.needs_details && <Blueprint blueprint={blueprint} />}
        {APP_TEMPLATES.includes(blueprint.template) && !blueprint.settings.sample && !blueprint.questions?.some(q => q.key === 'app') && <ChooseApp connectors={connectors} value={app} onChange={id => { setApp(id); setList({...list, tool: ''}); }} list={blueprint.template === 'custom' ? list : null} onList={setList} />}
        <Connections needs={needsFor(blueprint.requirements?.filter(n => n.key !== 'app'), connectors)} live={blueprint.mode === 'live'} />
        {blueprint.needs_details ? <Clarify key={purpose} questions={blueprint.questions} busy={busy === 'design'} onAnswer={addDetails} connectors={connectors} app={app} onApp={setApp} />
          : canManage ? <div className="erp-row"><button type="button" className="erp-primary" onClick={deploy} disabled={Boolean(busy) || !name.trim()}>{busy === 'deploy' ? 'Deploying…' : 'Deploy agent'}</button>
          <span className="erp-muted">Deploys to the workspace, desktop app, mobile, API, MCP and its schedule.</span></div>
          : <p className="erp-muted">An owner or admin deploys agents.</p>}
      </Step>}

      {agent && <Step id="agb-agent" number={blueprint ? '3' : '2'} title={`${agent.name}: run and approve`} badge={<Badge tone={agent.status === 'active' ? 'good' : 'warn'}>{agent.status === 'active' ? 'Deployed' : 'Paused'}</Badge>}>
        <Connections needs={agent.connections} live={agent.blueprint?.mode === 'live' && !agent.blueprint?.settings?.data_source} own={agent.blueprint?.settings?.data_source} />
        {canManage && ['bill_pay', 'collections'].includes(agent.template) && <OwnData key={agent.id + agent.version} agent={agent} connectors={connectors} base={base} onSaved={() => refresh(agent.id)} />}
        {APP_TEMPLATES.includes(agent.template) && !agent.blueprint?.settings?.sample && <AppSettings key={'app' + agent.id + agent.version + (connectors?.length ?? '')} agent={agent} connectors={connectors} busy={busy} canManage={canManage} onSave={saveApp} />}
        <details className="agb-details"><summary>What this agent does and where it runs</summary><Blueprint blueprint={agent.blueprint} /><h3>Available on</h3><Channels agent={agent} /></details>
        <div className="erp-row">
          <button type="button" className="erp-primary" onClick={runNow} disabled={Boolean(busy) || agent.status !== 'active'}>{busy === 'run' ? 'Running…' : 'Run now'}</button>
          {runs.length > 1 && <label className="agb-runs">Earlier runs<select value={run?.id || ''} onChange={e => openRun(e.target.value)}>
            {runs.map(r => <option key={r.id} value={r.id}>{when(r.created_at)} · {r.trigger} · {(RUN_LABEL[r.status] || [r.status])[0]}</option>)}
          </select></label>}
        </div>
        {canManage && agent.template !== 'custom' && agent.blueprint?.mode !== 'live' && <Autopilot agent={agent} busy={busy} onSave={saveAutopilot} />}
        {run ? <ShowRun run={run} canManage={canManage} busy={busy} onDecide={decide} live={agent.blueprint?.mode === 'live'} /> : <p className="erp-muted">No runs yet. Run it now, or let the schedule start it.</p>}
      </Step>}
    </ol>

    <Tower tower={tower} canManage={canManage} busy={busy} onStatus={setStatus} onRetire={retireAgent}
      onOpen={id => { setSelected(id); history.replaceState(null, '', '/agent-builder?agent=' + id); }} />
  </div>;
}
