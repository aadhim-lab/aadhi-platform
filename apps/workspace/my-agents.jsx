import React, {useState} from 'react';
import {Empty, PageHeader, api, useRoute, useTenantData, when, toMs} from './ui.jsx';

const RESULT = {awaiting_approval: ['Needs approval', 'warn'], completed: ['Finished', 'good'], failed: ['Interrupted', 'bad'], running: ['Running', 'info'],
  no_action: ['Nothing to do', 'muted'], rejected: ['Rejected', 'muted'], cancelled: ['Cancelled', 'muted']};

/** Every agent the organization built, with the controls people need daily: run, pause, open, retire. */
export function MyAgents() {
  const active = useRoute() === '/my-agents';
  const {data, error, reload, ready, tenant} = useTenantData('/custom-agents', {active, every: active ? 15000 : 0});
  const [busy, setBusy] = useState('');
  const [message, setMessage] = useState('');
  if (!active || !ready) return null;
  const canManage = ['owner', 'admin'].includes(window.aadhiSession?.role());
  const open = id => '/agent-builder?agent=' + encodeURIComponent(id);
  async function act(agent, name, call) {
    setBusy(agent.id + name); setMessage('');
    try { await call(); await reload(); } catch (e) { setMessage(e.message); } finally { setBusy(''); }
  }
  const run = agent => act(agent, 'run', async () => {
    const result = await api(tenant, `/custom-agents/${agent.id}/runs`, 'POST');
    setMessage(`${agent.name}: ${result.summary}`);
  });
  const status = (agent, value) => act(agent, 'status', () => api(tenant, `/custom-agents/${agent.id}`, 'PATCH', {status: value}));
  const retire = agent => window.confirm(`Remove ${agent.name}? It stops running. Its history stays in the audit log.`)
    && act(agent, 'retire', () => api(tenant, `/custom-agents/${agent.id}`, 'DELETE'));
  return <div className="ax-page">
    <PageHeader eyebrow="Build" title="My agents" actions={<a className="ax-primary ax-button" data-page href="/agent-builder">Build an agent</a>}>
      The agents your organization built. Run one now, pause it, or open it to see its results and change its settings.
    </PageHeader>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {message && <p className="ax-note" role="status">{message}</p>}
    {!data && !error && <p className="erp-muted" role="status">Loading your agents…</p>}
    {data?.length === 0 && <Empty title="No agents yet" action={<a className="ax-primary ax-button" data-page href="/agent-builder">Choose a ready-made agent</a>}>Pick one for your kind of business, or describe a job you do every day and Aadhi builds an agent for it. You can also <a data-page href="/demo-agents">try a demo agent</a> first.</Empty>}
    {data?.length > 0 && <ul className="ma-list">{data.map(agent => {
      const paused = agent.status !== 'active';
      const app = agent.blueprint?.settings?.app?.connector || agent.blueprint?.settings?.data_source?.connector;
      const demo = agent.blueprint?.settings?.sample;
      const [label, tone] = RESULT[agent.last_run_status] || [];
      return <li key={agent.id} className="ax-panel ma-card">
        <div className="ax-panel-head ax-row"><h2><a data-page href={open(agent.id)}>{agent.name}</a></h2>
          <span className="at-status" data-tone={paused ? 'warn' : 'good'}>{paused ? 'Paused' : 'On'}</span></div>
        <p className="erp-muted">{agent.schedule_label}{agent.next_run_at && !paused ? ` · next ${new Date(toMs(agent.next_run_at)).toLocaleString('en-IN', {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata'})} IST` : ''}{app ? ` · works in ${app}` : ''}{demo && <> · reads <a href={demo.url} target="_blank" rel="noopener noreferrer">{demo.source}</a></>}</p>
        {agent.last_run_at ? <p><span className="at-status" data-tone={tone || 'muted'}>{label || agent.last_run_status}</span> {agent.last_run_summary} <small className="erp-muted">{when(toMs(agent.last_run_at))}</small></p>
          : <p className="erp-muted">Has not run yet.</p>}
        <div className="ax-row ma-actions">
          <button type="button" className="ax-primary" disabled={Boolean(busy) || paused} onClick={() => run(agent)}>{busy === agent.id + 'run' ? 'Running…' : 'Run now'}</button>
          <a className="ax-button" data-page href={open(agent.id)}>{agent.pending_approvals ? 'Review and approve' : 'See results'}</a>
          {canManage && <button type="button" disabled={Boolean(busy)} onClick={() => status(agent, paused ? 'active' : 'paused')}>{paused ? 'Turn on' : 'Pause'}</button>}
          {canManage && <button type="button" className="ax-link" disabled={Boolean(busy)} onClick={() => retire(agent)}>Remove</button>}
        </div>
      </li>;
    })}</ul>}
  </div>;
}
