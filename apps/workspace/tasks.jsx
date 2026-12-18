import React, {useEffect, useMemo, useState} from 'react';
import {Empty, JsonView, PageHeader, Status, api, toMs, useRoute, useSession, useTenantData, when} from './ui.jsx';

const SAMPLES = {
  '26': ['[{"id":"OPP-01","stage":"qualified"},{"id":"OPP-02","stage":"proposal"},{"id":"OPP-03","stage":"qualified"}]', 'CRM opportunities with id and stage.'],
  '27': ['[{"id":"PO-01","status":"open"},{"id":"PO-02","status":"closed"},{"id":"PO-03","status":"open"}]', 'Purchase orders with id and status. For full reviews use the ERP Agent page.'],
  '29': ['[{"order":"FIN-100","line":"10","ordered":12,"received":9,"invoiced":9,"po_unit_minor":250,"invoice_unit_minor":250,"po_currency":"EUR","invoice_currency":"EUR"},{"order":"FIN-100","line":"20","ordered":12,"received":9,"invoiced":10,"po_unit_minor":250,"invoice_unit_minor":275,"po_currency":"EUR","invoice_currency":"EUR"}]', 'Invoice, receipt and purchase-order quantities per line; prices in minor units.'],
  '30': ['[{"sku":"SKU-001","expected":12,"counted":9},{"sku":"SKU-002","expected":4,"counted":4}]', 'Items with expected and counted quantities.'],
  '31': ['[{"order":"PO-100","line":"10","ordered":12,"received":9},{"order":"PO-100","line":"20","ordered":4,"received":5}]', 'Purchase-order lines with ordered and received quantities.'],
  '55': ['{"records":[{"region":"South","sales":120},{"region":"West","sales":95}],"columns":["sales"]}', 'JSON records and the columns to keep.'],
  '56': ['[120, 95, 143, 110, 160]', 'A list of numbers.'],
  '57': ['{"history":[120,135,150,160,172],"periods":3}', 'Numeric history and how many periods to forecast.'],
};
const TEXT_EXAMPLE = {
  '2': 'Analyse the requirement: a dealer portal where distributors place orders, track dispatch and download invoices.',
  '3': 'What business capabilities does a mid-size auto-parts manufacturer need to automate first?',
  '4': 'Propose a solution architecture for a customer portal connected to our ERP.',
  '5': 'Break down the rollout of a new inventory app across 3 warehouses into tasks.',
  '18': 'Suggest a clean dashboard layout for a plant manager.',
  '20': 'Review this function for problems: def total(xs): return sum(xs)/len(xs)',
  '22': 'How should we refactor a 3,000-line billing module?',
  '23': 'Design a REST API for purchase requisitions with approval.',
  '24': 'Design database tables for a field-service app.',
  '98': 'Plan the QA approach for an ERP upgrade.',
  '99': 'Write functional test cases for a login page with OTP.',
};
const INTERVALS = [[3600, 'Every hour'], [21600, 'Every 6 hours'], [86400, 'Every day'], [604800, 'Every week']];

function Result({run}) {
  const [json, setJson] = useState(false);
  if (!run) return null;
  return <div className="ax-result">
    <div className="ax-row"><Status value={run.status} /><button type="button" className="ax-link" onClick={() => setJson(!json)}>{json ? 'Show summary' : 'Show JSON'}</button></div>
    {json ? <JsonView value={run} /> : (run.results || []).map((r, i) => {
      const text = typeof r?.output === 'string' ? r.output : null;
      return <div key={i} className="ax-output">{text ? <p>{text}</p> : <JsonView value={r} />}</div>;
    })}
    {run.error && <p className="erp-error">{run.error}</p>}
  </div>;
}

export function Tasks() {
  const path = useRoute();
  const active = path === '/tasks';
  const {ready, tenant, role} = useSession();
  const [catalogue, setCatalogue] = useState(null);
  const jobs = useTenantData('/jobs?source=tasks', {active});
  const schedules = useTenantData('/schedules', {active});
  const [agent, setAgent] = useState('');
  const [query, setQuery] = useState('');
  const [input, setInput] = useState('');
  const [plan, setPlan] = useState(null);
  const [run, setRun] = useState(null);
  const [interval, setInterval_] = useState(86400);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const canRun = role === 'owner' || role === 'admin';

  useEffect(() => {
    Promise.all([fetch('/api/agents').then(r => r.json()), fetch('/api/agents/capabilities').then(r => r.json())])
      .then(([list, caps]) => { const all = Array.isArray(list) ? list : list.agents; const ok = new Set(caps.supported); setCatalogue(all.filter(a => ok.has(String(a.id)))); })
      .catch(() => setCatalogue([]));
  }, []);
  useEffect(() => {
    const onDraft = event => { if (event.detail?.id) pick(String(event.detail.id)); };
    document.addEventListener('aadhi-agent-draft', onDraft);
    return () => document.removeEventListener('aadhi-agent-draft', onDraft);
  }, []);
  useEffect(() => {
    if (!run || !['queued', 'running'].includes(run.status)) return undefined;
    const timer = setTimeout(async () => { try { setRun(await api(tenant, '/runs/' + run.id)); } catch (e) { setError(e.message); } }, 2000);
    return () => clearTimeout(timer);
  }, [run, tenant]);
  const shown = useMemo(() => (catalogue || []).filter(a => !query || (a.name + a.category).toLowerCase().includes(query.toLowerCase())), [catalogue, query]);
  const chosen = (catalogue || []).find(a => String(a.id) === agent);

  function pick(id) {
    setAgent(id); setPlan(null); setRun(null); setError('');
    setInput(id === 'ai' ? '' : (SAMPLES[id]?.[0] || TEXT_EXAMPLE[id] || ''));
  }
  async function makePlan(event) {
    event.preventDefault(); setBusy('plan'); setError(''); setRun(null); setNote('');
    try {
      const job = await api(tenant, '/jobs', 'POST', {description: input.trim(), source: 'tasks'});
      const created = await api(tenant, `/jobs/${job.id}/plans`, 'POST', agent === 'ai' ? undefined : {agent_id: agent});
      setPlan(created); jobs.reload();
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function approveAndRun() {
    setBusy('run'); setError('');
    try {
      await api(tenant, `/plans/${plan.id}/review`, 'POST', {decision: 'approved'});
      setPlan({...plan, status: 'approved'});
      const queued = await api(tenant, `/plans/${plan.id}/execute`, 'POST');
      setRun({id: queued.id, status: 'queued', results: []});
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function approveAndSchedule() {
    setBusy('schedule'); setError('');
    try {
      if (plan.status !== 'approved') await api(tenant, `/plans/${plan.id}/review`, 'POST', {decision: 'approved'});
      setPlan({...plan, status: 'approved'});
      await api(tenant, `/plans/${plan.id}/schedule`, 'POST', {interval_seconds: Number(interval)});
      setNote('Scheduled. The first run starts at the next interval; each run appears in Execution Monitoring.'); schedules.reload();
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function scheduleAction(s, action) {
    try {
      if (action === 'delete') await api(tenant, `/schedules/${s.id}`, 'DELETE');
      else await api(tenant, `/schedules/${s.id}`, 'PATCH', {paused: action === 'pause'});
      schedules.reload();
    } catch (e) { setNote(e.message); }
  }

  if (!ready) return null;
  return <div className="ax-page">
    <PageHeader eyebrow="Automate" title="Tasks & schedules">
      Run any ready agent once or on a schedule. Pick an agent, give it the input, approve the plan, and see the result here.
    </PageHeader>
    <section className="ax-panel" aria-labelledby="task-pick">
      <div className="ax-panel-head ax-row"><h2 id="task-pick">1. Choose an agent</h2>
        <label className="ax-search"><span className="visually-hidden">Search agents</span><input type="search" placeholder="Search agents" value={query} onChange={e => setQuery(e.target.value)} /></label></div>
      {!catalogue ? <p className="erp-muted">Loading agents…</p> : <div className="ax-agent-grid ax-pick">
        <button type="button" className="ax-agent-card" aria-pressed={agent === 'ai'} onClick={() => pick('ai')}>
          <span className="at-status" data-tone="warn">AI planner</span><strong>Let AI choose the agents</strong><small>Describe the goal; the planner builds a multi-step plan.</small></button>
        {shown.map(a => <button key={a.id} type="button" className="ax-agent-card" aria-pressed={agent === String(a.id)} onClick={() => pick(String(a.id))}>
          <span className="at-status" data-tone={SAMPLES[a.id] ? 'info' : 'good'}>{SAMPLES[a.id] ? 'Structured data' : 'Text'}</span>
          <strong>{a.name}</strong><small>{a.category}</small></button>)}
      </div>}
    </section>
    {agent && <form className="ax-panel" onSubmit={makePlan} method="post" aria-labelledby="task-input">
      <div className="ax-panel-head"><h2 id="task-input">2. {agent === 'ai' ? 'Describe the goal' : 'Give ' + (chosen?.name || 'the agent') + ' its input'}</h2>
        {SAMPLES[agent] && <p>{SAMPLES[agent][1]} A sample is filled in so you can run it straight away.</p>}</div>
      <label><span className="visually-hidden">Task input</span><textarea rows={SAMPLES[agent] ? 5 : 3} value={input} onChange={e => setInput(e.target.value)} required maxLength={10000}
        placeholder={agent === 'ai' ? 'e.g. Forecast next quarter sales from these monthly numbers: 120, 135, 150, 160, 172' : ''} /></label>
      <button className="ax-primary" disabled={Boolean(busy) || !input.trim()}>{busy === 'plan' ? 'Planning…' : 'Prepare plan'}</button>
      {error && <p className="erp-error" role="alert">{error}</p>}
    </form>}
    {plan && <section className="ax-panel" aria-labelledby="task-plan">
      <div className="ax-panel-head ax-row"><h2 id="task-plan">3. Review and run</h2><Status value={plan.status} /></div>
      <ol className="ax-plan">{(plan.steps || []).map((s, i) => <li key={i}><strong>{(catalogue || []).find(a => String(a.id) === String(s.agent_id))?.name || 'Agent ' + s.agent_id}</strong>
        <small>{String(s.task).slice(0, 240)}</small></li>)}</ol>
      {canRun ? <div className="ax-row">
        <button type="button" className="ax-primary" onClick={approveAndRun} disabled={Boolean(busy) || Boolean(run)}>{busy === 'run' ? 'Starting…' : 'Approve and run now'}</button>
        <label className="ax-inline">or<select value={interval} onChange={e => setInterval_(e.target.value)}>{INTERVALS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <button type="button" onClick={approveAndSchedule} disabled={Boolean(busy)}>Approve and schedule</button>
      </div> : <p className="ax-note">Sent for approval. An owner or admin approves it in Control Tower.</p>}
      {note && <p className="ax-note" role="status">{note}</p>}
      {run && <Result run={run} />}
    </section>}
    <div className="ax-columns">
      <section className="ax-panel" aria-labelledby="task-list">
        <div className="ax-panel-head"><h2 id="task-list">Your tasks</h2><p>Only tasks created here. ERP Agent and App Builder work is on their own pages and in Execution Monitoring.</p></div>
        {!(jobs.data || []).length ? <Empty title="No tasks yet">Choose an agent above to create the first one.</Empty> :
          <ul className="ax-list">{jobs.data.slice(0, 12).map(j => <li key={j.id} className="ax-history"><span><strong>{j.description.slice(0, 140)}</strong><small>{when(toMs(j.created_at))}</small></span><Status value={j.status} /></li>)}</ul>}
      </section>
      <section className="ax-panel" aria-labelledby="task-schedules">
        <div className="ax-panel-head"><h2 id="task-schedules">Schedules</h2></div>
        {!(schedules.data || []).length ? <Empty title="No schedules">Approve a plan and choose “Approve and schedule”.</Empty> :
          <ul className="ax-list">{schedules.data.map(s => <li key={s.id} className="ax-history">
            <span><strong>{INTERVALS.find(([v]) => v === s.interval_seconds)?.[1] || `Every ${Math.round(s.interval_seconds / 60)} min`}</strong>
              <small>{s.paused ? 'Paused' : 'Next run ' + when(toMs(s.next_at))}</small></span>
            {canRun && <span className="ax-row">
              <button type="button" onClick={() => scheduleAction(s, s.paused ? 'resume' : 'pause')}>{s.paused ? 'Resume' : 'Pause'}</button>
              <button type="button" onClick={() => scheduleAction(s, 'delete')}>Remove</button></span>}
          </li>)}</ul>}
      </section>
    </div>
  </div>;
}
