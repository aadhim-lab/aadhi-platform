import React, {useEffect, useState} from 'react';

const session = () => window.aadhiSession;

// On an agent address (acme-erp.aadhi.online) the workspace opens scoped to that
// agent: it selects the right organization after sign-in and goes to the agent.
// Open an agent address already signed in: a one-time code travels in the URL fragment.
export async function openAgentAddress(url) {
  const win = window.open('about:blank', '_blank');
  try {
    const {code} = await session().api('session/handoff', 'POST', {host: new URL(url).hostname});
    if (win) { win.opener = null; win.location.href = url + '#aadhi-handoff=' + code; } else location.href = url + '#aadhi-handoff=' + code;
  } catch {
    if (win) { win.opener = null; win.location.href = url; } else location.href = url;
  }
}

function AgentConsole({tenant, label}) {
  const [data, setData] = useState(null);
  useEffect(() => {
    if (!tenant) return undefined;
    const load = () => session().api(`tenants/${encodeURIComponent(tenant)}/agent-hosts/${encodeURIComponent(label)}/summary`).then(setData).catch(() => {});
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [tenant, label]);
  if (!data) return null;
  const c = data.counts;
  const waiting = (c.awaiting_approval || 0) + (c.needs_approval || 0) + (c.requires_review || 0);
  return <div className="agent-console" aria-label={`${data.agent.title} at a glance`}>
    <div className="agent-console-tiles">
      <a href={data.agent.path} data-page><span>Running</span><strong>{(c.running || 0) + (c.queued || 0)}</strong></a>
      <a href="/control-tower" data-page data-tone={waiting ? 'warn' : ''}><span>Waiting for approval</span><strong>{waiting}</strong></a>
      <a href="/runs" data-page><span>Succeeded</span><strong>{(c.succeeded || 0) + (c.partial || 0)}</strong></a>
      <a href="/runs" data-page data-tone={c.failed ? 'bad' : ''}><span>Failed</span><strong>{c.failed || 0}</strong></a>
    </div>
    {data.recent.length > 0 && <ul className="agent-console-recent">{data.recent.slice(0, 4).map(i => <li key={i.kind + i.id}>
      <span className="at-status" data-tone={i.status === 'failed' ? 'bad' : i.status === 'succeeded' ? 'good' : 'info'}>{i.status.replaceAll('_', ' ')}</span>
      <span>{i.title}</span></li>)}</ul>}
  </div>;
}

export function AgentHostBanner() {
  const [host, setHost] = useState(null);
  const [member, setMember] = useState(null);
  const [tenant, setTenant] = useState('');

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
        setTenant(mine.tenant_id);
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
    <a href={`https://${root}/app`} onClick={event => { if (session()?.signedIn()) { event.preventDefault(); openAgentAddress(`https://${root}/app`); } }}>Full workspace</a>
    {member && tenant && <AgentConsole tenant={tenant} label={host.label} />}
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
      <div><h2 id="aa-title">{data && !data.subdomains ? 'Agent links' : 'Agent addresses'}</h2>
        <p>{data && !data.subdomains ? 'Each agent has a direct link in your workspace, so teams can bookmark and share it. Links open after the usual sign-in and stay private to your organization.' : 'Each agent runs at its own address in your workspace, so teams can bookmark, share, monitor and support it separately.'}</p></div>
      {data && data.subdomains && !editing && canManage && <button type="button" onClick={() => setEditing(true)}>Rename workspace</button>}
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
          {h.url && !h.subdomain ? <><button type="button" onClick={() => copy(h.url)}>{copied === h.url ? 'Copied' : 'Copy link'}</button>
            <a href={h.path} data-page>Open</a></> : h.url ? <><button type="button" onClick={() => copy(h.url)}>{copied === h.url ? 'Copied' : 'Copy link'}</button>
            <a href={h.url} target="_blank" rel="noopener" onClick={event => { event.preventDefault(); openAgentAddress(h.url); }}>Open</a></> : <a href={h.path} data-page>Open</a>}
        </div>
      </li>)}
    </ul>}
  </section>;
}
