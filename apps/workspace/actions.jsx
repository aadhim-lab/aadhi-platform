import React, {useEffect, useMemo, useState} from 'react';
import {Empty, PageHeader, Status, api, session, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';
import {Markdown, download} from './results.jsx';
import {ImportList, showValue} from './import-list.jsx';

/** Lets a new user see an agent work before connecting anything of their own. */
function TrySample({tenant, onConnected}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function start() {
    setBusy(true); setError('');
    try {
      const created = await api(tenant, '/connectors', 'POST', {template: 'sample_erp', name: 'Sample company'});
      await api(tenant, `/connectors/${created.id}/test`, 'POST');
      // Made-up data, so the agent may also create requests here. Each one still waits for approval.
      await api(tenant, `/connectors/${created.id}/tools/create_requisition`, 'PUT', {enabled: true});
      await onConnected?.();
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  return <section className="ax-panel ax-sample">
    <div className="ax-panel-head"><h2>New here? Try it with sample data</h2>
      <p>Work with a made-up company's orders, stock and suppliers. Nothing to set up, and none of your own data is used.</p></div>
    <button type="button" className="ax-primary" onClick={start} disabled={busy}>{busy ? 'Getting it ready…' : 'Try with sample data'}</button>
    {error && <p className="erp-error" role="alert">{error}</p>}
  </section>;
}

function QuickConnect({tenant, onConnected}) {
  const [form, setForm] = useState({name: '', base_url: 'https://', username: '', password: ''});
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const set = key => event => setForm({...form, [key]: event.target.value});
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError(''); setResult(null);
    try {
      const body = {template: 'webapp_forms', name: form.name.trim() || new URL(form.base_url).hostname, base_url: form.base_url.trim().replace(/\/+$/, ''),
        auth_type: form.username ? 'basic' : 'none', secret: form.username ? form.username + ':' + form.password : undefined};
      const created = await api(tenant, '/connectors', 'POST', body);
      const tested = await api(tenant, `/connectors/${created.id}/test`, 'POST');
      setResult(tested);
      if (tested.last_test.status === 'ok') onConnected?.();
      setForm({...form, password: ''});
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  return <form className="ax-panel ax-connect" onSubmit={submit} method="post">
    <div className="ax-panel-head"><h2>Connect your ERP, CRM or portal</h2>
      <p>Enter the web address and sign-in you use for it today. Aadhi signs in, finds the forms it can fill (add customer, new lead, create supplier…) and stores the password encrypted. Using SAP, Dynamics 365, Salesforce or HubSpot? <a href="/integrations" data-page>Pick it from the list</a> instead.</p></div>
    <div className="ax-grid-2">
      <label>What do you call it?<input value={form.name} onChange={set('name')} placeholder="e.g. Our Sales ERP" maxLength={80} /></label>
      <label>Web address<input value={form.base_url} onChange={set('base_url')} required type="url" placeholder="https://erp.yourcompany.com" /></label>
      <label>User name or email<input value={form.username} onChange={set('username')} autoComplete="off" placeholder="Best: a separate user just for Aadhi" /></label>
      <label>Password<input value={form.password} onChange={set('password')} type="password" autoComplete="new-password" /></label>
    </div>
    <button className="ax-primary" disabled={busy}>{busy ? 'Signing in and finding forms. This can take a minute…' : 'Connect'}</button>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {result && <p className={result.last_test.status === 'ok' ? 'ax-note' : 'erp-error'} role="status">{result.last_test.message}</p>}
  </form>;
}

const readable = name => name.replace(/_/g, ' ').trim();
const ROWS_SHOWN = 25;
/** The records of a batch. `fields` gives the names and choices the application itself uses. */
function RecordsTable({records, editable, onChange, fields = {}, required = []}) {
  const [all, setAll] = useState(false);
  // Choices the application offers but does not explain are shown even when nobody gave them, because it may refuse a record without them.
  const picks = editable ? Object.keys(fields).filter(name => (fields[name]['x-pick'] && fields[name].enum) || (required.includes(name) && records.some(r => !r[name]))) : [];
  const columns = useMemo(() => [...new Set([...records.flatMap(r => Object.keys(r)), ...picks])], [records, picks.join()]);
  const unpicked = picks.filter(name => records.some(r => !r[name]));
  const label = c => fields[c]?.title || readable(c);
  const heading = c => label(c) + (editable && required.includes(c) ? ' *' : '');
  const set = (i, c, value) => onChange(records.map((x, j) => j === i ? {...x, [c]: value} : x));
  const shown = all ? records : records.slice(0, ROWS_SHOWN);
  const cell = (r, i, c) => !editable ? showValue(r[c], fields[c])
    : fields[c]?.enum ? <select aria-label={`${label(c)} for record ${i + 1}`} value={r[c] ?? ''} onChange={e => set(i, c, e.target.value)}>
      {!fields[c].enum.map(String).includes(String(r[c] ?? '')) && <option value={r[c] ?? ''}>{r[c] || 'Choose…'}</option>}
      {fields[c].enum.map(v => <option key={v} value={v}>{showValue(v, fields[c])}</option>)}</select>
    : <input aria-label={`${label(c)} for record ${i + 1}`} value={r[c] ?? ''} onChange={e => set(i, c, e.target.value)} />;
  const remove = i => <button type="button" className="ax-link" aria-label={`Remove record ${i + 1}`} onClick={() => onChange(records.filter((_, j) => j !== i))}>Remove</button>;
  // A few records with many fields read better as cards than as a table that runs off the screen.
  const cards = editable && ((columns.length > 6 && records.length <= 5) || (columns.length > 1 && matchMedia('(max-width:640px)').matches));
  return <>{unpicked.length > 0 && <p className="ax-note" role="note"><strong>Please fill in what is missing.</strong> {unpicked.some(name => required.includes(name)) ? 'Your application needs the fields with a star.' : `Your application may refuse a record without: ${unpicked.map(label).join(', ')}.`}</p>}
  {editable && records.length > 1 && unpicked.length > 0 && <div className="ax-row ax-start">{unpicked.filter(name => fields[name].enum).map(name => <label key={name} className="ax-pick-all">{label(name)} for all
    <select value="" onChange={e => onChange(records.map(r => r[name] ? r : {...r, [name]: e.target.value}))}><option value="">Choose…</option>
      {fields[name].enum.filter(v => v !== '').map(v => <option key={v} value={v}>{showValue(v, fields[name])}</option>)}</select></label>)}</div>}
  {cards ? <ol className="ax-record-cards">{shown.map((r, i) => <li key={i}>
    <div className="ax-row"><strong>{i + 1}. {r[columns[0]] ? showValue(r[columns[0]], fields[columns[0]]) : 'New record'}</strong>{remove(i)}</div>
    <div className="ax-record-fields">{columns.map(c => <label key={c}>{heading(c)}{cell(r, i, c)}</label>)}</div></li>)}</ol>
  : <div className="at-table-wrap"><table className="at-table ax-records">
    <thead><tr><th scope="col">#</th>{columns.map(c => <th key={c} scope="col">{heading(c)}</th>)}{editable && <th scope="col"><span className="visually-hidden">Remove</span></th>}</tr></thead>
    <tbody>{shown.map((r, i) => <tr key={i}><td>{i + 1}</td>{columns.map(c => <td key={c}>{cell(r, i, c)}</td>)}{editable && <td>{remove(i)}</td>}</tr>)}</tbody>
  </table></div>}
  {records.length > shown.length && <button type="button" className="ax-link" onClick={() => setAll(true)}>Show all {records.length}</button>}</>;
}

/** When a request names no details ("add 20 books"), the three ways to go on, instead of an error to solve alone. */
function MissingDetails({target, count, busy, onTyped, onList, onExamples}) {
  const names = Object.keys(target.fields);
  const needed = target.required?.length ? target.required : names.slice(0, 2);
  const columns = [...needed, ...names.filter(n => !needed.includes(n)).slice(0, Math.max(0, 5 - needed.length))];
  const blank = () => Object.fromEntries(columns.map(c => [c, '']));
  const [rows, setRows] = useState(null);
  const label = n => target.fields[n]?.title || readable(n);
  const started = (rows || []).filter(r => columns.some(c => String(r[c]).trim()));
  const complete = started.filter(r => needed.every(n => String(r[n]).trim()));
  return <div className="ax-missing" role="status">
    <h3>What are the details?</h3>
    <p>Your request does not say them, so nothing was prepared. For each record the agent needs: {needed.map(label).join(', ')}.</p>
    <div className="ax-row ax-start">
      {!rows && <button type="button" className="ax-primary" onClick={() => setRows(Array.from({length: count}, blank))}>Type them in</button>}
      <button type="button" onClick={onList}>Use Excel, CSV or Google Drive</button>
      <button type="button" disabled={busy} onClick={onExamples}>Make up {count} {count === 1 ? 'example' : 'examples'}</button>
    </div>
    {rows && <>
      <RecordsTable fields={target.fields} required={needed} records={rows} editable onChange={setRows} />
      <div className="ax-row ax-start">
        <button type="button" className="ax-primary" disabled={busy || !complete.length || complete.length < started.length} onClick={() => onTyped(complete)}>{complete.length ? `Check ${complete.length} ${complete.length === 1 ? 'record' : 'records'}` : 'Check the records'}</button>
        <button type="button" onClick={() => setRows([...rows, blank()])}>Add a row</button>
        <span className="erp-muted">{complete.length < started.length ? 'Fill in the fields with a star first.' : 'Empty rows are left out.'}</span>
      </div></>}
  </div>;
}
const countIn = text => Math.max(1, Math.min(25, Number((/(?<![\w.,/-])(\d{1,2})\s+[a-z]/i.exec(text) || [])[1]) || 3));

/** What happened to a batch: the problems first, grouped, then every saved record on request. */
function Results({item}) {
  const done = item.kind === 'email' ? 'sent' : 'saved';
  const problems = new Map();
  for (const r of item.results) if (!r.ok) problems.set(r.message, [...(problems.get(r.message) || []), r.index + 1]);
  const good = item.results.filter(r => r.ok);
  const left = item.total - item.attempted;
  return <>
    {problems.size > 0 && <ul className="ax-results">{[...problems].map(([message, rows]) => <li key={message}>
      <Status value="failed" /> {rows.length > 1 ? 'Records' : 'Record'} {rows.slice(0, 12).join(', ')}{rows.length > 12 ? ` and ${rows.length - 12} more` : ''}: {message}</li>)}</ul>}
    {left > 0 && FINISHED.includes(item.status) && <p className="erp-muted">{left} {left === 1 ? 'record was' : 'records were'} not {item.kind === 'email' ? 'sent' : 'tried'} after that.</p>}
    {good.length > 0 && <details><summary>{good.length} {done}: see each one</summary><ul className="ax-results">{good.map(r => <li key={r.index}>
      <Status value="succeeded" /> Record {r.index + 1}: {r.message}</li>)}</ul></details>}
  </>;
}
const WORKING = ['preparing', 'queued', 'running'];
const FINISHED = ['succeeded', 'partial', 'failed', 'cancelled'];
const clock = ms => new Date(ms).toLocaleTimeString('en-IN', {hour: 'numeric', minute: '2-digit'});

function EmailDrafts({drafts, editable, onChange}) {
  const set = (i, key, value) => onChange(drafts.map((d, j) => j === i ? {...d, [key]: value} : d));
  return <ol className="ax-emails">{drafts.map((d, i) => <li key={i}>
    <div className="ax-row"><strong>{d.name || d.to}</strong><span className="erp-muted">{d.to}</span>
      {editable && <button type="button" className="ax-link" onClick={() => onChange(drafts.filter((_, j) => j !== i))}>Remove</button>}</div>
    {editable ? <>
      <label>Subject<input value={d.subject} onChange={e => set(i, 'subject', e.target.value)} maxLength={200} /></label>
      <label>Message<textarea rows={5} value={d.body} onChange={e => set(i, 'body', e.target.value)} maxLength={5000} /></label>
    </> : <><p><strong>{d.subject}</strong></p><p className="ax-email-body">{d.body}</p></>}
  </li>)}</ol>;
}

const NAMED_EMAIL = /[\w.%+-]+@[\w-]+(\.[\w-]+)*\.[a-z]{2,}/gi;
const EMAIL_INTENT = /\b(e-?mail|mail|send (them|each|every|a message|an? (note|reminder|update))|notify|remind)\b/i;
const VERBS = /^(list|show|get|search|find|add|create|new|register|prepare|enter|insert|update|with|from|your|our)$/;
const stem = word => word.replace(/(ies|es|s|y)$/, '');
const wordsOf = text => (text.toLowerCase().match(/[a-z]+/g) || []).filter(w => w.length > 3 && !VERBS.test(w)).map(stem);
/** Example requests the connected systems can really do; if none of the agent's own examples fit, ask about the lists they offer. */
export function fittingSuggestions(suggestions, targets) {
  const fits = text => {
    const access = /^(list|show|which|how)\b/i.test(text) ? 'read' : 'write';
    const words = wordsOf(text);
    return targets.some(t => t.access === access && wordsOf(t.title).some(w => words.includes(w)));
  };
  const own = suggestions.filter(fits);
  if (own.length) return own;
  const lists = targets.filter(t => t.access === 'read').map(t => t.title.replace(/^list\s+/i, '').toLowerCase());
  const adds = targets.filter(t => t.access === 'write' && /^(create|add|new)\s/i.test(t.title)).map(t => t.title.replace(/^(create|add|new)\s+/i, '').toLowerCase());
  const ideas = [...adds.slice(0, 1).map(name => `Create 2 sample ${name.replace(/s$/, '')}s`), ...lists.slice(0, 2).map(name => `Show our ${name} and tell me what needs attention`)];
  return ideas.length ? ideas : suggestions;
}
const toCsv = rows => { const cols = [...new Set(rows.flatMap(r => Object.keys(r)))]; const q = v => /[",\n]/.test(String(v ?? '')) ? '"' + String(v).replace(/"/g, '""') + '"' : String(v ?? ''); return [cols.join(','), ...rows.map(r => cols.map(c => q(r[c])).join(','))].join('\n'); };

export function AgentActions({fixedAgent, embedded}) {
  const path = useRoute();
  const active = embedded ? path.startsWith('/erp') : path === '/actions';
  const {ready, tenant, role} = useSession();
  const targets = useTenantData('/agent-actions/targets', {active});
  const history = useTenantData('/agent-actions', {active, every: active ? 4000 : 0});
  const [agents, setAgents] = useState([]);
  const [agent, setAgent] = useState(fixedAgent || 'erp');
  const [target, setTarget] = useState('');
  const [instruction, setInstruction] = useState('');
  const [current, setCurrent] = useState(null); // the open batch, always complete (the list below may be shortened)
  const [always, setAlways] = useState(false);
  const [fromList, setFromList] = useState(false);
  const [records, setRecords] = useState([]);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const canDecide = role === 'owner' || role === 'admin';

  useEffect(() => { fetch('/api/agent-actions/agents').then(r => r.json()).then(setAgents).catch(() => {}); }, []);
  const list = targets.data || [];
  const chosen = list.find(t => t.connector_id + '|' + t.tool === target);
  const [picked, setPicked] = useState(false);
  // Pick the action that fits the words and the agent: "list/show/how many/email them" reads a list,
  // "add/create/new" fills a form; the agent's own subjects (CRM: leads, HR: employees...) break ties.
  const bestFor = (text, forAgent = agent) => {
    const lowered = (text || '').toLowerCase();
    const words = lowered.match(/[a-z]+/g) || [];
    const stems = words.filter(w => w.length > 3).map(w => w.replace(/(ies|es|s)$/, ''));
    const hints = agents.find(a => a.id === forAgent)?.hints || [];
    const wantsRead = /\b(fetch|get|pull|read|export|retrieve|view|list|show|find|how many|which|existing|all our|all the|report|summar|analy|count|email|mail|remind|notify|send)\b/.test(lowered.replace(NAMED_EMAIL, ' ')) && !/\b(add|create|register|enter|insert|generate|new)\b/.test(lowered.replace(NAMED_EMAIL, ' '));
    let best = null, bestScore = 0;
    for (const t of list) {
      const title = t.title.toLowerCase();
      const read = t.access === 'read';
      const score = stems.reduce((n, w) => n + (title.includes(w) ? 2 : 0), 0) + hints.reduce((n, h) => n + (title.includes(h) ? 1.5 : 0), 0)
        + (wantsRead ? (read ? 2 : -1) : (read ? -2 : (/^(add|new|create)/.test(title) ? 1 : 0))) + (t.enabled ? 0.5 : 0);
      if (score > bestScore) { best = t; bestScore = score; }
    }
    return bestScore >= 1.5 ? best : null;
  };
  const choose = t => t && setTarget(t.connector_id + '|' + t.tool);
  useEffect(() => {
    if (!target && list.length) choose(bestFor(suggestionsOf(agent)[0]) || list.find(t => t.access === 'write' && t.enabled) || list[0]);
  }, [list.length, agents.length]);
  useEffect(() => {
    if (picked || !instruction.trim()) return;
    choose(bestFor(instruction));
  }, [instruction]);
  function changeAgent(id) {
    setAgent(id); setPicked(false); setCurrent(null);
    choose(bestFor(instruction || suggestionsOf(id)[0], id) || bestFor((agents.find(a => a.id === id)?.hints || []).join(' '), id));
  }
  useEffect(() => {
    const take = idea => {
      if (!idea?.instruction) return;
      if (idea.agent && !fixedAgent) setAgent(idea.agent);
      setInstruction(idea.instruction); setPicked(false);
    };
    try { const saved = sessionStorage.getItem('aadhi-action-idea'); if (saved) { take(JSON.parse(saved)); sessionStorage.removeItem('aadhi-action-idea'); } } catch {}
    const onIdea = event => { take(event.detail); try { sessionStorage.removeItem('aadhi-action-idea'); } catch {} };
    document.addEventListener('aadhi-action-idea', onIdea);
    return () => document.removeEventListener('aadhi-action-idea', onIdea);
  }, []);
  function show(item) { setCurrent(item); setRecords(item.records); setAlways(false); }
  async function open(id) {
    setError('');
    try { show(await api(tenant, `/agent-actions/${encodeURIComponent(id)}`)); setTimeout(() => document.getElementById('ax-current')?.scrollIntoView({block: 'start', behavior: 'smooth'}), 50); }
    catch (e) { setError(e.message); }
  }
  useEffect(() => {
    if (embedded || !tenant) return undefined;
    const openLinked = () => { const id = location.pathname === '/actions' && new URLSearchParams(location.search).get('open'); if (id) open(id); };
    openLinked();
    document.addEventListener('aadhi-route', openLinked);
    return () => document.removeEventListener('aadhi-route', openLinked);
  }, [tenant]);
  // The work runs in the background. Follow the open batch while it does, and when someone else decided it.
  const listed = current && (history.data || []).find(a => a.id === current.id);
  const moved = Boolean(listed && listed.status !== current.status);
  useEffect(() => {
    if (!active || !current || !(WORKING.includes(current.status) || moved)) return undefined;
    let ended = false;
    const timer = setTimeout(async () => {
      try {
        const next = await api(tenant, `/agent-actions/${current.id}`);
        if (ended) return;
        if (next.status !== current.status) {
          history.reload();
          if (current.status === 'preparing') {
            setRecords(next.records);
            if (next.status === 'failed') setError(next.error || 'The agent could not prepare this.');
            else { setTarget(next.connector_id + '|' + next.tool); setPicked(true); }
          }
        }
        setCurrent(next);
      } catch { if (!ended) setCurrent({...current}); /* tries again */ }
    }, moved ? 0 : 2000);
    return () => { ended = true; clearTimeout(timer); };
  }, [current, moved, active, tenant]);
  function suggestionsOf(id) { return fittingSuggestions(agents.find(a => a.id === id)?.suggestions || [], list); }
  const suggestions = suggestionsOf(agent);

  async function allow() {
    await api(tenant, `/connectors/${chosen.connector_id}/tools/${encodeURIComponent(chosen.tool)}`, 'PUT', {enabled: true});
    await targets.reload();
  }
  async function enable() {
    setBusy('enable'); setError('');
    try { await allow(); } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function prepare(event) {
    event.preventDefault(); setBusy('prepare'); setError(''); setCurrent(null);
    try {
      if (!chosen.enabled) await allow();
      show(await api(tenant, '/agent-actions', 'POST', {agent, instruction: instruction.trim(), connector_id: chosen.connector_id, tool: chosen.tool, background: true}));
      history.reload();
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  /** Goes on with a request that named no details: the rows a person typed, or made-up examples that always wait for approval. */
  async function goOn(extra) {
    setBusy('prepare'); setError('');
    try {
      show(await api(tenant, '/agent-actions', 'POST', {agent, instruction: instruction.trim() || current.instruction, connector_id: chosen.connector_id, tool: chosen.tool, ...extra}));
      history.reload();
      setTimeout(() => document.getElementById('ax-current')?.scrollIntoView({block: 'start', behavior: 'smooth'}), 50);
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  /** Closes the open work and goes back to the empty box. */
  function startNew(text = '') { setCurrent(null); setError(''); setInstruction(text); setPicked(false); }
  async function approve(yes) {
    setBusy('decide'); setError('');
    try {
      if (yes && JSON.stringify(records) !== JSON.stringify(current.records)) await api(tenant, `/agent-actions/${current.id}/records`, 'PUT', {records});
      setCurrent(await api(tenant, `/approvals/action/${current.id}`, 'POST', {approve: yes, always: yes && always})); history.reload();
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function retry(unsure) {
    setBusy('retry'); setError('');
    try { setCurrent(await api(tenant, `/agent-actions/${current.id}/retry${unsure ? '?unsure=true' : ''}`, 'POST')); history.reload(); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  /** Opens the records that were not saved again, so that a person can correct them and approve once more. */
  async function fix() {
    setBusy('fix'); setError('');
    try {
      const refused = current.results.filter(r => !r.ok).map(r => current.records[r.index]).filter(Boolean);
      show(await api(tenant, '/agent-actions', 'POST', {agent: current.agent, connector_id: current.connector_id, tool: current.tool, instruction: current.instruction, records: refused}));
      await targets.reload(); history.reload();
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  if (!ready) return null;
  const grouped = list.reduce((acc, t) => { (acc[t.connector] ||= []).push(t); return acc; }, {});
  const currentFields = current ? list.find(t => t.connector_id === current.connector_id && t.tool === current.tool)?.fields || {} : {};
  const currentRequired = current ? list.find(t => t.connector_id === current.connector_id && t.tool === current.tool)?.required || [] : [];
  const incomplete = current?.kind === 'write' && current.status === 'awaiting_approval' && records.some(r => currentRequired.some(name => !String(r[name] ?? '').trim()));
  const importing = fromList && chosen?.access === 'write';
  const preparing = busy === 'prepare' || current?.status === 'preparing';
  const opened = Boolean(current && !(current.status === 'failed' && !current.total));
  const step = !list.length ? 1 : !opened || current.status === 'preparing' ? 2 : current.status === 'awaiting_approval' ? 3 : 4;
  const noDetails = current?.status === 'failed' && !current.total && !importing && chosen?.access === 'write' && /^Nothing was prepared/.test(error);
  const readLabel = /[\w.%+-]+@[\w-]+\.[a-z]{2,}/i.test(instruction) ? (canDecide ? 'Read and send the email' : 'Read and prepare the email')
    : EMAIL_INTENT.test(instruction) ? 'Read the list and draft emails' : 'Read and answer';
  const goLabel = chosen?.access === 'read' ? readLabel : 'Prepare records';

  return <div className={embedded ? 'ax-embedded' : 'ax-page'}>
    {!embedded && <PageHeader title="Give an agent work">Say what you need. The agent does it in your own system, and you check it before anything is saved.</PageHeader>}
    {targets.data && <ol className="ax-path" aria-label="How it works">
      {['Connect your system', 'Say what you need', 'Check it', 'See the result'].map((name, n) => <li key={name} data-state={n + 1 < step ? 'done' : n + 1 === step ? 'now' : 'next'} aria-current={n + 1 === step ? 'step' : undefined}>{name}</li>)}
    </ol>}
    {!targets.data && <p className={targets.error ? 'erp-error' : 'erp-muted'} role="status">{targets.error || 'Checking your connected systems…'}</p>}
    {targets.data && !list.length && (canDecide ? <>
      <TrySample tenant={tenant} onConnected={targets.reload} />
      <QuickConnect tenant={tenant} onConnected={targets.reload} />
      <p className="ax-note">No system to connect? <a href="/tasks" data-page>Give an agent a task</a> such as writing, research or analysis. That needs no connection.</p>
    </> : <Empty title="No system is connected yet" action={<a className="ax-link" href="/tasks" data-page>Give an agent a task that needs no connection</a>}>Ask an owner or admin of your organization to connect one.</Empty>)}
    {list.length > 0 && !opened && <form className="ax-panel ax-ask" onSubmit={prepare} method="post">
      {importing ? <div className="ax-panel-head"><h2>Add many records from a list</h2></div> : <>
        <label className="ax-ask-box"><span>What do you need done?</span><textarea rows={3} value={instruction} onChange={e => setInstruction(e.target.value)} required minLength={3} maxLength={2000}
          placeholder={suggestions[0] || 'Describe the records to create'} /></label>
        {suggestions.length > 0 && !instruction && <div className="mk-chips" role="group" aria-label="Examples">{suggestions.slice(0, 3).map(s => <button key={s} type="button" onClick={() => setInstruction(s)}>{s}</button>)}</div>}
      </>}
      <label>The agent will do this<select value={target} onChange={e => { setTarget(e.target.value); setPicked(true); }} required>
        {Object.entries(grouped).map(([name, tools]) => <optgroup key={name} label={name}>
          {tools.map(t => <option key={t.tool} value={t.connector_id + '|' + t.tool}>{t.access === 'read' ? 'Read' : 'Fill'} “{t.title}” in {name}</option>)}
        </optgroup>)}
      </select></label>
      {importing && <ImportList key={target} tenant={tenant} target={chosen} agent={agent} canPrepare={chosen.enabled} onCreated={item => { show(item); history.reload(); }} />}
      {chosen && !chosen.enabled && (canDecide ? importing && <p className="ax-note">Agents may not use this form yet. <button type="button" className="ax-link" onClick={enable} disabled={busy === 'enable'}>Allow “{chosen.title}”</button></p>
        : <p className="ax-note">Agents may not use this yet. Ask an owner or admin to allow it.</p>)}
      {!importing && <div className="ax-row ax-start">
        <button className="ax-primary" disabled={!chosen || (!chosen.enabled && !canDecide) || Boolean(busy) || preparing}>{preparing ? 'Starting…' : chosen && !chosen.enabled ? `Allow “${chosen.title}” and ${goLabel.toLowerCase()}` : goLabel}</button>
        <span className="erp-muted">{chosen?.access === 'read' ? 'Only reads. Nothing changes in your system.' : 'Nothing is saved until you approve it.'}</span>
      </div>}
      {chosen?.access === 'write' && <button type="button" className="ax-link ax-switch" onClick={() => { setError(''); setFromList(!fromList); }}>{fromList ? 'Write it in words instead' : 'Have a list? Use Excel, CSV or Google Drive'}</button>}
      {chosen && !importing && <details className="ax-more"><summary>More options</summary>
        {!fixedAgent && <label>Agent<select value={agent} onChange={e => changeAgent(e.target.value)}>{agents.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>}
        {chosen.access === 'write' ? <p className="erp-muted ax-fields">Fields the agent fills: {Object.entries(chosen.fields).slice(0, 14).map(([k, f]) => (f.title || readable(k)) + (chosen.required?.includes(k) ? ' (needed)' : '')).join(', ')}{Object.keys(chosen.fields).length > 14 ? '…' : ''}. It uses only what you write, and makes up details only if you ask for sample records.</p>
          : <p className="erp-muted ax-fields">{chosen.columns?.length ? 'The agent sees: ' + chosen.columns.slice(0, 10).map(readable).join(', ') + '. ' : ''}You can also ask it to email the people in this list. Emails wait for your approval.</p>}
      </details>}
      {noDetails ? <MissingDetails key={current.id} target={chosen} count={countIn(current.instruction)} busy={Boolean(busy)} onTyped={rows => goOn({records: rows})}
        onList={() => { setError(''); setFromList(true); }} onExamples={() => goOn({instruction: `${current.instruction.slice(0, 1950)}. Use made-up sample records.`, background: true})} />
        : error && <p className="erp-error" role="alert">{error}</p>}
    </form>}
    {opened && <section className="ax-panel" id="ax-current" aria-live="polite">
      <div className="ax-panel-head ax-row"><h2>{current.status === 'awaiting_approval' ? 'Check this before it is ' + (current.kind === 'email' ? 'sent' : 'saved') : `${current.tool_title} in ${current.connector_name}`}</h2><Status value={current.status} /></div>
      {current.status === 'preparing' ? <p className="ax-note"><span className="erp-spinner" aria-hidden="true" /> The agent is working on “{workTitle(current.instruction, current.agent_name)}”. You can leave this page. You get a notification when it needs you or is done.</p> : <>
        <p className="erp-muted">{current.status === 'awaiting_approval' ? `${current.tool_title} in ${current.connector_name} · ` : ''}{workTitle(current.instruction, current.agent_name)} · {current.kind === 'read' ? `read ${current.total} records just now` : 'prepared by ' + (current.generated_by === 'model' ? 'AI' : current.generated_by === 'rules' ? 'Aadhi’s built-in rules, because the AI was busy' : 'you')}
          {current.kind === 'email' && ` · ${current.total} emails${current.source_total ? ` from ${current.source_total} records` : ''} · sending through ${current.channel?.connector || 'email'}`}</p>
        {current.kind === 'email' && current.channel?.tool === 'outbox' && <p className="ax-note">No email provider is connected and Aadhi mail is not set up, so emails are not sent. <a href="/integrations" data-page>Connect Gmail, Zoho or any mailbox</a> to send for real.</p>}
        {current.invented && current.status === 'awaiting_approval' && <p className="ax-warning" role="note"><strong>These are made-up examples.</strong> The agent invented the details because you asked for sample records. Approve only if you want them in {current.connector_name}.</p>}
        {current.note && <p className="ax-note">{current.note}{current.waiting_until ? ` Next try at about ${clock(current.waiting_until)}.` : ''}</p>}
        {WORKING.includes(current.status) && <div className="ax-progress"><progress max={current.total} value={current.attempted} aria-label="Progress" />
          <span role="status">{current.kind === 'email' ? 'Sending email' : 'Saving record'} {Math.min(current.attempted + 1, current.total)} of {current.total}. It runs in the background, so you can leave this page.</span></div>}
        {current.always_allowed && WORKING.includes(current.status) && <p className="erp-muted">Started without asking, because you always allow this. <a href="/control-tower" data-page>Change it in Approvals</a></p>}
        {current.kind !== 'read' && FINISHED.includes(current.status) && <p className={current.status === 'succeeded' ? 'ax-note' : 'ax-warning'} role="status">
          <strong>{current.posted} of {current.total} {current.kind === 'email' ? 'emails sent' : `saved in ${current.connector_name}`}.</strong> {current.error && current.status !== 'succeeded' && !current.results?.some(r => !r.ok && r.message === current.error) ? current.error + ' ' : ''}<a href="/runs" data-page>See it in Activity</a></p>}
        {current.kind !== 'read' && current.results?.length > 0 && <Results item={current} />}
        {canDecide && current.kind !== 'email' && current.kind !== 'read' && FINISHED.includes(current.status) && !current.unsure && current.results?.some(r => !r.ok) &&
          <div className="ax-row ax-start"><button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={fix}>Correct and try again</button></div>}
        {canDecide && (current.can_retry || current.unsure > 0) && FINISHED.includes(current.status) && <div className="ax-row ax-start">
          {current.can_retry && <button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={() => retry(false)}>Try the rest again</button>}
          {current.unsure > 0 && <button type="button" disabled={Boolean(busy)} onClick={() => retry(true)}>I checked, {current.unsure === 1 ? 'it is' : 'they are'} not there. Try again</button>}</div>}
        {current.kind === 'read' && current.answer && <div className="rx-result"><Markdown text={current.answer} /></div>}
        {current.kind === 'email' ? <EmailDrafts drafts={current.status === 'awaiting_approval' ? records : current.records} editable={current.status === 'awaiting_approval'} onChange={setRecords} />
          : <RecordsTable key={current.id} fields={currentFields} required={currentRequired} records={current.status === 'awaiting_approval' ? records : current.records} editable={current.status === 'awaiting_approval'} onChange={setRecords} />}
        {current.kind === 'read' && current.records.length > 0 && <div className="ax-row"><button type="button" onClick={() => download('records.csv', toCsv(current.records), 'text/csv')}>Download CSV</button>
          <button type="button" onClick={() => { startNew('Email each of these about '); setPicked(true); }}>Email these people…</button></div>}
        {current.status === 'awaiting_approval' && (canDecide ? <>
          {current.can_always_allow && !incomplete && <label className="ax-check"><input type="checkbox" checked={always} onChange={e => setAlways(e.target.checked)} />
            <span>From now on, do “{current.tool_title}” in {current.connector_name} without asking me <small>Up to 200 records at a time from your lists, and 10 that an agent works out itself. You can stop this in Approvals.</small></span></label>}
          <div className="ax-row">
            <button type="button" className="ax-primary" onClick={() => approve(true)} disabled={Boolean(busy) || !records.length || incomplete}>{current.kind === 'email' ? `Approve and send ${records.length} emails` : `Approve and save ${records.length} record${records.length === 1 ? '' : 's'}`}</button>
            <button type="button" onClick={() => approve(false)} disabled={Boolean(busy)}>Reject</button>
            <span className="erp-muted">{incomplete ? 'Fill in the fields with a star first.' : 'You can also approve it later in Approvals.'}</span></div></>
          : <p className="ax-note">Sent for approval. An owner or admin approves it in Approvals; you'll get a notification when it's done.</p>)}
      </>}
      {error && <p className="erp-error" role="alert">{error}</p>}
      {current.status !== 'awaiting_approval' && <div className="ax-row ax-start"><button type="button" onClick={() => startNew()}>Give more work</button></div>}
    </section>}
    {(history.data || []).length > 0 && <section className="ax-panel">
      <div className="ax-panel-head"><h2>Recent work</h2></div>
      <ul className="ax-list">{history.data.filter(a => !fixedAgent || a.agent === fixedAgent).slice(0, 10).map(a => <li key={a.id} className="ax-history">
        <span><span className="ax-kind">{a.agent_name} · {a.connector_name} · {a.tool_title}</span><strong>{workTitle(a.instruction, a.agent_name)}</strong>
          <small>{when(a.created_at)} · {a.kind === 'read' ? `${a.total} records read` : a.status === 'preparing' ? 'getting it ready' : `${a.posted} of ${a.total} ${a.kind === 'email' ? 'emails sent' : 'saved'}`}{a.error ? ' · ' + a.error : ''}</small></span>
        <span className="ax-row"><Status value={a.status} /><button type="button" className="ax-link" onClick={() => open(a.id)}>Open</button></span>
      </li>)}</ul>
    </section>}
    {list.length > 0 && !embedded && canDecide && <details className="ax-panel"><summary>Connect another system</summary><QuickConnect tenant={tenant} onConnected={targets.reload} /></details>}
  </div>;
}
