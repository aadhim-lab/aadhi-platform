import React, {useCallback, useEffect, useMemo, useState} from 'react';

const session = () => window.aadhiSession;
const when = seconds => new Date(seconds * 1000).toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric'});

function Package({pkg, installed, canManage, busy, onInstall, onRemove, highlight}) {
  const live = pkg.status === 'available';
  return <article className={'mk-card' + (highlight ? ' mk-highlight' : '')} id={'pkg-' + pkg.id}>
    <div className="mk-card-head">
      <span className={'mk-tag ' + (installed ? 'mk-installed' : live ? 'mk-live' : 'mk-preview')}>
        {installed ? 'Installed' : live ? 'Live' : 'Preview'}
      </span>
      <span className="erp-muted">{pkg.kind} · {pkg.category}</span>
    </div>
    <h3>{pkg.name}</h3>
    <p>{pkg.summary}</p>
    <ul className="mk-features">{pkg.features.slice(0, 3).map(f => <li key={f}>{f}</li>)}</ul>
    <p className="erp-muted">{pkg.requirements}</p>
    <div className="erp-row mk-actions">
      {installed && <a className="erp-primary mk-link" href={pkg.route} data-page>Open</a>}
      {live && !installed && (canManage
        ? <button type="button" className="erp-primary" disabled={busy === pkg.id} onClick={() => onInstall(pkg)}>
            {busy === pkg.id ? 'Installing…' : 'Install'}</button>
        : <span className="erp-muted">Ask an owner or admin to install this.</span>)}
      {installed && canManage && <button type="button" disabled={busy === pkg.id} onClick={() => onRemove(pkg)}>Remove</button>}
      {!live && <a className="mk-link-plain" href="/shop" target="_blank" rel="noopener">Request early access</a>}
    </div>
  </article>;
}

export function Marketplace() {
  const [ready, setReady] = useState(false);
  const [tenant, setTenant] = useState('');
  const [catalogue, setCatalogue] = useState(null);
  const [installs, setInstalls] = useState([]);
  const [category, setCategory] = useState('');
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(() => new URLSearchParams(location.search).get('install') || '');
  const role = ready ? session()?.role() : '';
  const canManage = role === 'owner' || role === 'admin';
  const base = 'tenants/' + encodeURIComponent(tenant);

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

  useEffect(() => {
    fetch('/api/marketplace/packages').then(r => r.ok ? r.json() : Promise.reject())
      .then(setCatalogue).catch(() => setError('The catalogue could not be loaded. Refresh to try again.'));
  }, []);

  const loadInstalls = useCallback(async () => {
    if (!ready || !tenant) return;
    try { setInstalls(await session().api(base + '/marketplace/installs')); }
    catch (e) { setError(e.message); }
  }, [ready, tenant, base]);
  useEffect(() => { loadInstalls(); }, [loadInstalls]);

  const installedIds = useMemo(() => new Map(installs.map(i => [i.package_id, i.installed_at])), [installs]);

  const install = useCallback(async pkg => {
    setBusy(pkg.id); setError(''); setNotice('');
    try {
      await session().api(base + '/marketplace/installs/' + encodeURIComponent(pkg.id), 'POST');
      await loadInstalls();
      setNotice(`${pkg.name} is ready. Find it under “Installed in this organization” and select Open.`);
    } catch (e) { setError(e.message); }
    finally { setBusy(''); }
  }, [base, loadInstalls]);

  const remove = useCallback(async pkg => {
    if (!window.confirm(`Remove ${pkg.name} from this organization? Its data and history are kept.`)) return;
    setBusy(pkg.id); setError(''); setNotice('');
    try {
      await session().api(base + '/marketplace/installs/' + encodeURIComponent(pkg.id), 'DELETE');
      await loadInstalls();
      setNotice(`${pkg.name} was removed.`);
    } catch (e) { setError(e.message); }
    finally { setBusy(''); }
  }, [base, loadInstalls]);

  const pendingPkg = catalogue?.packages.find(p => p.id === pending);
  const dismissPending = () => {
    setPending('');
    history.replaceState(null, '', location.pathname);
  };

  if (!ready) return null;
  const packages = (catalogue?.packages || []).filter(p =>
    (!category || p.category === category) &&
    (!query.trim() || (p.name + ' ' + p.summary + ' ' + p.category).toLowerCase().includes(query.trim().toLowerCase())));
  const mine = (catalogue?.packages || []).filter(p => installedIds.has(p.id));

  return <div className="erp mk">
    <section className="erp-hero" aria-labelledby="mk-title">
      <div>
        <p className="erp-eyebrow">Aadhi Marketplace</p>
        <h1 id="mk-title">Add agents and solutions to your workspace</h1>
        <p>Install ready-made agents and tools for everyone in your organization. “Live” ones work straight away; “Preview” ones are coming soon.</p>
      </div>
      <ul className="erp-trust">
        <li><span className="erp-badge" data-tone="info">{installs.length} installed</span> For this organization</li>
        <li><span className="erp-badge" data-tone="info">Owner or admin</span> Installs and removals</li>
        <li><span className="erp-badge" data-tone="info">Aadhi-managed</span> Every package is published by Aadhi</li>
      </ul>
    </section>

    {pendingPkg && !installedIds.has(pendingPkg.id) && <section className="mk-confirm" role="region" aria-label="Install request">
      <div>
        <h2>Install {pendingPkg.name}?</h2>
        <p className="erp-muted">You chose this on the Aadhi Marketplace. It will be available to everyone in this organization.</p>
      </div>
      <div className="erp-row">
        {pendingPkg.status === 'available' && canManage
          ? <button type="button" className="erp-primary" disabled={busy === pendingPkg.id}
              onClick={async () => { await install(pendingPkg); dismissPending(); }}>Install now</button>
          : <span className="erp-muted">{pendingPkg.status !== 'available' ? 'This package is in preview.' : 'Ask an owner or admin to install it.'}</span>}
        <button type="button" onClick={dismissPending}>Not now</button>
      </div>
    </section>}

    {notice && <p className="mk-notice mk-sticky" role="status">{notice}</p>}
    {error && <p className="erp-error" role="alert">{error}</p>}

    {mine.length > 0 && <section className="erp-step mk-section" aria-labelledby="mk-mine">
      <h2 id="mk-mine">Installed in this organization</h2>
      <ul className="mk-installed-list">
        {mine.map(p => <li key={p.id}>
          <div><strong>{p.name}</strong><span className="erp-muted">Installed {when(installedIds.get(p.id))}</span></div>
          <a className="erp-primary mk-link" href={p.route} data-page>Open</a>
        </li>)}
      </ul>
    </section>}

    <section className="erp-step mk-section" aria-labelledby="mk-browse">
      <div className="mk-toolbar">
        <h2 id="mk-browse">Browse</h2>
        <label className="visually-hidden" htmlFor="mk-q">Search agents and tools</label>
        <input id="mk-q" type="search" placeholder="Search agents and tools" value={query} onChange={e => setQuery(e.target.value)} />
      </div>
      <div className="mk-chips" role="group" aria-label="Category">
        {['', ...(catalogue?.categories || [])].map(c =>
          <button key={c || 'all'} type="button" aria-pressed={category === c} onClick={() => setCategory(c)}>{c || 'All'}</button>)}
      </div>
      {!catalogue && !error && <p className="erp-muted">Loading the catalogue…</p>}
      {catalogue && !packages.length && <p className="erp-muted">Nothing matches. Try another search or category.</p>}
      <div className="mk-grid">
        {packages.sort((a, b) => (a.status === 'available' ? 0 : 1) - (b.status === 'available' ? 0 : 1)).map(p =>
          <Package key={p.id} pkg={p} installed={installedIds.has(p.id)} canManage={canManage} busy={busy}
            onInstall={install} onRemove={remove} highlight={p.id === pending} />)}
      </div>
    </section>
  </div>;
}
