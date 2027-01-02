import React, {useEffect, useState} from 'react';
import {AppSelect, appsOf} from './app-picker.jsx';

let loaded; // fetched once, shared by every page that shows it
export function useUseCases() {
  const [data, setData] = useState(loaded || null);
  useEffect(() => {
    if (loaded) return;
    fetch('/api/agent-use-cases').then(r => r.ok ? r.json() : Promise.reject()).then(d => { loaded = d; setData(d); }).catch(() => {});
  }, []);
  return data;
}

/** Ready-made agents by type of business. Picking one fills in the request with the chosen application. */
export function UseCases({connectors, app, onApp, onPick, busy}) {
  const data = useUseCases();
  const [business, setBusiness] = useState('any');
  const [all, setAll] = useState(false);
  if (!data) return null;
  const fitting = data.use_cases.filter(u => u.businesses.includes(business));
  const shown = all ? fitting : fitting.slice(0, 6);
  const apps = appsOf(connectors);
  return <section className="uc" aria-labelledby="uc-title">
    <h3 id="uc-title">Or start from a ready-made agent</h3>
    <div className="uc-choices">
      <label>Your business<select value={business} onChange={e => { setBusiness(e.target.value); setAll(false); }}>
        {data.businesses.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
      {apps.length > 0 && <label>Your application<AppSelect connectors={connectors} value={app || (apps.length === 1 ? apps[0].id : '')} onChange={onApp} none="Choose your application" /></label>}
    </div>
    <ul className="uc-list">{shown.map(u => <li key={u.id}>
      <button type="button" className="uc-card" disabled={busy} onClick={() => onPick(u)}>
        <strong>{u.title}</strong><span>{u.what}</span><small>{u.app ? 'Works in your application' : 'No application needed'}</small></button></li>)}</ul>
    {fitting.length > shown.length && <button type="button" className="erp-link-button" onClick={() => setAll(true)}>Show all {fitting.length}</button>}
  </section>;
}
