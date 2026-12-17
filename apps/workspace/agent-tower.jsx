import React, {useCallback, useEffect, useState} from 'react';

const session = () => window.aadhiSession;
const HEALTH = {
  attention: ['Needs attention', 'bad'],
  needs_approval: ['Awaiting approval', 'warn'],
  active: ['Running', 'info'],
  ready: ['Ready', 'good'],
  planned: ['Planned', 'muted'],
  paused: ['Paused', 'warn'],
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
  const [filter, setFilter] = useState('');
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
    const onRoute = event => { if (event.detail?.path === '/agent-tower') load(); };
    document.addEventListener('aadhi-route', onRoute);
    return () => { clearInterval(timer); document.removeEventListener('aadhi-route', onRoute); };
  }, [load]);

  if (!ready) return null;
  const t = data?.totals;
  const agents = (data?.agents || []).filter(a => !filter || a.health === filter);

  return <div className="erp at">
    <section className="erp-hero" aria-labelledby="at-title">
      <div>
        <p className="erp-eyebrow">Operate · Governance</p>
        <h1 id="at-title">Agent Tower</h1>
        <p>Every agent your organization uses, in one place: what it can do, what is waiting for approval, what is running and what needs attention.</p>
        <a className="cta" href="/agent-builder" data-page>Build your own agent</a>
      </div>
      <ul className="erp-trust">
        <li><span className="erp-badge" data-tone="info">Live data</span>From your plans and runs</li>
        <li><span className="erp-badge" data-tone="info">Approval gates</span>Nothing runs without an owner or admin</li>
        <li><span className="erp-badge" data-tone="info">Refreshes</span>Every 15 seconds{updated ? ' · updated ' + updated.toLocaleTimeString('en-IN', {hour: '2-digit', minute: '2-digit'}) : ''}</li>
      </ul>
    </section>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {!data && !error && <p className="erp-muted">Loading the Agent Tower…</p>}
    {t && <>
      <div className="at-tiles">
        <Tile label="Agents in use or ready" value={t.agents} hint={`${t.executable} can run today · ${t.built ? t.built + ' built by you · ' : ''}${t.catalogue} in the catalogue`} />
        <Tile label="Awaiting approval" value={t.awaiting_approval} tone={t.awaiting_approval ? 'warn' : ''} hint="Plans an owner or admin must review" />
        <Tile label="Running or queued" value={t.running} tone={t.running ? 'info' : ''} hint="Picked up by the worker" />
        <Tile label="Succeeded" value={t.succeeded} tone="good" hint="Completed runs" />
        <Tile label="Failed" value={t.failed} tone={t.failed ? 'bad' : ''} hint="Runs that need a look" />
      </div>
      <section className="erp-step" aria-labelledby="at-list">
        <div className="mk-toolbar">
          <h2 id="at-list">Agents</h2>
          <div className="mk-chips" role="group" aria-label="Filter by status">
            {[['', 'All'], ...Object.entries(HEALTH).map(([k, [l]]) => [k, l])].map(([k, l]) =>
              <button key={k || 'all'} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
            <button type="button" onClick={load}>Refresh</button>
          </div>
        </div>
        {!agents.length && <p className="erp-muted">No agents match this filter.</p>}
        <div className="at-table-wrap">
          <table className="at-table">
            <caption className="visually-hidden">Agents with status, approvals and runs</caption>
            <thead><tr><th scope="col">Agent</th><th scope="col">Status</th><th scope="col">Approvals</th><th scope="col">Runs</th><th scope="col">Success</th><th scope="col">Last activity</th><th scope="col"><span className="visually-hidden">Open</span></th></tr></thead>
            <tbody>
              {agents.map(a => {
                const [label, tone] = HEALTH[a.health];
                return <tr key={a.id}>
                  <th scope="row"><strong>{a.name}</strong><small>{a.built ? 'Built agent' : '#' + a.id} · {a.category}{a.package ? ' · ' + a.package.name + (a.package.installed ? ' (installed)' : '') : ''}</small></th>
                  <td><span className="at-status" data-tone={tone}>{label}</span>{!a.executable && <small>Not executable yet</small>}</td>
                  <td>{a.awaiting_approval ? <a href={a.approval_route || '/control-tower'} data-page>{a.awaiting_approval} waiting</a> : <span className="erp-muted">None</span>}</td>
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
        </div>
      </section>
    </>}
  </div>;
}
