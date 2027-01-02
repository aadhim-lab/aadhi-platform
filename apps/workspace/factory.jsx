import React, {useEffect, useState} from 'react';
import {Empty, api, session, toMs, useRoute, useSession, useTenantData, when} from './ui.jsx';

// Application Factory: every app the organization has built, ready to reuse.
export function startFromApp(app, copy) {
  const idea = {name: (copy ? 'Copy of ' : '') + app.name, requirement: app.requirement, app_type: app.app_type};
  try { sessionStorage.setItem('aadhi-builder-idea', JSON.stringify(idea)); } catch {}
  document.dispatchEvent(new CustomEvent('aadhi-builder-idea', {detail: idea}));
  window.aadhiNavigate?.('/builder');
}

export function FactoryApps() {
  const path = useRoute();
  const active = path === '/factory' || path === '/applications';
  const {ready, tenant, role} = useSession();
  const apps = useTenantData('/builder/apps', {active, every: active ? 15000 : 0});
  const [query, setQuery] = useState('');
  const [message, setMessage] = useState('');
  const [subdomain, setSubdomain] = useState(null);
  useEffect(() => { fetch('/api/sites/config').then(r => r.json()).then(c => setSubdomain(c.subdomain)).catch(() => {}); }, []);
  const canManage = role === 'owner' || role === 'admin';
  const siteUrl = slug => subdomain ? `https://${slug}.${subdomain}/` : `${location.origin}/sites/${slug}/`;
  if (!ready || !active) return null;
  const list = (apps.data || []).filter(a => !query || (a.name + ' ' + a.app_type_label + ' ' + a.requirement).toLowerCase().includes(query.toLowerCase()));

  async function download(app) {
    const version = app.versions[app.versions.length - 1];
    try {
      const response = await session().response(`tenants/${encodeURIComponent(tenant)}/artifacts/${version.id}/archive`);
      const url = URL.createObjectURL(await response.blob());
      const a = document.createElement('a'); a.href = url; a.download = app.name.toLowerCase().replace(/[^a-z0-9]+/g, '-') + '.zip';
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) { setMessage('Download failed: ' + e.message); }
  }
  async function remove(app) {
    if (!confirm(`Remove ${app.name}? Its versions stay in the audit history.`)) return;
    try { await api(tenant, `/builder/apps/${app.plan_id}`, 'DELETE'); apps.reload(); } catch (e) { setMessage(e.message); }
  }
  const open = app => window.aadhiNavigate?.('/builder?app=' + app.plan_id);

  return <section className="factory-apps" aria-labelledby="factory-apps-title">
    <div className="factory-apps-head">
      <div><h2 id="factory-apps-title">Your apps</h2>
        <p>Open an app to change it, copy it to start a new one, or download its code.</p></div>
      <label className="ax-search"><span className="visually-hidden">Search apps</span>
        <input type="search" placeholder="Search apps" value={query} onChange={e => setQuery(e.target.value)} /></label>
    </div>
    {message && <p className="erp-error" role="alert">{message}</p>}
    {!apps.data ? <p className="erp-muted">Loading apps…</p> : !list.length
      ? <Empty title={query ? 'No applications match' : 'No apps yet'} action={!query && <a className="ax-primary ax-button" href="/builder" data-page>Create your first app</a>}>{query ? 'Try another search.' : 'Describe the app you need and Aadhi builds it.'}</Empty>
      : <ul className="builder-apps">{list.map(a => {
        const live = a.sites.find(s => s.status === 'live');
        const built = a.versions.length > 0;
        return <li key={a.plan_id}>
          <div><strong>{a.name}</strong>
            <small>{a.app_type_label} · {built ? `${a.versions.length} version${a.versions.length > 1 ? 's' : ''}` : 'not built yet'} · created {when(toMs(a.created_at))}</small>
            <small className="factory-app-req">{a.requirement.slice(0, 160)}</small>
            <span className="erp-row">
              {a.build?.status === 'running' && <span className="erp-badge" data-tone="info">Building…</span>}
              {live && <span className="erp-badge" data-tone="good">Live</span>}
            </span></div>
          <div className="builder-app-actions">
            <button type="button" className="erp-primary" onClick={() => open(a)}>{built ? 'Open and edit' : 'Continue'}</button>
            <button type="button" onClick={() => startFromApp(a, true)}>Reuse as a new app</button>
            {built && <button type="button" onClick={() => download(a)}>Download code</button>}
            {live && <a href={siteUrl(live.slug)} target="_blank" rel="noopener">Visit</a>}
            {canManage && !live && <button type="button" className="ax-link" onClick={() => remove(a)}>Remove</button>}
          </div>
        </li>;
      })}</ul>}
  </section>;
}
