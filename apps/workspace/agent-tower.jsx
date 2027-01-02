import React, {useCallback, useEffect, useState} from 'react';
import {AgentAddresses} from './agenthost.jsx';

const session = () => window.aadhiSession;
const HEALTH = {
  attention: ['Needs attention', 'bad'],
  needs_approval: ['Needs approval', 'warn'],
  active: ['Running', 'info'],
  ready: ['Ready', 'good'],
  paused: ['Paused', 'muted'],
  planned: ['Coming later', 'muted'],
};
const ago = seconds => {
  if (!seconds) return 'No activity yet';
  const diff = Math.max(0, Date.now() / 1000 - seconds);
  if (diff < 60) return 'Just now';
  if (diff < 3600) return Math.round(diff / 60) + ' min ago';
  if (diff < 86400) return Math.round(diff / 3600) + ' h ago';
  return new Date(seconds * 1000).toLocaleDateString('en-IN', {day: 'numeric', month: 'short'});
};

function Tile({label, value, tone, hint}) {
  return <div className="at-tile" data-tone={tone}><span>{label}</span><strong>{value}</strong>{hint && <small>{hint}</small>}</div>;
}

export function AgentTower() {
  const [ready, setReady] = useState(false);
  const [tenant, setTenant] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('used');
  const [updated, setUpdated] = useState(null);

  useEffect(() => {
    const sync = () => {
      const signedIn = Boolean(session()?.signedIn());
      setReady(signedIn);
      setTenant(signedIn ? session().tenant() : '');
    };
    sync();
    document.addEventListener('aadhi-session', sync);
    document.addEventListener('aadhi-tenant', sync);
    return () => { document.removeEventListener('aadhi-session', sync); document.removeEventListener('aadhi-tenant', sync); };
  }, []);

  const load = useCallback(async () => {
    if (!ready || !tenant) return;
    try {
      setData(await session().api('tenants/' + encodeURIComponent(tenant) + '/agent-tower'));
      setUpdated(new Date()); setError('');
    } catch (e) { setError(e.message); }
  }, [ready, tenant]);

  useEffect(() => {
    load();
    const timer = setInterval(() => { if (document.body.dataset.page === '/agent-tower') load(); }, 15000);
    return () => clearInterval(timer);
  }, [load]);

  if (!ready) return null;
  const t = data?.totals;
  // Most of the catalogue has never been used here, so open on the agents that matter to this organization.
  const used = a => a.built || a.package?.installed || a.awaiting_approval || a.runs.succeeded + a.runs.failed + a.runs.running + a.runs.queued > 0;
  const agents = (data?.agents || []).filter(a => !filter || (filter === 'used' ? used(a) : a.health === filter));

  return <div className="erp at">
    <section className="erp-hero" aria-labelledby="at-title">
      <div>
        <p className="erp-eyebrow">Your agents</p>
        <h1 id="at-title">Agent Tower</h1>
        <p>See how your agents are doing: which are running, which wait for your approval, and which need a look.</p>
      </div>
      <ul className="erp-trust">
        <li><span className="erp-badge" data-tone="info">Live</span>From your own work</li>
        <li><span className="erp-badge" data-tone="info">You approve</span>Nothing runs without an owner or admin</li>
        <li><span className="erp-badge" data-tone="info">Refreshes</span>Every 15 seconds{updated ? ' · updated ' + updated.toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit'}) : ''}</li>
      </ul>
    </section>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {!data && !error && <p className="erp-muted">Loading the Agent Tower…</p>}
    {t && <>
      <div className="at-tiles">
        <Tile label="Agents in use" value={data.agents.filter(used).length} hint={`${t.executable} more are ready to use`} />
        <Tile label="Needs approval" value={t.awaiting_approval} tone={t.awaiting_approval ? 'warn' : ''} hint="An owner or admin decides" />
        <Tile label="Running or queued" value={t.running} tone={t.running ? 'info' : ''} hint="Working now or next in line" />
        <Tile label="Succeeded" value={t.succeeded} tone="good" hint="Finished work" />
        <Tile label="Failed" value={t.failed} tone={t.failed ? 'bad' : ''} hint="Work that needs a look" />
      </div>
      <section className="erp-step" aria-labelledby="at-list">
        <div className="mk-toolbar">
          <h2 id="at-list">Agents</h2>
          <div className="mk-chips" role="group" aria-label="Filter by status">
            {[['used', 'In use'], ['', 'All agents'], ...Object.entries(HEALTH).map(([k, [l]]) => [k, l])].map(([k, l]) =>
              <button key={k || 'all'} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
            <button type="button" onClick={load}>Refresh</button>
          </div>
        </div>
        {!agents.length && (filter === 'used' ? <div className="ax-empty"><strong>No agents in use yet</strong>
          <p>Give an agent a task and it appears here with its results. You do not need to install anything first.</p>
          <span className="ax-row"><a className="ax-primary ax-button" href="/tasks" data-page>Give an agent a task</a>
            <button type="button" onClick={() => setFilter('')}>See all agents</button></span></div>
          : <p className="erp-muted">No agents match this filter.</p>)}
        {agents.length > 0 && <div className="at-table-wrap">
          <table className="at-table">
            <caption className="visually-hidden">Agents with status, approvals and runs</caption>
            <thead><tr><th scope="col">Agent</th><th scope="col">Status</th><th scope="col">Approvals</th><th scope="col">Runs</th><th scope="col">Success</th><th scope="col">Last activity</th><th scope="col"><span className="visually-hidden">Open</span></th></tr></thead>
            <tbody>
              {agents.map(a => {
                const [label, tone] = HEALTH[a.health];
                return <tr key={a.id}>
                  <th scope="row"><strong>{a.name}</strong><small>{a.category}{a.package ? ' · ' + a.package.name + (a.package.installed ? ' (installed)' : '') : ''}</small></th>
                  <td><span className="at-status" data-tone={tone}>{label}</span>{!a.executable && <small>Not available yet</small>}</td>
                  <td>{a.awaiting_approval ? <a href={a.built ? '/agent-builder' : '/control-tower'} data-page>{a.awaiting_approval} waiting</a> : <span className="erp-muted">None</span>}</td>
                  <td className="at-runs">
                    <span title="Succeeded">✓ {a.runs.succeeded}</span>
                    <span title="Running or queued">▶ {a.runs.running + a.runs.queued}</span>
                    <span title="Failed" data-bad={a.runs.failed > 0}>✕ {a.runs.failed}</span>
                  </td>
                  <td>{a.success_rate == null ? <span className="erp-muted">—</span> : a.success_rate + '%'}</td>
                  <td><span>{ago(a.last_activity)}</span>{a.last_task && <small title={a.last_task}>{a.last_task}</small>}{a.last_error && <small className="at-error">{a.last_error}</small>}</td>
                  <td>{a.package?.route ? <a className="mk-link-plain" href={a.package.route} data-page>Open</a>
                    : <a className="mk-link-plain" href={'/agents/' + a.id} data-page>Details</a>}</td>
                </tr>;
              })}
            </tbody>
          </table>
        </div>}
      </section>
      <AgentAddresses tenant={tenant} canManage={['owner', 'admin'].includes(session()?.role())} />
    </>}
  </div>;
}
