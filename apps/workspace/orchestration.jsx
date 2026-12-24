import React, {useEffect, useMemo, useState} from 'react';
import {Empty, PageHeader, Status, api, useRoute, useTenantData, when} from './ui.jsx';
import {Markdown} from './results.jsx';

const IDEAS = ['Every morning, check what is overdue in our application, prepare a reminder for each person and give me a short summary',
  'Read our open orders and stock, tell me what we will run out of this week and write a message to the suppliers',
  'Look at our customers and open leads, and write a follow-up plan for this week'];
const GOAL = {planning: ['Planning', 'info'], active: ['Working', 'info'], needs_you: ['Needs you', 'warn'], paused: ['Paused', 'muted'], scheduled: ['Waiting for its next time', 'info'],
  done: ['Finished', 'good'], cancelled: ['Stopped', 'muted']};
const STEP = {waiting: ['Up next', 'muted'], running: ['Working', 'info'], needs_you: ['Needs you', 'warn'], done: ['Done', 'good'], failed: ['Did not work', 'bad'], skipped: ['Skipped', 'muted']};
const KINDS = {app: 'Your application', outside: 'Outside helper', agent: 'Your agent', expert: 'Aadhi expert', ask: 'You'};
const Pill = ({of, value}) => <span className="at-status" data-tone={(of[value] || [])[1] || 'muted'}>{(of[value] || [value])[0]}</span>;
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const soon = ms => new Date(ms).toLocaleString('en-IN', {weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});

function NewGoal({tenant, onCreated}) {
  const [goal, setGoal] = useState('');
  const [every, setEvery] = useState('');
  const [at, setAt] = useState('09:00');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      const cadence = every ? {every, at, ...(every === 'week' ? {weekday: 0} : {})} : null;
      const made = await api(tenant, '/goals', 'POST', {goal: goal.trim(), cadence});
      setGoal(''); setEvery(''); onCreated(made);
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  return <form className="ax-panel" onSubmit={submit} method="post">
    <div className="ax-panel-head"><h2>What do you want to get done?</h2>
      <p>Give the goal, not the steps. The coordinator plans it, gives each step to the agent that fits, and finds another way when something does not work. It asks you before anything is added, sent or changed.</p></div>
    <label><span className="visually-hidden">Your goal</span><textarea rows={3} value={goal} onChange={e => setGoal(e.target.value)} required minLength={8} maxLength={4000} placeholder={IDEAS[0]} /></label>
    <div className="mk-chips" role="group" aria-label="Examples">{IDEAS.map(i => <button key={i} type="button" onClick={() => setGoal(i)}>{i}</button>)}</div>
    <div className="or-when">
      <label>How often<select value={every} onChange={e => setEvery(e.target.value)}><option value="">Once, now</option><option value="day">Every day</option><option value="weekdays">Every weekday</option><option value="week">Every Monday</option></select></label>
      {every && <label>At (India time)<input type="time" value={at} onChange={e => setAt(e.target.value)} required /></label>}
      <button className="ax-primary" disabled={busy}>{busy ? 'Starting…' : 'Start'}</button>
    </div>
    {every && <p className="erp-muted">It runs once now, so that you can check it, and then {every === 'day' ? 'every day' : every === 'week' ? 'every Monday' : 'every weekday'}.</p>}
    {error && <p className="erp-error" role="alert">{error}</p>}
  </form>;
}

function Column({title, items, empty, tone, onOpen}) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(0, 5);
  return <section className="or-column" data-tone={tone} aria-label={title}>
    <h2>{title} <span>{items.length}</span></h2>
    {!items.length && <p className="erp-muted">{empty}</p>}
    <ul>{shown.map(c => {
      const goal = c.link.startsWith('/orchestration?goal=') && c.link.split('=')[1];
      const inside = <><small>{c.who}</small><strong>{c.title}</strong><span>{c.part_of}{c.progress ? ` · ${c.progress[0]} of ${c.progress[1]}` : ''}{c.at ? ` · ${c.at > Date.now() ? soon(c.at) : when(c.at)}` : ''}</span>
        {c.status && <Status value={c.status} />}</>;
      return <li key={c.id + c.title}>{goal ? <button type="button" className="or-card" onClick={() => onOpen(goal)}>{inside}</button> : <a className="or-card" data-page href={c.link}>{inside}</a>}</li>;
    })}</ul>
    {items.length > shown.length && <button type="button" className="ax-link" onClick={() => setAll(true)}>Show all {items.length}</button>}
  </section>;
}

function WhoSelect({team, value, onChange}) {
  const groups = useMemo(() => {
    const found = new Map();
    for (const o of team) found.set(o.group, [...(found.get(o.group) || []), o]);
    return [...found];
  }, [team]);
  return <select value={value} onChange={e => onChange(e.target.value)} required>
    {!team.some(o => o.ref === value) && <option value={value}>Choose who does it</option>}
    {groups.map(([name, members]) => <optgroup key={name} label={name}>{members.map(o => <option key={o.ref} value={o.ref}>{o.kind === 'app' ? (o.access === 'read' ? 'Read: ' : 'Add: ') : ''}{o.name}{o.enabled ? '' : ' (turned off)'}</option>)}</optgroup>)}
  </select>;
}

/** The steps still to do, as the person wants them. */
function EditPlan({tenant, goal, steps, onSaved, onClose}) {
  const {data: team, error: teamError} = useTenantData('/orchestration/team');
  const [rows, setRows] = useState(() => steps.map(s => ({key: s.id, id: s.id, title: s.title, instruction: s.instruction, uses: s.uses, together: s.together})));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const set = (i, change) => setRows(rows.map((r, j) => j === i ? {...r, ...change} : r));
  const move = (i, by) => { const next = [...rows]; const [row] = next.splice(i, 1); next.splice(i + by, 0, row); setRows(next); };
  async function save(event) {
    event.preventDefault(); setBusy(true); setError('');
    try { onSaved(await api(tenant, `/goals/${goal.id}/steps`, 'PUT', {steps: rows.map(({key, ...r}) => r)})); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  if (!team) return <p className={teamError ? 'erp-error' : 'erp-muted'} role="status">{teamError || 'Loading your agents…'}</p>;
  return <form className="or-edit" onSubmit={save}>
    <h3>Change what is still to do</h3>
    {rows.map((r, i) => <fieldset key={r.key}><legend>Step {i + 1} to do</legend>
      <label>What should be done<textarea rows={2} required minLength={3} maxLength={1800} value={r.instruction} onChange={e => set(i, {instruction: e.target.value, title: r.id && r.title !== r.instruction ? r.title : e.target.value.slice(0, 120)})} /></label>
      <label>Who does it<WhoSelect team={team} value={r.uses} onChange={uses => set(i, {uses})} /></label>
      {i > 0 && <label className="ax-check"><input type="checkbox" checked={r.together} onChange={e => set(i, {together: e.target.checked})} /><span>At the same time as the step before it</span></label>}
      <div className="ax-row ax-start">
        <button type="button" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move step ${i + 1} up`}>↑ Earlier</button>
        <button type="button" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label={`Move step ${i + 1} down`}>↓ Later</button>
        <button type="button" className="ax-link" onClick={() => setRows(rows.filter((_, j) => j !== i))}>Remove</button></div>
    </fieldset>)}
    <div className="ax-row ax-start"><button type="button" onClick={() => setRows([...rows, {key: 'new' + Date.now(), id: null, title: '', instruction: '', uses: '', together: false}])} disabled={rows.length >= 12}>Add a step</button></div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    <div className="ax-row ax-start"><button className="ax-primary" disabled={busy}>{busy ? 'Saving…' : 'Save the plan'}</button><button type="button" onClick={onClose}>Leave it as it was</button></div>
  </form>;
}

/** What the person decides when a step stops for them. */
function Need({tenant, goal, step, canManage, onChanged}) {
  const [text, setText] = useState('');
  const [always, setAlways] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const need = step.need || {kind: '', text: ''};
  async function act(call) {
    setBusy(true); setError('');
    try { const next = await call(); onChanged(next?.steps ? next : null); setText(''); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const decide = (action, more) => act(() => api(tenant, `/goals/${goal.id}/steps/${step.id}`, 'POST', {action, ...more}));
  const batch = approve => act(() => api(tenant, `/approvals/action/${need.action}`, 'POST', {approve, always: approve && always}));
  const [, cid, ...tool] = step.uses.split(':');
  const allow = () => act(async () => {
    await api(tenant, `/connectors/${cid}/tools/${encodeURIComponent(tool.join(':'))}`, 'PUT', {enabled: true});
    return api(tenant, `/goals/${goal.id}/steps/${step.id}`, 'POST', {action: 'retry'});
  });
  const skip = <button type="button" className="ax-link" disabled={busy} onClick={() => decide('skip')}>Skip this step</button>;
  const permanent = need.can_always_allow && canManage && <label className="ax-check"><input type="checkbox" checked={always} onChange={e => setAlways(e.target.checked)} />
    <span>From now on, do this without asking me <small>You can stop this in Approvals.</small></span></label>;
  return <div className="or-need">
    {need.kind === 'answer' ? <form onSubmit={e => { e.preventDefault(); decide('answer', {text}); }}>
      <label>{need.text}<textarea rows={2} required maxLength={2000} value={text} onChange={e => setText(e.target.value)} /></label>
      <div className="ax-row ax-start"><button className="ax-primary" disabled={busy}>Answer</button>{skip}</div></form>
    : <><p>{need.text}</p>
      {need.invented && <p className="ax-warning">These are made-up examples, because you asked for samples.</p>}
      {need.details && <details><summary>See exactly what is sent</summary><pre className="ax-json">{need.details}</pre></details>}
      {(need.kind === 'batch' || need.kind === 'approval') && (canManage ? <>{permanent}<div className="ax-row ax-start">
        <button type="button" className="ax-primary" disabled={busy} onClick={() => need.kind === 'batch' ? batch(true) : decide('approve', {always})}>Approve</button>
        <button type="button" disabled={busy} onClick={() => need.kind === 'batch' ? batch(false) : decide('reject')}>No</button>
        {need.kind === 'batch' && <a className="ax-link" data-page href={'/actions?open=' + need.action}>Check or change every record</a>}</div></> : <p className="erp-muted">An owner or admin approves this.</p>)}
      {need.kind === 'run' && <a className="ax-button" data-page href={need.link}>Review and approve</a>}
      {need.kind === 'permission' && <div className="ax-row ax-start">{canManage ? <button type="button" className="ax-primary" disabled={busy} onClick={allow}>Allow it</button> : <span className="erp-muted">Ask an owner or admin to allow it.</span>}{skip}</div>}
      {need.kind === 'stuck' && <div className="ax-row ax-start"><button type="button" className="ax-primary" disabled={busy} onClick={() => decide('retry')}>Try again</button>{skip}</div>}
      {need.kind === 'check' && <div className="ax-row ax-start"><button type="button" className="ax-primary" disabled={busy} onClick={() => decide('done')}>I checked, it was done</button>
        <button type="button" disabled={busy} onClick={() => decide('retry')}>It was not done. Try again</button>{skip}</div>}
      {need.kind === 'stuck' && <p className="erp-muted">Or write below what should be done instead.</p>}</>}
    {error && <p className="erp-error" role="alert">{error}</p>}
  </div>;
}

function Goal({id, tenant, canManage, version, onChanged, onClose}) {
  const [goal, setGoal] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [editing, setEditing] = useState(false);
  const [message, setMessage] = useState('');
  const load = () => api(tenant, '/goals/' + encodeURIComponent(id)).then(g => { setGoal(g); setError(''); }).catch(e => setError(e.message));
  useEffect(() => { load(); }, [id, version]);
  if (!goal) return <section className="ax-panel" id="or-goal"><p className={error ? 'erp-error' : 'erp-muted'} role="status">{error || 'Opening the goal…'}</p></section>;
  const changed = next => { if (next) setGoal(next); else load(); onChanged(); };
  async function control(action) {
    if (action === 'cancel' && !confirm('Stop this goal? Steps that are not done are left out. What was already saved or sent is not undone.')) return;
    setBusy(action); setError('');
    try { changed(await api(tenant, `/goals/${goal.id}/${action}`, 'POST')); } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function tell(event) {
    event.preventDefault(); setBusy('tell'); setError('');
    try { changed(await api(tenant, `/goals/${goal.id}/messages`, 'POST', {text: message.trim()})); setMessage(''); setEditing(false); } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  const editable = ['active', 'needs_you', 'paused', 'scheduled'].includes(goal.status);
  const todo = goal.status === 'scheduled' ? goal.steps.filter(s => !s.added) : goal.steps.filter(s => s.status === 'waiting');
  const button = (action, label) => <button type="button" disabled={Boolean(busy)} onClick={() => control(action)}>{label}</button>;
  return <section className="ax-panel or-goal" id="or-goal" aria-labelledby="or-goal-title">
    <div className="ax-panel-head ax-row"><h2 id="or-goal-title">{goal.title}</h2><Pill of={GOAL} value={goal.status} /></div>
    <p className="erp-muted">{goal.goal !== goal.title && <>{goal.goal}<br /></>}{goal.repeats ? `${goal.repeats}${goal.next_at && goal.status === 'scheduled' ? ', next ' + soon(goal.next_at) : ''} · ` : ''}started {when(goal.created_at)}</p>
    <div className="ax-row ax-start">
      {['active', 'needs_you', 'scheduled'].includes(goal.status) && button('pause', 'Pause')}
      {goal.status === 'paused' && <button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={() => control('resume')}>Continue</button>}
      {editable && !editing && <button type="button" onClick={() => setEditing(true)}>Change the plan</button>}
      {['done', 'cancelled', 'scheduled'].includes(goal.status) && button('again', 'Run again now')}
      {goal.repeats && button('stop_repeating', 'Stop repeating')}
      {!['done', 'cancelled'].includes(goal.status) && button('cancel', 'Stop this goal')}
      <button type="button" className="ax-link" onClick={onClose}>Close</button></div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {goal.summary && <div className="or-summary rx-result"><Markdown text={goal.summary} /></div>}
    {goal.status === 'planning' && <p className="ax-note" role="status"><span className="erp-spinner" aria-hidden="true" /> The coordinator is planning the steps. You can leave this page.</p>}
    {goal.thinking && goal.status === 'active' && <p className="ax-note" role="status"><span className="erp-spinner" aria-hidden="true" /> The coordinator is checking the results.</p>}
    <ol className="or-steps">{goal.steps.filter(s => !editing || !todo.includes(s)).map(s => <li key={s.id} data-state={s.status}>
      <div className="ax-row or-step-head"><strong>{s.title}</strong><Pill of={STEP} value={s.status} /></div>
      <small>{KINDS[s.kind] || 'Agent'} · {s.who}{s.together ? ' · at the same time as the step before' : ''}{s.added ? ' · added by the coordinator' : ''}</small>
      {s.instruction !== s.title && s.status !== 'done' && s.need?.kind !== 'answer' && <p className="erp-muted">{s.instruction}</p>}
      {s.waiting_until && <p className="erp-muted">Tries again at {soon(s.waiting_until)}</p>}
      {s.error && s.status !== 'needs_you' && <p className="erp-muted">{s.error}</p>}
      {s.status === 'needs_you' && <Need tenant={tenant} goal={goal} step={s} canManage={canManage} onChanged={changed} />}
      {s.result && <details><summary>See the result</summary><div className="rx-result"><Markdown text={s.result} /></div></details>}
      {s.link && <a className="ax-link" data-page href={s.link}>Follow every record</a>}
    </li>)}</ol>
    {editing && <EditPlan tenant={tenant} goal={goal} steps={todo} onClose={() => setEditing(false)} onSaved={g => { setEditing(false); changed(g); }} />}
    <form className="or-tell" onSubmit={tell}>
      <label>{['done', 'cancelled'].includes(goal.status) ? 'Something missing? Tell the coordinator' : 'Tell the coordinator what to change'}
        <textarea rows={2} required minLength={3} maxLength={2000} value={message} onChange={e => setMessage(e.target.value)} placeholder="e.g. Leave out the supplier message, and add the totals per month" /></label>
      <button className="ax-primary" disabled={Boolean(busy) || goal.status === 'planning'}>{busy === 'tell' ? 'Sending…' : 'Send'}</button></form>
    <details><summary>Everything that happened</summary><ul className="or-log">{goal.log.map((l, i) => <li key={i}><small>{l.who} · {when(l.at)}</small><span>{l.text}</span></li>)}</ul></details>
  </section>;
}

export function Orchestration() {
  const active = useRoute() === '/orchestration';
  const {data, error, reload, ready, tenant} = useTenantData('/orchestration', {active, every: active ? 4000 : 0});
  const [open, setOpen] = useState('');
  const [note, setNote] = useState('');
  useEffect(() => {
    const read = () => { if (location.pathname === '/orchestration') setOpen(new URLSearchParams(location.search).get('goal') || ''); };
    read();
    document.addEventListener('aadhi-route', read);
    return () => document.removeEventListener('aadhi-route', read);
  }, []);
  useEffect(() => { setOpen(o => new URLSearchParams(location.search).get('goal') === o ? o : ''); }, [tenant]);
  if (!active || !ready) return null;
  function show(id) {
    setOpen(id);
    history.replaceState(null, '', '/orchestration' + (id ? '?goal=' + encodeURIComponent(id) : ''));
    if (id) setTimeout(() => document.getElementById('or-goal')?.scrollIntoView({block: 'start', behavior: 'smooth'}), 60);
  }
  async function resumeAll() {
    try { await api(tenant, '/control/resume', 'POST'); setNote('Agents are on again.'); reload(); } catch (e) { setNote(e.message); }
  }
  const current = data?.missions.find(m => m.id === open);
  return <div className="ax-page">
    <PageHeader eyebrow="Work" title="Orchestration">
      Every agent at work in one place: what it does now, what comes next and what needs you. Give a goal, and change the plan whenever you want.
    </PageHeader>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {note && <p className="ax-note" role="status">{note}</p>}
    {data?.stopped && <p className="erp-error" role="alert">All agents are stopped for your organization. {data.can_manage ? <button type="button" className="ax-link" onClick={resumeAll}>Turn agents back on</button> : 'Ask an owner or admin to turn them back on.'}</p>}
    {!data && !error && <p className="erp-muted" role="status">Looking at what your agents are doing…</p>}
    {data && <div className="or-board">
      <Column title="Needs you" tone="warn" items={data.needs_you} empty="Nothing is waiting for you." onOpen={show} />
      <Column title="Doing now" tone="info" items={data.now} empty="No agent is working right now." onOpen={show} />
      <Column title="Up next" items={data.next} empty="Nothing is planned." onOpen={show} />
      <Column title="Done, last 24 hours" tone="good" onOpen={show} empty="Nothing yet." items={[...data.missions.filter(m => m.finished_at > Date.now() - 86400000 && ['done', 'scheduled'].includes(m.status))
        .map(m => ({id: m.id, who: 'Goal', title: m.title, part_of: `${m.done} of ${plural(m.total, 'step')}`, link: '/orchestration?goal=' + m.id, at: m.finished_at})), ...data.done]} />
    </div>}
    {open && <Goal key={open} id={open} tenant={tenant} canManage={Boolean(data?.can_manage)} version={current ? current.updated_at + current.status + current.thinking + current.steps.map(s => s.status).join() : ''} onChanged={reload} onClose={() => show('')} />}
    <NewGoal tenant={tenant} onCreated={g => { reload(); show(g.id); }} />
    {data && <section className="ax-panel"><div className="ax-panel-head"><h2>Goals</h2></div>
      {!data.missions.length && <Empty title="No goals yet">Give the first one above. You see each step here while the agents work.</Empty>}
      <ul className="ax-list">{data.missions.map(m => <li key={m.id} className="ax-history">
        <span><strong>{m.title}</strong><small>{m.total ? `${m.done} of ${plural(m.total, 'step')} done` : 'Planning'}{m.repeats ? ' · ' + m.repeats : ''} · {when(m.updated_at)}</small></span>
        <span className="ax-row"><Pill of={GOAL} value={m.status} /><button type="button" className="ax-link" aria-label={`Open ${m.title}`} onClick={() => show(m.id)}>Open</button></span></li>)}</ul></section>}
    {data && <section className="ax-panel"><div className="ax-panel-head"><h2>Helpers outside Aadhi</h2>
      <p>{data.helpers.length ? `The coordinator can also use ${data.helpers.join(', ')}.` : 'The coordinator can also hand steps to your own workflows and agents, once you connect them.'} They wait for your approval, like every other change.</p></div>
      <div className="ax-row ax-start"><a className="ax-button" data-page href="/integrations?connect=rest_n8n">Connect an n8n workflow</a><a className="ax-button" data-page href="/integrations?connect=rest_hermes">Connect Hermes</a><a className="ax-button" data-page href="/integrations?connect=rest_openclaw">Connect OpenClaw</a></div></section>}
  </div>;
}
