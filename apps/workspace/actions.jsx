import React, {useEffect, useMemo, useState} from 'react';
import {Empty, PageHeader, Status, api, session, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';
import {Markdown, download} from './results.jsx';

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
function RecordsTable({records, editable, onChange}) {
  const columns = useMemo(() => [...new Set(records.flatMap(r => Object.keys(r)))], [records]);
  return <div className="at-table-wrap"><table className="at-table ax-records">
    <thead><tr><th scope="col">#</th>{columns.map(c => <th key={c} scope="col">{readable(c)}</th>)}{editable && <th scope="col"><span className="visually-hidden">Remove</span></th>}</tr></thead>
    <tbody>{records.map((r, i) => <tr key={i}><td>{i + 1}</td>{columns.map(c => <td key={c}>
      {editable ? <input aria-label={`${c} for record ${i + 1}`} value={r[c] ?? ''} onChange={e => onChange(records.map((x, j) => j === i ? {...x, [c]: e.target.value} : x))} /> : typeof r[c] === 'boolean' ? (r[c] ? 'Yes' : 'No') : (r[c] ?? '')}
    </td>)}{editable && <td><button type="button" className="ax-link" onClick={() => onChange(records.filter((_, j) => j !== i))}>Remove</button></td>}</tr>)}</tbody>
  </table></div>;
}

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
  const lists = targets.filter(t => t.access === 'read' && /^list\s/i.test(t.title)).map(t => t.title.replace(/^list\s+/i, '').toLowerCase());
  const adds = targets.filter(t => t.access === 'write' && t.enabled && /^(create|add)\s/i.test(t.title)).map(t => t.title.replace(/^(create|add)\s+/i, '').toLowerCase());
  const ideas = [...lists.slice(0, 3).map(name => `Show our ${name} and tell me what needs attention`), ...adds.slice(0, 1).map(name => `Create 2 ${name.replace(/s$/, '')}s`)];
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
  const [draft, setDraft] = useState(null);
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
    setAgent(id); setPicked(false); setDraft(null);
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
  const live = draft && (history.data || []).find(a => a.id === draft.id);
  const current = live || draft;
  function suggestionsOf(id) { return fittingSuggestions(agents.find(a => a.id === id)?.suggestions || [], list); }
  const suggestions = suggestionsOf(agent);

  async function enable() {
    setBusy('enable'); setError('');
    try { await api(tenant, `/connectors/${chosen.connector_id}/tools/${encodeURIComponent(chosen.tool)}`, 'PUT', {enabled: true}); await targets.reload(); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function prepare(event) {
    event.preventDefault(); setBusy('prepare'); setError(''); setDraft(null);
    try {
      const created = await api(tenant, '/agent-actions', 'POST', {agent, instruction: instruction.trim(), connector_id: chosen.connector_id, tool: chosen.tool});
      setDraft(created); setRecords(created.records); history.reload();
      if (created.connector_id !== chosen.connector_id || created.tool !== chosen.tool) { setTarget(created.connector_id + '|' + created.tool); setPicked(true); }
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function approve(yes) {
    setBusy('decide'); setError('');
    try {
      if (yes && JSON.stringify(records) !== JSON.stringify(current.records)) await api(tenant, `/agent-actions/${current.id}/records`, 'PUT', {records});
      setDraft(await api(tenant, `/approvals/action/${current.id}`, 'POST', {approve: yes})); history.reload();
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  if (!ready) return null;
  const grouped = list.reduce((acc, t) => { (acc[t.connector] ||= []).push(t); return acc; }, {});
  const agentName = agents.find(a => a.id === agent)?.name || 'Agent';

  return <div className={embedded ? 'ax-embedded' : 'ax-page'}>
    {!embedded && <PageHeader eyebrow="Work" title="Give an agent work">
      Say what you need in your own words. The agent prepares it in the ERP, CRM or portal you already use, and you check it before anything is saved.
    </PageHeader>}
    <ol className="ax-howto" aria-label="How it works">
      <li><strong>Connect</strong><span>Your system, once</span></li>
      <li><strong>Describe</strong><span>What the agent should do</span></li>
      <li><strong>Approve</strong><span>Check every record first</span></li>
      <li><strong>Done</strong><span>Saved in your system, and you are told</span></li>
    </ol>
    {!targets.data && <p className={targets.error ? 'erp-error' : 'erp-muted'} role="status">{targets.error || 'Checking your connected systems…'}</p>}
    {targets.data && !list.length && (canDecide ? <>
      <TrySample tenant={tenant} onConnected={targets.reload} />
      <QuickConnect tenant={tenant} onConnected={targets.reload} />
      <p className="ax-note">No system to connect? <a href="/tasks" data-page>Give an agent a task</a> such as writing, research or analysis. That needs no connection.</p>
    </> : <Empty title="No system is connected yet" action={<a className="ax-link" href="/tasks" data-page>Give an agent a task that needs no connection</a>}>Ask an owner or admin of your organization to connect one.</Empty>)}
    {list.length > 0 && <form className="ax-panel" onSubmit={prepare} method="post">
      <div className="ax-panel-head"><h2>{embedded ? 'Work in your connected system' : 'What do you need done?'}</h2></div>
      <div className="ax-grid-2">
        {!fixedAgent && <label>Agent<select value={agent} onChange={e => changeAgent(e.target.value)}>{agents.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>}
        <label>Where, and what kind of work<select value={target} onChange={e => { setTarget(e.target.value); setPicked(true); }} required>
          {Object.entries(grouped).map(([name, tools]) => <optgroup key={name} label={name}>
            {tools.map(t => <option key={t.tool} value={t.connector_id + '|' + t.tool}>{t.access === 'read' ? 'Read: ' : 'Add: '}{t.title}{t.enabled ? '' : ' (turned off)'}</option>)}
          </optgroup>)}
        </select></label>
      </div>
      {chosen && !chosen.enabled && <p className="ax-note">Agents are not allowed to do this yet. {canDecide
        ? <button type="button" className="ax-link" onClick={enable} disabled={busy === 'enable'}>Allow “{chosen.title}”</button> : 'Ask an owner or admin to allow it.'}</p>}
      {chosen && chosen.access === 'write' && <p className="erp-muted ax-fields">Fields the agent fills: {Object.keys(chosen.fields).slice(0, 14).map(readable).join(', ')}{Object.keys(chosen.fields).length > 14 ? '…' : ''}</p>}
      {chosen && chosen.access === 'read' && <p className="erp-muted ax-fields">The agent reads this list now (nothing changes in your system){chosen.columns?.length ? ': ' + chosen.columns.slice(0, 10).map(readable).join(', ') : ''}. Ask a question about it, or ask it to email the people in it; emails wait for your approval.</p>}
      <label>What should the {agentName} do?<textarea rows={3} value={instruction} onChange={e => setInstruction(e.target.value)} required minLength={3} maxLength={2000}
        placeholder={suggestions[0] || 'Describe the records to create'} /></label>
      {suggestions.length > 0 && <div className="mk-chips" role="group" aria-label="Examples">{suggestions.map(s => <button key={s} type="button" onClick={() => setInstruction(s)}>{s}</button>)}</div>}
      <div className="ax-row">
        <span className="erp-muted">{chosen?.access === 'write' ? 'The agent decides how many records from your request (say “5 customers” to set it).' : ''}</span>
        <button className="ax-primary" disabled={!chosen?.enabled || Boolean(busy)}>{busy === 'prepare' ? (chosen?.access === 'read' ? 'Reading your system…' : 'The agent is preparing records…')
          : chosen?.access === 'read' ? (/[\w.%+-]+@[\w-]+\.[a-z]{2,}/i.test(instruction) ? (canDecide ? 'Read and send the email' : 'Read and prepare the email') : EMAIL_INTENT.test(instruction) ? 'Read the list and draft emails' : 'Read and answer') : 'Prepare records'}</button>
      </div>
      {error && <p className="erp-error" role="alert">{error}</p>}
    </form>}
    {current && <section className="ax-panel" aria-live="polite">
      <div className="ax-panel-head ax-row"><h2>{current.agent_name}: {current.tool_title} in {current.connector_name}</h2><Status value={current.status} /></div>
      <p className="erp-muted">{current.instruction} · {current.kind === 'read' ? `read ${current.total} records just now` : 'prepared by ' + (current.generated_by === 'model' ? 'AI' : current.generated_by === 'rules' ? 'Aadhi’s built-in rules, because the AI was busy' : 'you')}
        {current.kind === 'email' && ` · ${current.total} emails from ${current.source_total} records · sending through ${current.channel?.connector || 'email'}`}</p>
      {current.kind === 'email' && current.channel?.tool === 'outbox' && <p className="ax-note">No email provider is connected and Aadhi mail is not set up, so emails are not sent. <a href="/integrations" data-page>Connect Gmail, Zoho or any mailbox</a> to send for real.</p>}
      {current.kind === 'read' && current.answer && <div className="rx-result"><Markdown text={current.answer} /></div>}
      {current.kind === 'email' ? <EmailDrafts drafts={current.status === 'awaiting_approval' ? records : current.records} editable={current.status === 'awaiting_approval'} onChange={setRecords} />
        : <RecordsTable records={current.status === 'awaiting_approval' ? records : current.records} editable={current.status === 'awaiting_approval'} onChange={setRecords} />}
      {current.kind === 'read' && current.records.length > 0 && <div className="ax-row"><button type="button" onClick={() => download('records.csv', toCsv(current.records), 'text/csv')}>Download CSV</button>
        <button type="button" onClick={() => setInstruction('Email each of these about ')}>Email these people…</button></div>}
      {current.status === 'awaiting_approval' && (canDecide ? <div className="ax-row">
        <button type="button" className="ax-primary" onClick={() => approve(true)} disabled={Boolean(busy) || !records.length}>{current.kind === 'email' ? `Approve and send ${records.length} emails` : `Approve and post ${records.length} records`}</button>
        <button type="button" onClick={() => approve(false)} disabled={Boolean(busy)}>Reject</button>
        <span className="erp-muted">You can also approve it later in Approvals.</span></div>
        : <p className="ax-note">Sent for approval. An owner or admin approves it in Approvals; you'll get a notification when it's done.</p>)}
      {['queued', 'running'].includes(current.status) && <p className="ax-note"><span className="erp-spinner" aria-hidden="true" /> {current.kind === 'email' ? 'Sending email' : 'Posting record'} {current.results.length + 1} of {current.total}…</p>}
      {current.kind !== 'read' && current.results?.length > 0 && <ul className="ax-results">{current.results.map(r => <li key={r.index} data-ok={r.ok}>
        <Status value={r.ok ? 'succeeded' : 'failed'} /> Record {r.index + 1}: {r.message}</li>)}</ul>}
      {current.kind !== 'read' && ['succeeded', 'partial', 'failed'].includes(current.status) && <p className="ax-note">{current.posted} of {current.total} {current.kind === 'email' ? 'emails sent' : 'records posted'}. Everyone in your organization was notified. <a href="/runs" data-page>See it in Activity</a></p>}
    </section>}
    {(history.data || []).length > 0 && <section className="ax-panel">
      <div className="ax-panel-head"><h2>Recent agent work in your systems</h2></div>
      <ul className="ax-list">{history.data.filter(a => !fixedAgent || a.agent === fixedAgent).slice(0, 10).map(a => <li key={a.id} className="ax-history">
        <span><span className="ax-kind">{a.agent_name} · {a.connector_name} · {a.tool_title}</span><strong>{workTitle(a.instruction, a.agent_name)}</strong>
          <small>{when(a.created_at)} · {a.kind === 'read' ? `${a.total} records read` : `${a.posted} of ${a.total} ${a.kind === 'email' ? 'emails sent' : 'posted'}`}{a.error ? ' · ' + a.error : ''}</small></span>
        <span className="ax-row"><Status value={a.status} /><button type="button" className="ax-link" onClick={() => { setDraft(a); setRecords(a.records); }}>Open</button></span>
      </li>)}</ul>
    </section>}
    {list.length > 0 && !embedded && canDecide && <details className="ax-panel"><summary>Connect another system</summary><QuickConnect tenant={tenant} onConnected={targets.reload} /></details>}
  </div>;
}
