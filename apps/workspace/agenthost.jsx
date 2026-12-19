import React, {useEffect, useState} from 'react';

const session = () => window.aadhiSession;

// On an agent address (acme-erp.aadhi.online) the workspace opens scoped to that
// agent: it selects the right organization after sign-in and goes to the agent.
export function AgentHostBanner() {
  const [host, setHost] = useState(null);
  const [member, setMember] = useState(null);

  useEffect(() => {
    let info = null;
    fetch('/api/agent-host', {cache: 'no-store'}).then(r => r.ok ? r.json() : null).then(found => {
      if (!found) return;
      info = found;
      setHost(found);
      document.body.dataset.agentHost = found.agent;
      document.title = `${found.title} · ${found.workspace} · Aadhi`;
      if (location.pathname === '/' || location.pathname === '/overview') window.aadhiNavigate?.(found.path);
      if (session()?.signedIn()) scope();
    }).catch(() => {});
    async function scope() {
      if (!info) return;
      try {
        const mine = await session().api('agent-host');
        setMember(Boolean(mine.member));
        if (!mine.member) return;
        const select = document.getElementById('tenant');
        if (select && select.value !== mine.tenant_id && [...select.options].some(o => o.value === mine.tenant_id)) {
          select.value = mine.tenant_id;
          select.dispatchEvent(new Event('change'));
        }
        if (['/', '/app', '/workspace', '/overview'].includes(location.pathname)) window.aadhiNavigate?.(mine.path);
      } catch { setMember(false); }
    }
    const onSession = () => { if (session()?.signedIn()) setTimeout(scope, 0); else setMember(null); };
    document.addEventListener('aadhi-session', onSession);
    return () => document.removeEventListener('aadhi-session', onSession);
  }, []);

  if (!host) return null;
  const root = location.hostname.split('.').slice(1).join('.');
  return <div className="agent-host-bar" role="note">
    <span className="agent-host-dot" aria-hidden="true" />
    <div><strong>{host.title}</strong><span>{host.workspace} workspace · {location.hostname}</span></div>
    {member === false && <em>You are signed in, but not a member of this workspace.</em>}
    <a href={`https://${root}/app`}>Full workspace</a>
  </div>;
}

// Agent Tower section: every agent's own address, with copy and open, and the
// workspace name that prefixes them (owners and admins can change it).
export function AgentAddresses({tenant, canManage}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [editing, setEditing] = useState(false);
  const [handle, setHandle] = useState('');
  const [copied, setCopied] = useState('');
  const base = 'tenants/' + encodeURIComponent(tenant) + '/agent-hosts';

  useEffect(() => {
    if (!tenant) return;
    setError('');
    session().api(base).then(d => { setData(d); setHandle(d.workspace); }).catch(e => setError(e.message));
  }, [tenant]);

  async function rename(event) {
    event.preventDefault();
    setError('');
    try { const d = await session().api(base + '/workspace', 'PUT', {handle: handle.trim().toLowerCase()}); setData(d); setEditing(false); }
    catch (e) { setError(e.message); }
  }
  async function copy(url) {
    try { await navigator.clipboard.writeText(url); setCopied(url); setTimeout(() => setCopied(''), 1500); } catch {}
  }

  return <section className="ax-panel agent-addresses" aria-labelledby="aa-title">
    <div className="ax-panel-head ax-row">
      <div><h2 id="aa-title">Agent addresses</h2>
        <p>Each agent runs at its own address in your workspace, so teams can bookmark, share, monitor and support it separately.</p></div>
      {data && !editing && canManage && <button type="button" onClick={() => setEditing(true)}>Rename workspace</button>}
    </div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {editing && <form className="ax-row" onSubmit={rename}>
      <label>Workspace name<input value={handle} onChange={e => setHandle(e.target.value)} minLength={3} maxLength={24} pattern="[a-z0-9][a-z0-9-]{1,22}[a-z0-9]" required /></label>
      <button className="ax-primary">Save</button><button type="button" onClick={() => { setEditing(false); setHandle(data.workspace); }}>Cancel</button>
    </form>}
    {!data && !error && <p className="erp-muted">Loading addresses…</p>}
    {data && <ul className="aa-list">
      {data.hosts.map(h => <li key={h.label}>
        <div><strong>{h.title}</strong><code>{h.host}</code></div>
        <span className="at-status" data-tone={h.kind === 'custom' ? 'info' : 'good'}>{h.kind === 'custom' ? 'Your agent' : 'Aadhi agent'}</span>
        <div className="aa-actions">
          {h.url ? <><button type="button" onClick={() => copy(h.url)}>{copied === h.url ? 'Copied' : 'Copy link'}</button>
            <a href={h.url} target="_blank" rel="noopener">Open</a></> : <a href={h.path} data-page>Open</a>}
        </div>
      </li>)}
    </ul>}
  </section>;
}
