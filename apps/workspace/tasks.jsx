import React, {useEffect, useMemo, useRef, useState} from 'react';
import {Empty, PageHeader, Status, api, toMs, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';
import {RunResult} from './results.jsx';

const SAMPLES = {
  '26': ['[{"id":"OPP-01","stage":"qualified"},{"id":"OPP-02","stage":"proposal"},{"id":"OPP-03","stage":"qualified"}]', 'CRM opportunities with id and stage, or describe the request in plain words.'],
  '27': ['[{"id":"PO-01","status":"open"},{"id":"PO-02","status":"closed"},{"id":"PO-03","status":"open"}]', 'Purchase orders with id and status, or describe the request in plain words. To add records in your own ERP, use Agents in your systems.'],
  '29': ['[{"order":"FIN-100","line":"10","ordered":12,"received":9,"invoiced":9,"po_unit_minor":250,"invoice_unit_minor":250,"po_currency":"EUR","invoice_currency":"EUR"},{"order":"FIN-100","line":"20","ordered":12,"received":9,"invoiced":10,"po_unit_minor":250,"invoice_unit_minor":275,"po_currency":"EUR","invoice_currency":"EUR"}]', 'Invoice, receipt and purchase-order quantities per line; prices in minor units.'],
  '30': ['[{"sku":"SKU-001","expected":12,"counted":9},{"sku":"SKU-002","expected":4,"counted":4}]', 'Items with expected and counted quantities.'],
  '31': ['[{"order":"PO-100","line":"10","ordered":12,"received":9},{"order":"PO-100","line":"20","ordered":4,"received":5}]', 'Purchase-order lines with ordered and received quantities.'],
  '55': ['{"records":[{"region":"South","sales":120},{"region":"West","sales":95}],"columns":["sales"]}', 'JSON records and the columns to keep.'],
  '56': ['Monthly sales: 120, 95, 143, 110, 160', 'Numbers in any form, for example “120, 95, 143”.'],
  '57': ['Forecast the next 3 months from monthly sales of 120, 135, 150, 160, 172', 'At least 3 numbers and how far ahead to forecast.'],
};
const TEXT_EXAMPLE = {
  '2': 'Analyse the requirement: a dealer portal where distributors place orders, track dispatch and download invoices.',
  '3': 'What business capabilities does a mid-size auto-parts manufacturer need to automate first?',
  '4': 'Propose a solution architecture for a customer portal connected to our ERP.',
  '5': 'Break down the rollout of a new inventory app across 3 warehouses into tasks.',
  '18': 'Design a basic HTML landing page for a dental clinic with services, doctors and an appointment form.',
  '20': 'Review this function for problems: def total(xs): return sum(xs)/len(xs)',
  '23': 'Design a REST API for purchase requisitions with approval.',
  '24': 'Design database tables for a field-service app.',
  '99': 'Write functional test cases for a login page with OTP.',
};
const GOALS = [
  'Forecast next quarter sales from monthly numbers 120, 135, 150, 160, 172',
  'Write a polite reminder email to customers whose payment is 15 days late',
  'Design a simple web page for our dental clinic',
  'Make a checklist for opening a new shop in Pune',
];
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
// Schedules run in India time, so show their times in IST whatever the browser's zone is.
const istTime = seconds => new Date(seconds * 1000).toLocaleString('en-IN', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata'}) + ' IST';
const FILTERS = [['', 'All'], ['requires_review', 'Needs approval'], ['scheduled', 'Scheduled'], ['active', 'Running'], ['succeeded', 'Done'], ['failed', 'Failed'], ['draft', 'Drafts']];

export function SchedulePicker({value, onChange}) {
  const set = patch => onChange({...value, ...patch});
  return <div className="tk-cadence">
    <label>Repeat<select value={value.every} onChange={e => set({every: e.target.value})}>
      <option value="day">Every day</option><option value="weekdays">Weekdays (Mon–Fri)</option><option value="week">Every week</option>
      <option value="month">Every month</option><option value="hour">Every hour</option><option value="interval">Custom interval</option>
    </select></label>
    {['day', 'weekdays', 'week', 'month'].includes(value.every) && <label>At<input type="time" value={value.at || '09:00'} onChange={e => set({at: e.target.value})} required /></label>}
    {value.every === 'week' && <label>On<select value={value.weekday ?? 0} onChange={e => set({weekday: Number(e.target.value)})}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>}
    {value.every === 'month' && <label>Day<input type="number" min={1} max={28} value={value.day ?? 1} onChange={e => set({day: Number(e.target.value)})} /></label>}
    {value.every === 'hour' && <label>Minute<input type="number" min={0} max={59} value={value.minute ?? 0} onChange={e => set({minute: Number(e.target.value)})} /></label>}
    {value.every === 'interval' && <label>Every<select value={value.seconds ?? 3600} onChange={e => set({seconds: Number(e.target.value)})}>
      {[[900, '15 minutes'], [1800, '30 minutes'], [3600, '1 hour'], [7200, '2 hours'], [21600, '6 hours'], [43200, '12 hours'], [172800, '2 days']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select></label>}
    <span className="erp-muted tk-zone">India time (IST)</span>
  </div>;
}

function openAction(next) {
  try { sessionStorage.setItem('aadhi-action-idea', JSON.stringify({agent: next.agent, instruction: next.instruction})); } catch {}
  document.dispatchEvent(new CustomEvent('aadhi-action-idea', {detail: next}));
  window.aadhiNavigate?.(next.path || '/actions');
}

export function buildAsApp(code) {
  const requirement = 'Turn this page into a complete, working app and keep its design and content:\n' + code.slice(0, 3500);
  try { sessionStorage.setItem('aadhi-builder-idea', JSON.stringify({name: 'My page', requirement})); } catch {}
  document.dispatchEvent(new CustomEvent('aadhi-builder-idea', {detail: {name: 'My page', requirement}}));
  window.aadhiNavigate?.('/builder');
}

function TaskDetail({id, tenant, canRun, agentName, onChanged, onClose}) {
  const [item, setItem] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [cadence, setCadence] = useState({every: 'day', at: '09:00'});
  const [scheduling, setScheduling] = useState(false);
  const load = async () => { try { setItem(await api(tenant, '/tasks/' + id)); setError(''); } catch (e) { setError(e.message); } };
  useEffect(() => { setItem(null); load(); }, [id, tenant]);
  const live = item?.runs?.some(r => ['queued', 'running'].includes(r.status));
  useEffect(() => { if (!live) return undefined; const t = setInterval(load, 2500); return () => clearInterval(t); }, [live, id]);

  async function act(kind, fn) {
    setBusy(kind); setError('');
    try { await fn(); await load(); onChanged?.(); } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  const approveRun = () => act('run', async () => {
    const plan = item.open_plan;
    if (plan.status === 'requires_review') await api(tenant, `/plans/${plan.id}/review`, 'POST', {decision: 'approved'});
    await api(tenant, `/plans/${plan.id}/execute`, 'POST');
  });
  const reject = () => act('reject', () => api(tenant, `/plans/${item.open_plan.id}/review`, 'POST', {decision: 'rejected'}));
  const rerun = () => act('rerun', () => api(tenant, `/tasks/${id}/runs`, 'POST'));
  const schedule = () => act('schedule', async () => {
    const plan = item.open_plan || item.approved_plan;
    if (plan.status === 'requires_review') await api(tenant, `/plans/${plan.id}/review`, 'POST', {decision: 'approved'});
    await api(tenant, `/plans/${plan.id}/schedule`, 'POST', {cadence: {...cadence, tz_offset_minutes: 330}, label: item.description.slice(0, 200)});
    setScheduling(false);
  });
  const archive = () => act('archive', async () => { await api(tenant, `/tasks/${id}/archive`, 'POST', {archived: !item.archived}); if (!item.archived) onClose(); });
  const scheduleAction = (s, action) => act('s-' + s.id, () => action === 'run' ? api(tenant, `/schedules/${s.id}/run`, 'POST')
    : action === 'delete' ? api(tenant, `/schedules/${s.id}`, 'DELETE') : api(tenant, `/schedules/${s.id}`, 'PATCH', {paused: action === 'pause'}));

  if (error && !item) return <section className="ax-panel tk-detail"><p className="erp-error">{error}</p><button type="button" onClick={onClose}>Close</button></section>;
  if (!item) return <section className="ax-panel tk-detail"><p className="erp-muted">Loading the task…</p></section>;
  const plan = item.open_plan || item.approved_plan;
  return <section className="ax-panel tk-detail" aria-labelledby="tk-detail-title">
    <div className="ax-panel-head ax-row">
      <div><p className="ax-eyebrow">Task</p><h2 id="tk-detail-title">{workTitle(item.description, plan && agentName(plan.steps[0]?.agent_id)).slice(0, 160)}</h2>
        <small className="erp-muted">Created {when(toMs(item.created_at))}{item.archived ? ' · archived' : ''}</small></div>
      <span className="ax-row"><Status value={item.status} /><button type="button" className="ax-link" onClick={onClose}>Close</button></span>
    </div>
    {plan && <>
      <h3 className="tk-sub">Plan</h3>
      <ol className="ax-plan">{plan.steps.map((s, i) => <li key={i}><strong>{agentName(s.agent_id)}</strong><small>{workTitle(s.task).slice(0, 300)}</small></li>)}</ol>
    </>}
    {!plan && <div className="ax-note ax-row"><span>{item.plans.length ? 'The last plan was rejected.' : 'This task has no plan yet.'}</span>
      <button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={() => act('plan', () => api(tenant, `/jobs/${id}/plans`, 'POST'))}>{busy === 'plan' ? 'Planning…' : 'Let AI plan it'}</button></div>}
    {canRun ? <div className="ax-row tk-actions">
      {item.open_plan && <button type="button" className="ax-primary" onClick={approveRun} disabled={Boolean(busy)}>{busy === 'run' ? 'Starting…' : item.open_plan.status === 'requires_review' ? 'Approve and run now' : 'Run now'}</button>}
      {!item.open_plan && item.approved_plan && <button type="button" className="ax-primary" onClick={rerun} disabled={Boolean(busy)}>{busy === 'rerun' ? 'Starting…' : 'Run again'}</button>}
      {plan && <button type="button" onClick={() => setScheduling(!scheduling)} aria-expanded={scheduling}>Schedule…</button>}
      {item.open_plan?.status === 'requires_review' && <button type="button" onClick={reject} disabled={Boolean(busy)}>Reject</button>}
      <button type="button" className="ax-link" onClick={archive} disabled={Boolean(busy)}>{item.archived ? 'Restore task' : 'Archive task'}</button>
    </div> : item.open_plan?.status === 'requires_review' && <p className="ax-note">Waiting for an owner or admin to approve. They will find it here and in Approvals.</p>}
    {scheduling && <div className="tk-schedule">
      <SchedulePicker value={cadence} onChange={setCadence} />
      <button type="button" className="ax-primary" onClick={schedule} disabled={Boolean(busy)}>{busy === 'schedule' ? 'Scheduling…' : plan?.status === 'requires_review' ? 'Approve and schedule' : 'Save schedule'}</button>
      <p className="erp-muted">Each result appears below. You get a notification when it finishes or needs a look.</p>
    </div>}
    {error && <p className="erp-error" role="alert">{error}</p>}
    {item.schedules.length > 0 && <>
      <h3 className="tk-sub">Schedules</h3>
      <ul className="ax-list">{item.schedules.map(s => <li key={s.id} className="ax-history"><span><strong>{s.description}</strong>
        <small>{s.paused ? 'Paused' : 'Next run ' + istTime(s.next_at)}{s.run_count ? ` · ran ${s.run_count} times` : ''}</small></span>
        {canRun && <span className="ax-row">
          <button type="button" onClick={() => scheduleAction(s, 'run')} disabled={Boolean(busy)}>Run now</button>
          <button type="button" onClick={() => scheduleAction(s, s.paused ? 'resume' : 'pause')} disabled={Boolean(busy)}>{s.paused ? 'Resume' : 'Pause'}</button>
          <button type="button" className="ax-link" onClick={() => scheduleAction(s, 'delete')} disabled={Boolean(busy)}>Remove</button></span>}
      </li>)}</ul></>}
    <h3 className="tk-sub">Results</h3>
    {!item.runs.length ? <p className="erp-muted">No runs yet. Approve and run the plan to see the result here.</p> :
      item.runs.map((run, i) => <details key={run.id} className="tk-run" open={i === 0}>
        <summary><Status value={run.status} /> <span>{run.finished_at ? when(run.finished_at) : run.enqueued_at ? 'Started ' + when(run.enqueued_at) : 'Queued'}</span>{run.summary && <small>{run.summary}</small>}</summary>
        <RunResult run={run} steps={run.steps} agentName={agentName} onBuild={buildAsApp} onAction={openAction} />
      </details>)}
  </section>;
}

export function Tasks() {
  const path = useRoute();
  const active = path === '/tasks';
  const {ready, tenant, role} = useSession();
  const [catalogue, setCatalogue] = useState(null);
  const tasks = useTenantData('/tasks', {active, every: active ? 6000 : 0});
  const schedules = useTenantData('/schedules', {active, every: active ? 15000 : 0});
  const [agent, setAgent] = useState('ai');
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('');
  const [input, setInput] = useState('');
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('');
  const detail = useRef(null);
  const [open, setOpen] = useState(() => new URLSearchParams(location.search).get('task') || '');
  const [cadence, setCadence] = useState({every: 'day', at: '09:00'});
  const [showSchedule, setShowSchedule] = useState(false);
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
  useEffect(() => { if (active) { const t = new URLSearchParams(location.search).get('task'); if (t) setOpen(t); } }, [active]);
  const categories = useMemo(() => [...new Set((catalogue || []).map(a => a.category))].sort(), [catalogue]);
  const shown = useMemo(() => (catalogue || []).filter(a => (!category || a.category === category) &&
    (!query || (a.name + ' ' + a.category).toLowerCase().includes(query.toLowerCase()))), [catalogue, query, category]);
  const agentName = id => (catalogue || []).find(a => String(a.id) === String(id))?.name || 'Agent ' + id;
  const chosen = (catalogue || []).find(a => String(a.id) === agent);
  const list = (tasks.data || []).filter(t => !filter || (filter === 'active' ? ['queued', 'running'].includes(t.status) : t.status === filter));

  function pick(id) {
    setAgent(id); setPlan(null); setError('');
    setInput(id === 'ai' ? '' : (SAMPLES[id]?.[0] || TEXT_EXAMPLE[id] || ''));
  }
  function openTask(id) {
    setOpen(id);
    // The task opens above the list, so bring it into view.
    if (id) setTimeout(() => detail.current?.scrollIntoView({block: 'start', behavior: 'smooth'}), 50);
    history.replaceState(null, '', id ? '/tasks?task=' + id : '/tasks');
  }
  async function makePlan(event) {
    event.preventDefault(); setBusy('plan'); setError(''); setPlan(null);
    try {
      const job = await api(tenant, '/jobs', 'POST', {description: input.trim(), source: 'tasks'});
      tasks.reload();
      const created = await api(tenant, `/jobs/${job.id}/plans`, 'POST', agent === 'ai' ? undefined : {agent_id: agent});
      setPlan({...created, job_id: job.id}); tasks.reload();
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function approve(withSchedule) {
    setBusy(withSchedule ? 'schedule' : 'run'); setError('');
    try {
      await api(tenant, `/plans/${plan.id}/review`, 'POST', {decision: 'approved'});
      if (withSchedule) await api(tenant, `/plans/${plan.id}/schedule`, 'POST', {cadence: {...cadence, tz_offset_minutes: 330}, label: input.trim().slice(0, 200)});
      else await api(tenant, `/plans/${plan.id}/execute`, 'POST');
      const job = plan.job_id; setPlan(null); setInput(''); setShowSchedule(false);
      tasks.reload(); schedules.reload(); openTask(job);
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  if (!ready) return null;
  const counts = (tasks.data || []).reduce((acc, t) => { acc[t.status] = (acc[t.status] || 0) + 1; return acc; }, {});
  return <div className="ax-page">
    <PageHeader eyebrow="Work" title="Tasks & schedules">
      Describe a job in your own words. Aadhi shows you its plan, and once you approve, it does the work now or on a schedule. The result appears on this page.
    </PageHeader>

    <div ref={detail} className="tk-anchor">{open && <TaskDetail id={open} tenant={tenant} canRun={canRun} agentName={agentName} onChanged={() => { tasks.reload(); schedules.reload(); }} onClose={() => openTask('')} />}</div>

    <section className="ax-panel" aria-labelledby="task-new">
      <div className="ax-panel-head"><h2 id="task-new">New task</h2><p>Write what you want, or start from an example. Include any numbers or details the agent needs.</p></div>
      <div className="tk-pick-row">
        <button type="button" className="ax-agent-card tk-ai" aria-pressed={agent === 'ai'} onClick={() => pick('ai')}>
          <span className="at-status" data-tone="warn">Recommended</span><strong>Let AI choose the agents</strong><small>Best for most tasks. Aadhi picks who does what.</small></button>
        <details className="tk-agents" open={agent !== 'ai'}>
          <summary>{agent !== 'ai' && chosen ? <>Agent: <strong>{chosen.name}</strong> (change)</> : 'Or choose a specific agent'}</summary>
          <div className="ax-filters">
            <label className="ax-search"><span className="visually-hidden">Search agents</span><input type="search" placeholder="Search agents" value={query} onChange={e => setQuery(e.target.value)} /></label>
            <label><span className="visually-hidden">Category</span><select value={category} onChange={e => setCategory(e.target.value)}><option value="">All categories</option>{categories.map(c => <option key={c}>{c}</option>)}</select></label>
          </div>
          {!catalogue ? <p className="erp-muted">Loading agents…</p> : <div className="ax-agent-grid ax-pick">
            {shown.slice(0, 60).map(a => <button key={a.id} type="button" className="ax-agent-card" aria-pressed={agent === String(a.id)} onClick={() => pick(String(a.id))}>
              <span className="at-status" data-tone={SAMPLES[a.id] ? 'info' : 'good'}>{SAMPLES[a.id] ? 'Works with data' : 'Expert'}</span>
              <strong>{a.name}</strong><small>{a.category}</small></button>)}
            {shown.length > 60 && <p className="erp-muted">Showing 60 of {shown.length}. Search to narrow the list.</p>}
          </div>}
        </details>
      </div>
      <form onSubmit={makePlan} method="post" className="tk-form">
        <label htmlFor="task-input">{agent === 'ai' ? 'What do you want done?' : 'Task for ' + (chosen?.name || 'the agent')}</label>
        {SAMPLES[agent] && <p className="erp-muted">{SAMPLES[agent][1]}</p>}
        <textarea id="task-input" rows={4} value={input} onChange={e => setInput(e.target.value)} required maxLength={10000}
          placeholder={agent === 'ai' ? 'e.g. Forecast next quarter sales from 120, 135, 150, 160, 172' : 'Describe the task'} />
        {agent === 'ai' && !input && <div className="mk-chips" role="group" aria-label="Examples">{GOALS.map(g => <button key={g} type="button" onClick={() => setInput(g)}>{g}</button>)}</div>}
        <button className="ax-primary" disabled={Boolean(busy) || !input.trim()}>{busy === 'plan' ? (agent === 'ai' ? 'Choosing agents and planning…' : 'Planning…') : 'Prepare plan'}</button>
        {error && <p className="erp-error" role="alert">{error}</p>}
      </form>
      {plan && <div className="tk-plan" aria-live="polite">
        <div className="ax-row"><h3 className="tk-sub">Review the plan</h3><Status value={plan.status} />
          {plan.planner === 'rules' && <small className="erp-muted">Agents chosen by Aadhi</small>}</div>
        <ol className="ax-plan">{(plan.steps || []).map((s, i) => <li key={i}><strong>{agentName(s.agent_id)}</strong><small>{workTitle(s.task).slice(0, 280)}</small></li>)}</ol>
        {canRun ? <>
          <div className="ax-row">
            <button type="button" className="ax-primary" onClick={() => approve(false)} disabled={Boolean(busy)}>{busy === 'run' ? 'Starting…' : 'Approve and run now'}</button>
            <button type="button" onClick={() => setShowSchedule(!showSchedule)} aria-expanded={showSchedule}>Approve and schedule…</button>
            <button type="button" className="ax-link" onClick={() => openTask(plan.job_id)}>Save for later</button>
          </div>
          {showSchedule && <div className="tk-schedule"><SchedulePicker value={cadence} onChange={setCadence} />
            <button type="button" className="ax-primary" onClick={() => approve(true)} disabled={Boolean(busy)}>{busy === 'schedule' ? 'Scheduling…' : 'Approve and schedule'}</button></div>}
        </> : <p className="ax-note">Saved and sent for approval. An owner or admin approves it here or in Approvals; you will get a notification with the result.</p>}
      </div>}
    </section>

    <div className="ax-columns tk-columns">
      <section className="ax-panel" aria-labelledby="task-list">
        <div className="ax-panel-head"><h2 id="task-list">Your tasks</h2><p>Select a task to see its plan, results and schedules.</p></div>
        <div className="mk-chips tk-filters" role="group" aria-label="Filter tasks">{FILTERS.map(([k, l]) => <button key={k || 'all'} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>
          {l}{k && k !== 'active' && counts[k] ? ` (${counts[k]})` : ''}</button>)}</div>
        {!tasks.data ? <p className="erp-muted">Loading tasks…</p> : !list.length ? <Empty title={filter ? 'No tasks here' : 'No tasks yet'}>Describe a goal above to create the first one.</Empty> :
          <ul className="ax-list tk-list">{list.slice(0, 40).map(t => <li key={t.id}>
            <button type="button" className="tk-row" aria-current={open === t.id ? 'true' : undefined} onClick={() => openTask(open === t.id ? '' : t.id)}>
              <span><strong>{workTitle(t.description, t.agents[0] && agentName(t.agents[0])).slice(0, 140)}</strong>
                <small>{t.agents.length ? t.agents.map(agentName).join(' → ') : 'No plan yet'} · {when(toMs(t.created_at))}
                  {t.schedules.length ? ' · ' + t.schedules[0].description : ''}</small>
                {t.latest_run?.summary && <small className="tk-summary">{t.latest_run.summary}</small>}</span>
              <Status value={t.status} />
            </button></li>)}</ul>}
      </section>
      <section className="ax-panel" aria-labelledby="task-schedules">
        <div className="ax-panel-head"><h2 id="task-schedules">Schedules</h2><p>Tasks that repeat, and when each runs next.</p></div>
        {!(schedules.data || []).length ? <Empty title="No schedules">To repeat a task, choose “Approve and schedule” when you review its plan.</Empty> :
          <ul className="ax-list">{schedules.data.map(s => <li key={s.id} className="ax-history">
            <span><strong>{s.description || 'Recurring'}</strong>
              <small>{s.job_description ? workTitle(s.job_description).slice(0, 90) + ' · ' : ''}{s.paused ? 'Paused' : 'Next ' + istTime(s.next_at)}</small></span>
            <span className="ax-row">{s.last_status && <Status value={s.last_status} />}{s.job_id && <button type="button" className="ax-link" onClick={() => openTask(s.job_id)}>Open</button>}</span>
          </li>)}</ul>}
      </section>
    </div>
  </div>;
}
