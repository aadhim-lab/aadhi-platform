import React, {useEffect, useMemo, useState} from 'react';
import {Empty, PageHeader, Status, api, session, useRoute, useSession, useTenantData, when} from './ui.jsx';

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
      <p>Works with any web application you sign in to, even without an API. Aadhi signs in, finds its data-entry forms (add customer, new lead, create supplier…) and keeps the password encrypted. Systems with an API (SAP, Dynamics 365, Salesforce, HubSpot, REST, MCP) connect from <a href="/integrations" data-page>Integrations</a>.</p></div>
    <div className="ax-grid-2">
      <label>System name<input value={form.name} onChange={set('name')} placeholder="e.g. Our Sales ERP" maxLength={80} /></label>
      <label>Address<input value={form.base_url} onChange={set('base_url')} required type="url" placeholder="https://erp.yourcompany.com" /></label>
      <label>Sign-in user<input value={form.username} onChange={set('username')} autoComplete="off" placeholder="A dedicated user for the agent" /></label>
      <label>Password<input value={form.password} onChange={set('password')} type="password" autoComplete="new-password" /></label>
    </div>
    <button className="ax-primary" disabled={busy}>{busy ? 'Signing in and finding forms…' : 'Connect and find forms'}</button>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {result && <p className={result.last_test.status === 'ok' ? 'ax-note' : 'erp-error'} role="status">{result.last_test.message}</p>}
  </form>;
}

function RecordsTable({records, editable, onChange}) {
  const columns = useMemo(() => [...new Set(records.flatMap(r => Object.keys(r)))], [records]);
  return <div className="at-table-wrap"><table className="at-table ax-records">
    <thead><tr><th scope="col">#</th>{columns.map(c => <th key={c} scope="col">{c}</th>)}{editable && <th scope="col"><span className="visually-hidden">Remove</span></th>}</tr></thead>
    <tbody>{records.map((r, i) => <tr key={i}><td>{i + 1}</td>{columns.map(c => <td key={c}>
      {editable ? <input aria-label={`${c} for record ${i + 1}`} value={r[c] ?? ''} onChange={e => onChange(records.map((x, j) => j === i ? {...x, [c]: e.target.value} : x))} /> : (r[c] ?? '')}
    </td>)}{editable && <td><button type="button" className="ax-link" onClick={() => onChange(records.filter((_, j) => j !== i))}>Remove</button></td>}</tr>)}</tbody>
  </table></div>;
}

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
  const [count, setCount] = useState(3);
  const [draft, setDraft] = useState(null);
  const [records, setRecords] = useState([]);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const canDecide = role === 'owner' || role === 'admin';

  useEffect(() => { fetch('/api/agent-actions/agents').then(r => r.json()).then(setAgents).catch(() => {}); }, []);
  const list = targets.data || [];
  const chosen = list.find(t => t.connector_id + '|' + t.tool === target);
  const [picked, setPicked] = useState(false);
  const bestFor = text => {
    const words = (text || '').toLowerCase().match(/[a-z]+/g) || [];
    const stems = words.filter(w => w.length > 3).map(w => w.replace(/(ies|es|s)$/, ''));
    let best = null, bestScore = 0;
    for (const t of list) {
      const title = t.title.toLowerCase();
      const score = stems.reduce((n, w) => n + (title.includes(w) ? 2 : 0), 0) + (/^(add|new|create)/.test(title) ? 1 : 0) + (t.enabled ? 0.5 : 0);
      if (score > bestScore) { best = t; bestScore = score; }
    }
    return bestScore >= 2 ? best : null;
  };
  useEffect(() => {
    if (!target && list.length) {
      const preferred = bestFor(suggestionsOf(agent)[0]) || list.find(t => /customer|lead|contact|client/i.test(t.title)) || list.find(t => t.enabled) || list[0];
      setTarget(preferred.connector_id + '|' + preferred.tool);
    }
  }, [list.length]);
  useEffect(() => {
    if (picked || !instruction.trim()) return;
    const match = bestFor(instruction);
    if (match) setTarget(match.connector_id + '|' + match.tool);
  }, [instruction]);
  const live = draft && (history.data || []).find(a => a.id === draft.id);
  const current = live || draft;
  function suggestionsOf(id) { return (agents.find(a => a.id === id)?.suggestions) || []; }
  const suggestions = suggestionsOf(agent);

  async function enable() {
    setBusy('enable'); setError('');
    try { await api(tenant, `/connectors/${chosen.connector_id}/tools/${encodeURIComponent(chosen.tool)}`, 'PUT', {enabled: true}); await targets.reload(); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }
  async function prepare(event) {
    event.preventDefault(); setBusy('prepare'); setError(''); setDraft(null);
    try {
      const created = await api(tenant, '/agent-actions', 'POST', {agent, instruction: instruction.trim(), connector_id: chosen.connector_id, tool: chosen.tool, count: Number(count)});
      setDraft(created); setRecords(created.records); history.reload();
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
    {!embedded && <PageHeader eyebrow="Agents" title="Agents in your systems">
      Your agents work inside the ERP, CRM or portal you already use. Describe the work, check what the agent prepared, approve it, and the agent enters it in your system and notifies you when it is done.
    </PageHeader>}
    <ol className="ax-howto" aria-label="How it works">
      <li><strong>Connect</strong><span>Your system, once</span></li>
      <li><strong>Describe</strong><span>What the agent should do</span></li>
      <li><strong>Approve</strong><span>Check every record first</span></li>
      <li><strong>Done</strong><span>Posted, logged and notified</span></li>
    </ol>
    {targets.data && !list.length && <QuickConnect tenant={tenant} onConnected={targets.reload} />}
    {list.length > 0 && <form className="ax-panel" onSubmit={prepare} method="post">
      <div className="ax-panel-head"><h2>{embedded ? 'Act in your connected system' : 'Give an agent work'}</h2></div>
      <div className="ax-grid-2">
        {!fixedAgent && <label>Agent<select value={agent} onChange={e => setAgent(e.target.value)}>{agents.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>}
        <label>System and action<select value={target} onChange={e => { setTarget(e.target.value); setPicked(true); }} required>
          {Object.entries(grouped).map(([name, tools]) => <optgroup key={name} label={name}>
            {tools.map(t => <option key={t.tool} value={t.connector_id + '|' + t.tool}>{t.title}{t.enabled ? '' : ' (not enabled yet)'}</option>)}
          </optgroup>)}
        </select></label>
      </div>
      {chosen && !chosen.enabled && <p className="ax-note">Agents can only write through actions an admin has enabled. {canDecide
        ? <button type="button" className="ax-link" onClick={enable} disabled={busy === 'enable'}>Enable “{chosen.title}”</button> : 'Ask an owner or admin to enable it.'}</p>}
      {chosen && <p className="erp-muted ax-fields">Fields the agent fills: {Object.keys(chosen.fields).slice(0, 14).join(', ')}{Object.keys(chosen.fields).length > 14 ? '…' : ''}</p>}
      <label>What should the {agentName} do?<textarea rows={3} value={instruction} onChange={e => setInstruction(e.target.value)} required minLength={3} maxLength={2000}
        placeholder={suggestions[0] || 'Describe the records to create'} /></label>
      {suggestions.length > 0 && <div className="mk-chips" role="group" aria-label="Examples">{suggestions.map(s => <button key={s} type="button" onClick={() => setInstruction(s)}>{s}</button>)}</div>}
      <div className="ax-row">
        <label className="ax-count">Records<input type="number" min={1} max={25} value={count} onChange={e => setCount(e.target.value)} /></label>
        <button className="ax-primary" disabled={!chosen?.enabled || Boolean(busy)}>{busy === 'prepare' ? 'The agent is preparing records…' : 'Prepare records'}</button>
      </div>
      {error && <p className="erp-error" role="alert">{error}</p>}
    </form>}
    {current && <section className="ax-panel" aria-live="polite">
      <div className="ax-panel-head ax-row"><h2>{current.agent_name}: {current.tool_title} in {current.connector_name}</h2><Status value={current.status} /></div>
      <p className="erp-muted">{current.instruction} · prepared by {current.generated_by === 'model' ? 'the AI model' : current.generated_by === 'rules' ? 'the rules engine (model unavailable)' : 'you'}</p>
      <RecordsTable records={current.status === 'awaiting_approval' ? records : current.records} editable={current.status === 'awaiting_approval'} onChange={setRecords} />
      {current.status === 'awaiting_approval' && (canDecide ? <div className="ax-row">
        <button type="button" className="ax-primary" onClick={() => approve(true)} disabled={Boolean(busy) || !records.length}>Approve and post {records.length} records</button>
        <button type="button" onClick={() => approve(false)} disabled={Boolean(busy)}>Reject</button>
        <span className="erp-muted">Also waiting in Control Tower → Approvals.</span></div>
        : <p className="ax-note">Sent for approval. An owner or admin approves it in Control Tower; you'll get a notification when it's done.</p>)}
      {['queued', 'running'].includes(current.status) && <p className="ax-note"><span className="erp-spinner" aria-hidden="true" /> Posting record {current.results.length + 1} of {current.total}…</p>}
      {current.results?.length > 0 && <ul className="ax-results">{current.results.map(r => <li key={r.index} data-ok={r.ok}>
        <Status value={r.ok ? 'succeeded' : 'failed'} /> Record {r.index + 1}: {r.message}</li>)}</ul>}
      {['succeeded', 'partial', 'failed'].includes(current.status) && <p className="ax-note">{current.posted} of {current.total} records posted. Everyone in your organization was notified. <a href="/runs" data-page>See it in Execution Monitoring</a></p>}
    </section>}
    {(history.data || []).length > 0 && <section className="ax-panel">
      <div className="ax-panel-head"><h2>Recent agent work in your systems</h2></div>
      <ul className="ax-list">{history.data.filter(a => !fixedAgent || a.agent === fixedAgent).slice(0, 10).map(a => <li key={a.id} className="ax-history">
        <span><span className="ax-kind">{a.agent_name} · {a.connector_name} · {a.tool_title}</span><strong>{a.instruction}</strong>
          <small>{when(a.created_at)} · {a.posted}/{a.total} posted{a.error ? ' · ' + a.error : ''}</small></span>
        <span className="ax-row"><Status value={a.status} /><button type="button" className="ax-link" onClick={() => { setDraft(a); setRecords(a.records); }}>Open</button></span>
      </li>)}</ul>
    </section>}
    {list.length > 0 && !embedded && <details className="ax-panel"><summary>Connect another system</summary><QuickConnect tenant={tenant} onConnected={targets.reload} /></details>}
  </div>;
}
