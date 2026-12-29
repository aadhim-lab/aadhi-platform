import React, {useEffect, useState} from 'react';
import {PageHeader, api, Empty, toMs, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';

const KIND = {plan: 'Plan', agent_run: 'Your agent', action: 'Connected system', social: 'Posts'};

/** One approval inbox for every agent: plans, built-agent runs and actions in connected systems. */
export function ApprovalsInbox({limit, compact, active = true, onChange}) {
  const {tenant, role} = useSession();
  const {data, error, reload} = useTenantData('/approvals', {active, every: 15000});
  const path = useRoute();
  useEffect(() => { reload(); }, [path]);
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState('');
  const [open, setOpen] = useState('');
  const [always, setAlways] = useState('');
  const canDecide = role === 'owner' || role === 'admin';

  async function decide(item, approve) {
    setBusy(item.kind + item.id); setMessage('');
    try {
      await api(tenant, `/approvals/${item.kind}/${encodeURIComponent(item.id)}`, 'POST', {approve, always: approve && always === item.id});
      setMessage(`${approve ? 'Approved' : 'Rejected'}: ${workTitle(item.title, item.agent)}` + (approve && item.kind === 'action' ? '. The agent is working on it now, in the background.' + (always === item.id ? ' It will not ask for this again.' : '') : approve && item.runs_on_approval ? '. It is running now; you will be notified when it finishes.' : ''));
      setAlways('');
      await reload(); onChange?.(item);
    } catch (e) { setMessage(e.message); }
    finally { setBusy(''); }
  }

  if (error) return <p className="erp-error" role="alert">{error}</p>;
  if (!data) return <p className="erp-muted">Loading approvals…</p>;
  const items = limit ? data.items.slice(0, limit) : data.items;
  return <div className="ax-approvals">
    {message && <p className="ax-note" role="status">{message}</p>}
    {!items.length && <Empty title="Nothing is waiting for approval">When any agent prepares work that changes something, it appears here first.</Empty>}
    <ul className="ax-list">
      {items.map(item => <li key={item.kind + item.id} className="ax-approval">
        <div className="ax-approval-main">
          <span className="ax-kind">{item.agent} · {KIND[item.kind]}</span>
          <strong>{workTitle(item.title, item.agent)}</strong>
          <small>{item.summary} · {item.source} · {when(toMs(item.created_at))}</small>
          {item.invented && <p className="ax-warning">Made-up examples. Approve only if you want them in {item.place}.</p>}
          {!compact && item.records && <>
            <button type="button" className="ax-link" aria-expanded={open === item.id} onClick={() => setOpen(open === item.id ? '' : item.id)}>
              {open === item.id ? 'Hide records' : item.total > item.records.length ? `Show the first ${item.records.length} of ${item.total} records` : `Show the ${item.records.length} records`}</button>
            {open === item.id && <div className="at-table-wrap"><table className="at-table ax-records">
              <thead><tr>{Object.keys(item.records[0] || {}).map(k => <th key={k} scope="col">{k}</th>)}</tr></thead>
              <tbody>{item.records.map((r, i) => <tr key={i}>{Object.keys(item.records[0] || {}).map(k => <td key={k}>{r[k] ?? ''}</td>)}</tr>)}</tbody>
            </table></div>}
          </>}
          {!compact && canDecide && item.can_always_allow && <label className="ax-check"><input type="checkbox" checked={always === item.id} onChange={e => setAlways(e.target.checked ? item.id : '')} />
            <span>From now on, do “{item.work}” in {item.place} without asking me</span></label>}
        </div>
        <div className="ax-approval-actions">
          {item.open_to_decide ? null : canDecide ? <>
            <button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={() => decide(item, true)}>{busy === item.kind + item.id ? 'Working…' : item.runs_on_approval ? 'Approve and run' : 'Approve'}</button>
            <button type="button" disabled={Boolean(busy)} onClick={() => decide(item, false)}>Reject</button>
          </> : <span className="erp-muted">Owner or admin approves</span>}
          <a href={item.link} data-page className={item.open_to_decide ? 'ax-button' : 'ax-link'}>{item.open_to_decide ? 'Check the posts' : 'Open'}</a>
        </div>
      </li>)}
    </ul>
    {limit && data.items.length > limit && <a href="/control-tower" data-page className="ax-link">See all {data.items.length} approvals</a>}
  </div>;
}

/** Work the organization allowed for good, with a way to end it. */
function AlwaysAllowed({version}) {
  const {tenant, role} = useSession();
  const active = ['/control-tower', '/workspace'].includes(useRoute());  // the app serves this page under both
  const {data, reload} = useTenantData('/standing-approvals', {active});
  const [error, setError] = useState('');
  useEffect(() => { reload(); }, [version]);
  if (!data) return null;
  const canDecide = role === 'owner' || role === 'admin';
  async function stop(item) {
    setError('');
    try { await api(tenant, '/standing-approvals/' + encodeURIComponent(item.id), 'DELETE'); await reload(); } catch (e) { setError(e.message); }
  }
  return <section className="ax-always" aria-labelledby="ax-always-title">
    <h2 id="ax-always-title">Allowed from now on</h2>
    <p className="erp-muted">Your agents do this work without asking, up to 200 records at a time from your lists and 10 that they work out themselves. Payments, deletions, emails and made-up examples always ask first.</p>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {!data.length ? <p className="erp-muted">Nothing yet. When you approve work, tick “From now on” to stop being asked for that kind of work.</p>
      : <ul className="ax-list">{data.map(item => <li key={item.id} className="ax-approval">
        <div className="ax-approval-main"><strong>{item.tool_title} in {item.connector_name}</strong><small>Allowed {when(toMs(item.granted_at))}</small></div>
        {canDecide && <button type="button" onClick={() => stop(item)}>Ask me again</button>}</li>)}</ul>}
  </section>;
}

export function ControlTowerApprovals() {
  const {ready} = useSession();
  const [version, setVersion] = useState(0);
  if (!ready) return null;
  return <section className="ax-page ax-ct-approvals" aria-label="Approvals">
    <PageHeader title="Approvals">Everything your agents want to do that needs a yes from you. Open an item to check it, then approve or reject it. Nothing happens until you do.</PageHeader>
    <div className="ax-panel">
      <ApprovalsInbox onChange={() => setVersion(v => v + 1)} />
      <AlwaysAllowed version={version} />
    </div>
  </section>;
}
