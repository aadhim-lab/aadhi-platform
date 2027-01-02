import React, {useEffect, useMemo, useRef, useState} from 'react';
import {PageHeader, Status, api, useRoute, useTenantData, when} from './ui.jsx';
import {Icon} from './nav.jsx';
import {Markdown} from './results.jsx';

const IDEAS = [
  ['Find suppliers', 'Find 5 suppliers of packing boxes in Pune, with phone number, website and what they offer'],
  ['Compare before I buy', 'Compare three billing software products for a small shop in India, with prices, and tell me which one to take'],
  ['Build an app', 'I need an app to book appointments for my clinic'],
  ['News every morning', 'Every morning, give me the five most important news items for small shops in India, with links', 'day'],
  ['Overdue reminders', 'Every morning, check what is overdue in our application, prepare a reminder for each person and give me a short summary', 'day'],
];
const GOAL = {planning: ['Planning', 'info'], active: ['Working', 'info'], needs_you: ['Needs you', 'warn'], paused: ['Paused', 'muted'], scheduled: ['Waiting for its next time', 'info'],
  done: ['Finished', 'good'], cancelled: ['Stopped', 'muted'], draft: ['Not started', 'muted']};
const STEP = {waiting: ['Up next', 'muted'], running: ['Working', 'info'], needs_you: ['Needs you', 'warn'], done: ['Done', 'good'], failed: ['Did not work', 'bad'], skipped: ['Skipped', 'muted']};
const KINDS = {app: 'Your application', make: 'Made by Aadhi', outside: 'Outside helper', agent: 'Your agent', expert: 'Aadhi expert', ask: 'You'};
const ICONS = {app: 'plug', make: 'factory', outside: 'flow', agent: 'agent', expert: 'spark', ask: 'user'};
const MAX_STEPS = 12;
const Pill = ({of, value}) => <span className="at-status" data-tone={(of[value] || [])[1] || 'muted'}>{(of[value] || [value])[0]}</span>;
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const soon = ms => new Date(ms).toLocaleString('en-IN', {weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});
const memberName = o => (o.kind === 'app' ? (o.access === 'read' ? 'Read: ' : 'Add: ') : '') + o.name;

/* The plan as columns: steps in one column run at the same time. */
const toStages = steps => steps.reduce((all, s, i) => { if (i && s.together) all[all.length - 1].push(s); else all.push([s]); return all; }, []);
const toSteps = stages => stages.filter(g => g.length).flatMap(g => g.map((s, i) => ({...s, together: i > 0})));

/** One box for everything: say what you want, and Aadhi does it or shows its plan first. */
export function NewGoal({tenant, onCreated, onBuild, heading: Heading = 'h2'}) {
  const [goal, setGoal] = useState('');
  const [every, setEvery] = useState('');
  const [at, setAt] = useState('09:00');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault();
    const hold = event.nativeEvent.submitter?.value === 'plan';
    setBusy(hold ? 'plan' : 'start'); setError('');
    try {
      const cadence = every ? {every, at, ...(every === 'week' ? {weekday: 0} : {})} : null;
      onCreated(await api(tenant, '/goals', 'POST', {goal: goal.trim(), cadence, hold}));
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  return <form className="ax-panel st-start" onSubmit={submit} method="post">
    <Heading>What do you want to get done?</Heading>
    <textarea aria-label="Your goal" rows={3} value={goal} onChange={e => setGoal(e.target.value)} required minLength={8} maxLength={4000} placeholder="Say it in your own words, for example: find 5 suppliers of cake boxes in Pune with phone numbers" />
    <div className="mk-chips" role="group" aria-label="Examples">{IDEAS.map(([name, text, when_]) => <button key={name} type="button" onClick={() => { setGoal(text); setEvery(when_ || ''); }}>{name}</button>)}</div>
    <div className="or-when">
      <label>How often<select value={every} onChange={e => setEvery(e.target.value)}><option value="">Once, now</option><option value="day">Every day</option><option value="weekdays">Every weekday</option><option value="week">Every Monday</option></select></label>
      {every && <label>At (India time)<input type="time" value={at} onChange={e => setAt(e.target.value)} required /></label>}
      <button className="ax-primary" value="start" disabled={Boolean(busy)}>{busy === 'start' ? 'Starting…' : 'Start'}</button>
      <button value="plan" disabled={Boolean(busy)}>{busy === 'plan' ? 'Planning…' : 'Show me the plan first'}</button>
    </div>
    <p className="erp-muted">Aadhi starts at once and asks you before it adds, sends or changes anything in your systems. Do you know the steps already? <button type="button" className="ax-link" onClick={onBuild}>Build it myself</button></p>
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
      <div className="ax-row ax-start"><button className="ax-primary" disabled={busy}>Answer</button>{/\bconnect\b/i.test(need.text) && <a className="ax-button" data-page href="/integrations">Connect a system</a>}{skip}</div></form>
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

/** Everyone who can do a step: drag onto the plan, or tap to add. */
function Team({team, error, at, onAdd, onClose, canAdd, onDrag}) {
  const [find, setFind] = useState('');
  const [open, setOpen] = useState('');
  const groups = useMemo(() => {
    const found = new Map();
    const words = find.trim().toLowerCase();
    for (const o of team || []) if (!words || (o.group + ' ' + o.name).toLowerCase().includes(words)) found.set(o.group, [...(found.get(o.group) || []), o]);
    return [...found];
  }, [team, find]);
  const own = (team || []).some(o => o.kind === 'outside' && !o.ref.startsWith('tool:ready_'));
  const [ready, setReady] = useState([]);
  useEffect(() => { if (team) fetch('/api/connectors/directory').then(r => r.json()).then(all => setReady(all.filter(t => t.ready && !team.some(o => o.ref.startsWith(`tool:${t.id}:`))))).catch(() => {}); }, [team]);
  return <aside className="st-side" id="st-team" aria-label="Team">
    <div className="ax-row st-side-head"><h3>{at === null ? 'Team' : 'Who does this step?'}</h3>{at !== null && <button type="button" className="ax-link" onClick={onClose}>Cancel</button>}</div>
    <p className="erp-muted">{canAdd ? 'Drag onto the plan, or tap to add.' : 'These can work for you.'}</p>
    <input type="search" aria-label="Find a member" placeholder="Find…" value={find} onChange={e => setFind(e.target.value)} />
    {!team && <p className={error ? 'erp-error' : 'erp-muted'} role="status">{error || 'Loading your team…'}</p>}
    {groups.map(([name, members], i) => {
      const all = open === name || Boolean(find);
      return <section key={name}><h4>{name}</h4><ul>{(all ? members : members.slice(0, i > 2 ? 3 : 5)).map(o => <li key={o.ref}>
        <button type="button" className="st-member" data-kind={o.kind} disabled={!canAdd} draggable={canAdd} onDragStart={e => { e.dataTransfer.setData('text/plain', o.name); e.dataTransfer.effectAllowed = 'copyMove'; onDrag({member: o}); }}
          onDragEnd={() => onDrag(null)} onClick={() => onAdd(o)}><Icon name={ICONS[o.kind]} /><span>{memberName(o)}</span></button></li>)}</ul>
        {!all && members.length > (i > 2 ? 3 : 5) && <button type="button" className="ax-link" onClick={() => setOpen(name)}>Show all {members.length}</button>}</section>;
    })}
    {team && (!own || ready.length > 0) && <section><h4>More helpers</h4>
      {ready.length > 0 && <><p className="erp-muted">Ready to use, run by Aadhi:</p><ul>{ready.map(t => <li key={t.id}><a className="ax-link" data-page href={'/integrations?connect=' + t.id}>Turn on {t.name}</a></li>)}</ul></>}
      {!own && <><p className="erp-muted">{ready.length ? 'Or use your own:' : 'Use your own workflows and agents as members of the team.'}</p>
      <ul>{[['rest_n8n', 'n8n'], ['rest_hermes', 'Hermes'], ['rest_openclaw', 'OpenClaw']].map(([id, name]) => <li key={id}><a className="ax-link" data-page href={'/integrations?connect=' + id}>Connect {name}</a></li>)}</ul></>}</section>}
  </aside>;
}

/** One card of the plan, opened. */
function StepPanel({step, team, editable, place, onSave, onMove, onRemove, onClose}) {
  const [instruction, setInstruction] = useState(step.instruction);
  const field = useRef(null);
  useEffect(() => { setInstruction(step.instruction); if (editable && !step.instruction) field.current?.focus(); }, [step.key]);
  return <aside className="st-side" id="st-step" aria-label="This step">
    <div className="ax-row st-side-head"><h3>{step.title || 'New step'}</h3><button type="button" className="ax-link" onClick={onClose}>Close</button></div>
    <div className="ax-row"><small>{KINDS[step.kind] || 'Agent'} · {step.who}</small>{step.status && step.status !== 'draft' && <Pill of={STEP} value={step.status} />}</div>
    {step.error && <p className="ax-warning">{step.error}</p>}
    {step.waiting_until && <p className="erp-muted">Tries again at {soon(step.waiting_until)}</p>}
    {editable ? <form onSubmit={e => { e.preventDefault(); onSave({instruction: instruction.trim(), title: step.title && step.instruction ? step.title : instruction.trim().slice(0, 120)}); }}>
      <label>What should be done<textarea ref={field} rows={4} required minLength={3} maxLength={1800} value={instruction} onChange={e => setInstruction(e.target.value)} placeholder={step.kind === 'ask' ? 'The question for you' : 'e.g. Write a short report of what is overdue'} /></label>
      {(instruction.trim() !== step.instruction || !step.instruction) && <button className="ax-primary">Save</button>}
      <label>Who does it<WhoSelect team={team || []} value={step.uses} onChange={uses => onSave({uses})} /></label>
      <div className="ax-row ax-start">
        <button type="button" disabled={!place.earlier} onClick={() => onMove('earlier')}>← Earlier</button>
        <button type="button" disabled={!place.later} onClick={() => onMove('later')}>Later →</button>
        {place.alone ? place.earlier && <button type="button" onClick={() => onMove('join')}>Same time as the step before</button> : <button type="button" onClick={() => onMove('split')}>On its own</button>}
        <button type="button" className="ax-link" onClick={onRemove}>Remove</button></div>
    </form> : step.instruction !== step.title && <p>{step.instruction}</p>}
    {step.result && <><h4>Result</h4><div className="rx-result st-result"><Markdown text={step.result} /></div></>}
    {step.link && <a className="ax-link" data-page href={step.link}>Follow every record</a>}
  </aside>;
}

function Node({step, n, selected, editable, onOpen, onDrag}) {
  return <button type="button" className="st-node" data-kind={step.kind} data-state={step.instruction ? step.status : 'open'} aria-pressed={selected} draggable={editable}
    onDragStart={e => { e.dataTransfer.setData('text/plain', step.title); e.dataTransfer.effectAllowed = 'copyMove'; onDrag({key: step.key}); }} onDragEnd={() => onDrag(null)} onClick={onOpen}>
    <span className="st-node-who"><Icon name={ICONS[step.kind] || 'agent'} /><small>{step.who}</small></span>
    <strong>{step.title || 'Say what to do'}</strong>
    {step.status && step.status !== 'draft' && <Pill of={STEP} value={step.status} />}<span className="visually-hidden">Step {n}</span></button>;
}

function Gap({open, live, onAdd, onDrop, dragging, label}) {
  const [over, setOver] = useState(false);
  return <li className="st-gap" data-live={live} data-drop={Boolean(dragging) && open} data-over={over && open} onDragOver={e => { if (open && dragging) { e.preventDefault(); setOver(true); } }}
    onDragLeave={() => setOver(false)} onDrop={e => { e.preventDefault(); setOver(false); if (open) onDrop(); }}>
    {open && <button type="button" aria-label={label} title="Add a step here" onClick={onAdd}>+</button>}</li>;
}

/** What the person wanted: ready to read, copy or keep as a file. */
function Result({title, text}) {
  const [copied, setCopied] = useState(false);
  async function copy() { try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* the text can still be selected */ } }
  function save() {
    const link = Object.assign(document.createElement('a'), {href: URL.createObjectURL(new Blob([text], {type: 'text/markdown'})), download: (title.replace(/[^\p{L}\p{N}]+/gu, '-').slice(0, 60) || 'result') + '.md'});
    link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  return <section className="or-result" aria-label="Result"><div className="rx-result"><Markdown text={text} /></div>
    {text.length > 300 && <div className="ax-row ax-start"><button type="button" onClick={copy}>{copied ? 'Copied' : 'Copy'}</button><button type="button" onClick={save}>Save as a file</button></div>}</section>;
}

/** The plan as a picture. `goal` is null while the person builds a new one. */
function Studio({goal, start, team, teamError, tenant, canManage, onChanged, onClose, onCopy}) {
  const [rows, setRows] = useState(goal ? null : start.steps);
  const [text, setText] = useState(goal ? '' : start.goal);
  const [picked, setPicked] = useState(null);
  const [at, setAt] = useState(null); // the place that "+" was pressed at
  const [dragging, setDragging] = useState(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const counter = useRef(0);
  const canvas = useRef(null);
  const status = goal?.status || 'draft';
  const names = useMemo(() => new Map((team || []).map(o => [o.ref, o])), [team]);
  const server = (goal?.steps || []).map(s => ({...s, key: s.id}));
  const known = new Map(server.map(s => [s.id, s]));
  const steps = rows ? rows.map(r => {
    const o = names.get(r.uses);
    return {status: goal ? 'waiting' : 'draft', ...(known.get(r.id) || {}), ...r, ...(o ? {kind: o.kind, who: o.kind === 'app' || o.kind === 'outside' || o.kind === 'make' ? `${o.group}: ${o.name}` : o.name} : {})};
  }) : server;
  const mayEdit = ['draft', 'active', 'needs_you', 'paused', 'scheduled'].includes(status);
  const editable = s => mayEdit && (status === 'scheduled' ? !s.added : !s.status || s.status === 'waiting' || s.status === 'draft');
  const stages = toStages(steps);
  const firstOpen = status === 'scheduled' ? 0 : stages.reduce((last, g, i) => g.some(s => !editable(s)) ? i + 1 : last, 0);
  const canAdd = mayEdit && steps.filter(editable).length < MAX_STEPS;
  const chosen = steps.find(s => s.key === picked);
  const stageOf = key => stages.findIndex(g => g.some(s => s.key === key));
  const needs = status === 'needs_you' ? steps.filter(s => s.status === 'needs_you') : [];
  const working = steps.find(s => s.status === 'running');
  const [planOpen, setPlanOpen] = useState(!goal);
  const showTeam = planOpen || at !== null || status === 'draft' || status === 'paused' && !steps.some(s => s.started_at);
  const now = stages.findIndex(g => g.some(s => ['running', 'needs_you'].includes(s.status)));
  useEffect(() => { // keep the step that is worked on in view
    const box = canvas.current, node = now >= 0 && box?.querySelectorAll('.st-stage')[now + 1];
    if (node && box.scrollWidth > box.clientWidth) box.scrollTo({left: node.offsetLeft - box.clientWidth / 3, behavior: 'smooth'});
  }, [now]);
  const show = id => { if (matchMedia('(max-width: 960px)').matches) setTimeout(() => document.getElementById(id)?.scrollIntoView({block: 'nearest', behavior: 'smooth'}), 60); };

  async function run(name, call) {
    setBusy(name); setError('');
    try { return await call(); } catch (e) { setError(e.message); return null; } finally { setBusy(''); }
  }
  /** Shows the new plan at once and keeps it, as soon as every step says what to do. */
  async function change(next, pick = picked) {
    setRows(next); setPicked(pick); setAt(null);
    if (!goal || next.some(s => s.instruction.length < 3)) return;
    const kept = next.filter(editable), index = kept.findIndex(s => s.key === pick);
    const saved = await run('save', () => api(tenant, `/goals/${goal.id}/steps`, 'PUT', {steps: kept.map(({id, title, instruction, uses, together}) => ({id: id || null, title: title.slice(0, 200), instruction, uses, together: Boolean(together)}))}));
    if (saved) { onChanged(saved); if (index >= 0) setPicked(saved.steps[saved.steps.length - kept.length + index]?.id || null); }
    setRows(null);
  }
  function place(step, stage, join) {
    const without = stages.map(g => g.filter(s => s.key !== step.key));
    if (join) without[stage].push(step); else without.splice(stage, 0, [step]);
    change(toSteps(without), step.key);
  }
  function add(o, stage = at ?? stages.length, join = false) {
    const ready = o.kind === 'app' && o.access === 'read' ? `Read “${o.name}”` : o.kind === 'agent' ? `Do your usual work: ${o.name}` : '';
    place({key: 'new' + (counter.current += 1), id: null, title: ready, instruction: ready, uses: o.ref, kind: o.kind}, stage, join);
    show('st-step');
  }
  function drop(stage, join = false) {
    const moving = dragging; setDragging(null);
    if (!moving) return;
    if (moving.member) add(moving.member, stage, join);
    else { const step = steps.find(s => s.key === moving.key); if (step && !(join && stageOf(step.key) === stage)) place(step, stage, join); }
  }
  function move(how) {
    const i = stageOf(chosen.key), alone = stages[i].length === 1;
    if (how === 'join') place(chosen, i - 1, true);
    else if (how === 'split') place(chosen, i + 1);
    else if (how === 'earlier') place(chosen, alone ? i - 1 : i);
    else place(chosen, alone ? i + 2 : i + 1);
  }
  const control = action => {
    if (action === 'cancel' && !confirm('Stop this goal? Steps that are not done are left out. What was already saved or sent is not undone.')) return;
    run(action, async () => onChanged(await api(tenant, `/goals/${goal.id}/${action}`, 'POST')));
  };
  const button = (action, label, main) => <button type="button" className={main ? 'ax-primary' : undefined} disabled={Boolean(busy)} onClick={() => control(action)}>{label}</button>;
  async function begin() {
    if (!steps.length || steps.some(s => s.instruction.length < 3)) { setError(steps.length ? 'Say what to do in every step. The open ones have a dashed border.' : 'Add at least one step.'); return; }
    const made = await run('start', () => api(tenant, '/goals', 'POST', {goal: text.trim(), steps: steps.map(({title, instruction, uses, together}) => ({title, instruction, uses, together: Boolean(together)}))}));
    if (made) onChanged(made);
  }
  async function tell(event) {
    event.preventDefault();
    const next = await run('tell', () => api(tenant, `/goals/${goal.id}/messages`, 'POST', {text: message.trim()}));
    if (next) { setMessage(''); setPicked(null); onChanged(next); }
  }
  let n = 0;
  return <section className="ax-panel or-goal" id="or-goal" aria-labelledby="or-goal-title">
    <div className="ax-row"><button type="button" className="ax-link" onClick={onClose}>← All goals</button></div>
    <div className="ax-panel-head ax-row"><h2 id="or-goal-title">{goal ? goal.title : 'Build your own plan'}</h2><Pill of={GOAL} value={status} /></div>
    <div className="ax-row ax-start">
      {!goal && <button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={begin}>{busy === 'start' ? 'Starting…' : 'Start'}</button>}
      {status === 'paused' && button('resume', steps.some(s => s.started_at) ? 'Continue' : 'Start', true)}
      {['active', 'needs_you', 'scheduled'].includes(status) && button('pause', 'Pause')}
      {['done', 'cancelled', 'scheduled'].includes(status) && button('again', 'Run again')}
      {['done', 'cancelled'].includes(status) && <button type="button" onClick={() => onCopy(goal)}>Change it and run again</button>}
      {goal?.repeats && button('stop_repeating', 'Stop repeating')}
      {goal && !['done', 'cancelled'].includes(status) && button('cancel', 'Stop this goal')}
      {goal?.repeats && <span className="erp-muted">{goal.repeats}{goal.next_at && status === 'scheduled' ? ', next ' + soon(goal.next_at) : ''}</span>}</div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {status === 'paused' && !steps.some(s => s.started_at) && <p className="ax-note">This is the plan. Change what you like, then press Start.</p>}
    {needs.map(s => <div key={s.id} className="st-need"><strong>{s.title}</strong><Need tenant={tenant} goal={goal} step={s} canManage={canManage} onChanged={onChanged} /></div>)}
    {goal && ['planning', 'active'].includes(status) && <p className="or-now" role="status"><span className="erp-spinner" aria-hidden="true" /><span><strong>{status === 'planning' ? 'Choosing who does what' : working ? working.title : 'Checking the results'}</strong>
      <small>{working ? working.who + '. ' : ''}You can leave this page. You get a message when it is done.</small></span></p>}
    {goal?.summary && <div className="or-summary rx-result"><Markdown text={goal.summary} /></div>}
    {goal?.deliverable && goal.deliverable.trim() !== goal.summary?.trim() && <Result key={goal.deliverable} title={goal.title} text={goal.deliverable} />}
    <div className="st-body">
      <div className="st-canvas" ref={canvas}><ol className="st-flow" aria-label="The plan">
        <li className="st-stage"><div className="st-node st-end" data-state="done"><small>Goal</small>{goal ? <strong>{goal.goal}</strong>
          : <textarea aria-label="Name of this plan" rows={3} maxLength={4000} value={text} onChange={e => setText(e.target.value)} placeholder="What is this for? (you can leave this empty)" />}</div></li>
        {status === 'planning' && <><li className="st-gap" data-live="true" /><li className="st-stage"><div className="st-node st-ghost" role="status"><span className="erp-spinner" aria-hidden="true" /> Choosing the agents and the steps. You can leave this page.</div></li></>}
        {status !== 'planning' && stages.map((g, i) => <React.Fragment key={g[0].key}>
          <Gap open={canAdd && i >= firstOpen} live={g.some(s => s.status === 'running')} dragging={dragging} label={`Add a step before step ${n + 1}`} onAdd={() => { setAt(i); setPicked(null); show('st-team'); }} onDrop={() => drop(i)} />
          <li className="st-stage" data-together={g.length > 1} onDragOver={e => { if (dragging && canAdd && i >= firstOpen - 1) e.preventDefault(); }} onDrop={e => { e.preventDefault(); if (canAdd && i >= firstOpen - 1) drop(i, true); }}>
            {g.length > 1 && <small className="st-same">At the same time</small>}
            {g.map(s => { n += 1; return <Node key={s.key} step={s} n={n} selected={picked === s.key} editable={editable(s)} onDrag={setDragging} onOpen={() => { setAt(null); setPicked(s.key); show('st-step'); }} />; })}</li>
        </React.Fragment>)}
        {status !== 'planning' && <><Gap open={canAdd} live={Boolean(goal?.thinking)} dragging={dragging} label="Add a step at the end" onAdd={() => { setAt(stages.length); setPicked(null); show('st-team'); }} onDrop={() => drop(stages.length)} />
          <li className="st-stage"><div className="st-node st-end" data-state={status === 'done' || status === 'scheduled' ? 'done' : 'waiting'}><small>Result</small><strong>{goal?.thinking && status === 'active' ? 'Checking the results' : status === 'done' || status === 'scheduled' ? 'Finished' : 'A short answer for you'}</strong></div></li></>}
      </ol></div>
      {chosen ? <StepPanel key={chosen.key} step={chosen} team={team} editable={editable(chosen)} onClose={() => { setPicked(null); if (rows && goal) setRows(null); }}
        place={{earlier: stageOf(chosen.key) > firstOpen || stages[stageOf(chosen.key)].length > 1, later: stageOf(chosen.key) < stages.length - 1 || stages[stageOf(chosen.key)].length > 1, alone: stages[stageOf(chosen.key)].length === 1}}
        onSave={values => change(steps.map(s => s.key === chosen.key ? {...s, ...values} : s))} onMove={move} onRemove={() => change(toSteps(stages.map(g => g.filter(s => s.key !== chosen.key))), null)} />
        : mayEdit && showTeam && <Team team={team} error={teamError} at={at} canAdd={canAdd} onAdd={add} onClose={() => setAt(null)} onDrag={setDragging} />}
    </div>
    {goal && mayEdit && !showTeam && !chosen && <button type="button" className="ax-link" onClick={() => setPlanOpen(true)}>Add or change steps</button>}
    {goal && <form className="or-tell" onSubmit={tell}>
      <label>{['done', 'cancelled'].includes(status) ? 'Something missing? Say it in your own words' : 'Or say what to change in your own words'}
        <textarea rows={2} required minLength={3} maxLength={2000} value={message} onChange={e => setMessage(e.target.value)} placeholder="e.g. Leave out the supplier message, and add the totals per month" /></label>
      <button className="ax-primary" disabled={Boolean(busy) || status === 'planning'}>{busy === 'tell' ? 'Sending…' : 'Send'}</button></form>}
    {goal && <details><summary>Everything that happened</summary><ul className="or-log">{goal.log.map((l, i) => <li key={i}><small>{l.who} · {when(l.at)}</small><span>{l.text}</span></li>)}</ul></details>}
  </section>;
}

function Goal({id, tenant, version, onChanged, ...rest}) {
  const [goal, setGoal] = useState(null);
  const [error, setError] = useState('');
  const load = () => api(tenant, '/goals/' + encodeURIComponent(id)).then(g => { setGoal(g); setError(''); }).catch(e => setError(e.message));
  useEffect(() => { load(); }, [id, version]);
  if (!goal) return <section className="ax-panel" id="or-goal"><p className={error ? 'erp-error' : 'erp-muted'} role="status">{error || 'Opening the goal…'}</p>
    <button type="button" className="ax-link" onClick={rest.onClose}>← All goals</button></section>;
  return <Studio goal={goal} tenant={tenant} {...rest} onChanged={next => { if (next) setGoal(next); else load(); onChanged(); }} />;
}

/** A goal in the list, with its steps as a small picture. */
export const GoalCard = ({m, onOpen}) => <li><button type="button" className="st-card" onClick={onOpen} aria-label={`Open ${m.title}`}>
  <span className="ax-row"><strong>{m.title}</strong><Pill of={GOAL} value={m.status} /></span>
  <span className="st-dots" aria-hidden="true">{m.steps.map(s => <i key={s.id} data-state={s.status} title={s.title} />)}</span>
  <small>{m.total ? `${m.done} of ${plural(m.total, 'step')} done` : 'Planning'}{m.repeats ? ' · ' + m.repeats : ''} · {when(m.updated_at)}</small></button></li>;

export function Orchestration() {
  const active = useRoute() === '/orchestration';
  const {data, error, reload, ready, tenant} = useTenantData('/orchestration', {active, every: active ? 4000 : 0});
  const {data: team, error: teamError} = useTenantData('/orchestration/team', {active});
  const [open, setOpen] = useState('');
  const [draft, setDraft] = useState(null);
  const [view, setView] = useState('goals');
  const [note, setNote] = useState('');
  useEffect(() => {
    const read = () => { if (location.pathname === '/orchestration') { const asked = new URLSearchParams(location.search); setOpen(asked.get('goal') || ''); setDraft(asked.get('build') ? {goal: '', steps: []} : null); } };
    read();
    document.addEventListener('aadhi-route', read);
    return () => document.removeEventListener('aadhi-route', read);
  }, []);
  useEffect(() => { setOpen(o => new URLSearchParams(location.search).get('goal') === o ? o : ''); }, [tenant]);
  if (!active || !ready) return null;
  function show(id) {
    setOpen(id); setDraft(null);
    history.replaceState(null, '', '/orchestration' + (id ? '?goal=' + encodeURIComponent(id) : ''));
    scrollTo({top: 0});
  }
  const build = from => { show(''); setDraft({goal: from?.goal || '', steps: (from?.steps || []).filter(s => !s.added).map((s, i) => ({key: 'copy' + i, id: null, title: s.title, instruction: s.instruction, uses: s.uses, together: s.together}))}); };
  async function resumeAll() {
    try { await api(tenant, '/control/resume', 'POST'); setNote('Agents are on again.'); reload(); } catch (e) { setNote(e.message); }
  }
  const current = data?.missions.find(m => m.id === open);
  const shared = {tenant, team, teamError, canManage: Boolean(data?.can_manage), onClose: () => show(''), onCopy: build};
  const finished = data ? data.missions.filter(m => m.finished_at > Date.now() - 86400000 && ['done', 'scheduled'].includes(m.status))
    .map(m => ({id: m.id, who: 'Goal', title: m.title, part_of: `${m.done} of ${plural(m.total, 'step')}`, link: '/orchestration?goal=' + m.id, at: m.finished_at})) : [];
  return <div className="ax-page">
    {!open && !draft && <PageHeader title="Orchestration">Say what you want done. Aadhi picks the agents and shows you every step, and you can change the plan at any time.</PageHeader>}
    {error && <p className="erp-error" role="alert">{error}</p>}
    {note && <p className="ax-note" role="status">{note}</p>}
    {data?.stopped && <p className="erp-error" role="alert">All agents are stopped for your organization. {data.can_manage ? <button type="button" className="ax-link" onClick={resumeAll}>Turn agents back on</button> : 'Ask an owner or admin to turn them back on.'}</p>}
    {open && <Goal key={open} id={open} {...shared} version={current ? current.updated_at + current.status + current.thinking + current.steps.map(s => s.status).join() : ''} onChanged={reload} />}
    {draft && <Studio key={draft.goal + draft.steps.length} goal={null} start={draft} {...shared} onChanged={g => { reload(); show(g.id); }} />}
    {!open && !draft && <>
      <NewGoal tenant={tenant} onCreated={g => { reload(); show(g.id); }} onBuild={() => build(null)} />
      <div className="st-tabs" role="group" aria-label="Show">
        <button type="button" aria-pressed={view === 'goals'} onClick={() => setView('goals')}>My goals</button>
        <button type="button" aria-pressed={view === 'work'} onClick={() => setView('work')}>What every agent does{data?.needs_you.length ? ` (${data.needs_you.length} need you)` : ''}</button></div>
      {!data && !error && <p className="erp-muted" role="status">Looking at what your agents are doing…</p>}
      {data && view === 'goals' && (data.missions.length ? <ul className="st-cards">{data.missions.map(m => <GoalCard key={m.id} m={m} onOpen={() => show(m.id)} />)}</ul>
        : <p className="erp-muted">Your goals appear here, each with its steps.</p>)}
      {data && view === 'work' && <div className="or-board">
        <Column title="Needs you" tone="warn" items={data.needs_you} empty="Nothing is waiting for you." onOpen={show} />
        <Column title="Doing now" tone="info" items={data.now} empty="No agent is working right now." onOpen={show} />
        <Column title="Up next" items={data.next} empty="Nothing is planned." onOpen={show} />
        <Column title="Done, last 24 hours" tone="good" onOpen={show} empty="Nothing yet." items={[...finished, ...data.done]} />
      </div>}
    </>}
  </div>;
}
