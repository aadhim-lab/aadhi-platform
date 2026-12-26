import React, {useEffect, useState} from 'react';
import {PageHeader, api, useRoute, useSession} from './ui.jsx';
import {ShowRun} from './agentbuilder.jsx';

let loaded; // fetched once, shared with Agent Builder
export const loadSamples = () => loaded || (loaded = fetch('/api/agent-samples').then(r => r.ok ? r.json() : Promise.reject(new Error('The demo agents could not be loaded. Reload the page to try again.')))
  .catch(error => { loaded = null; throw error; }));

export const defaultsOf = sample => Object.fromEntries(sample.options.map(o => [o.key, o.default]));

function Demo({sample, tenant}) {
  const [options, setOptions] = useState(() => defaultsOf(sample));
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { setRun(null); setError(''); }, [tenant]);
  async function tryIt() {
    setBusy(true); setError('');
    try { setRun(await api(tenant, '/agent-samples/try', 'POST', {id: sample.id, options})); }
    catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const own = '/agent-builder?' + new URLSearchParams({sample: sample.id, ...options});
  const id = 'da-' + sample.id;
  return <li className="ax-panel da-card" data-open={Boolean(run)} aria-labelledby={id}>
    <div className="da-head"><span className="erp-badge" data-tone="info">{sample.agent}</span><h2 id={id}>{sample.title}</h2><p>{sample.what}</p>
      <p className="da-origin">Real data from <a href={sample.source.url} target="_blank" rel="noopener noreferrer">{sample.source.name}</a><small>{sample.source.url}</small></p></div>
    {sample.options.length > 0 && <div className="da-options">{sample.options.map(o => <label key={o.key}>{o.label}
      <select value={options[o.key]} onChange={e => { setOptions({...options, [o.key]: e.target.value}); setRun(null); }}>
        {o.choices.map(c => <option key={c.value} value={c.value}>{c.label}</option>)}</select></label>)}</div>}
    <div className="ax-row da-actions">
      <button type="button" className="ax-primary erp-primary" disabled={busy} aria-label={'Try it now: ' + sample.title} onClick={tryIt}>{busy ? 'Reading the source…' : run ? 'Run again' : 'Try it now'}</button>
      <a className="ax-button" data-page href={own} aria-label={'Make my own: ' + sample.title}>Make my own</a></div>
    {busy && <p className="erp-muted" role="status">Reading the live source. The first time can take up to a minute.</p>}
    {error && <p className="erp-error" role="alert">{error}</p>}
    {run && <section className="da-result" aria-live="polite" aria-label={'Result: ' + sample.title}>
      <ShowRun run={run} live />
      <p className="da-next"><strong>Now make it yours.</strong> {sample.own} {sample.path && <a data-page href={sample.path}>Open the agent</a>}
        {sample.connect && <a data-page href={'/integrations?connect=' + sample.connect}>Connect your system</a>}</p></section>}
  </li>;
}

/** Aadhi's own agents, ready to run on real public data, to try before making your own. */
export function DemoAgents() {
  const active = useRoute() === '/demo-agents';
  const {ready, tenant} = useSession();
  const [samples, setSamples] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => { if (active && ready && !samples) loadSamples().then(s => { setSamples(s); setError(''); }).catch(e => setError(e.message)); }, [active, ready]);
  if (!active || !ready) return null;
  return <div className="ax-page">
    <PageHeader title="Try a demo agent">
      These are Aadhi's own agents working on real, public data. Run one, check it against the original source, then make your own. Trying one saves nothing and changes nothing.
    </PageHeader>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {!samples && !error && <p className="erp-muted" role="status">Loading the demo agents…</p>}
    {samples && <ul className="da-list erp">{samples.map(s => <Demo key={s.id} sample={s} tenant={tenant} />)}</ul>}
  </div>;
}
