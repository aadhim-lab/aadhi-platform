import React, {useEffect, useState} from 'react';
import {api, Empty, toMs, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';

const KIND = {plan: 'Plan', agent_run: 'Your agent', action: 'Connected system'};

/** One approval inbox for every agent: plans, built-agent runs and actions in connected systems. */
export function ApprovalsInbox({limit, compact, active = true, onChange}) {
  const {tenant, role} = useSession();
  const {data, error, reload} = useTenantData('/approvals', {active, every: 15000});
  const path = useRoute();
  useEffect(() => { reload(); }, [path]);
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState('');
  const [open, setOpen] = useState('');
  const canDecide = role === 'owner' || role === 'admin';

  async function decide(item, approve) {
    setBusy(item.kind + item.id); setMessage('');
    try {
      await api(tenant, `/approvals/${item.kind}/${encodeURIComponent(item.id)}`, 'POST', {approve});
      setMessage(`${approve ? 'Approved' : 'Rejected'}: ${workTitle(item.title, item.agent)}` + (approve && item.kind === 'action' ? '. The agent is posting the records now.' : approve && item.runs_on_approval ? '. It is running now; you will be notified when it finishes.' : ''));
      await reload(); onChange?.();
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
          {!compact && item.records && <>
            <button type="button" className="ax-link" aria-expanded={open === item.id} onClick={() => setOpen(open === item.id ? '' : item.id)}>
              {open === item.id ? 'Hide records' : `Show the ${item.records.length} records`}</button>
            {open === item.id && <div className="at-table-wrap"><table className="at-table ax-records">
              <thead><tr>{Object.keys(item.records[0] || {}).map(k => <th key={k} scope="col">{k}</th>)}</tr></thead>
              <tbody>{item.records.map((r, i) => <tr key={i}>{Object.keys(item.records[0] || {}).map(k => <td key={k}>{r[k] ?? ''}</td>)}</tr>)}</tbody>
            </table></div>}
          </>}
        </div>
        <div className="ax-approval-actions">
          {canDecide ? <>
            <button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={() => decide(item, true)}>{busy === item.kind + item.id ? 'Working…' : item.runs_on_approval ? 'Approve and run' : 'Approve'}</button>
            <button type="button" disabled={Boolean(busy)} onClick={() => decide(item, false)}>Reject</button>
          </> : <span className="erp-muted">Owner or admin approves</span>}
          <a href={item.link} data-page className="ax-link">Open</a>
        </div>
      </li>)}
    </ul>
    {limit && data.items.length > limit && <a href="/control-tower" data-page className="ax-link">See all {data.items.length} approvals</a>}
  </div>;
}

export function ControlTowerApprovals() {
  const {ready} = useSession();
  if (!ready) return null;
  return <section className="ax-panel ax-ct-approvals" aria-labelledby="ct-approvals">
    <div className="ax-panel-head"><p className="ax-eyebrow">Control Tower</p><h1 id="ct-approvals">Approvals</h1>
      <p>Everything your agents want to do that needs a yes from you. Open an item to check it, then approve or reject it. Nothing happens until you do.</p></div>
    <ApprovalsInbox />
  </section>;
}
