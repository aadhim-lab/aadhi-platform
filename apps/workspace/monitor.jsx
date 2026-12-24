import React, {useEffect, useMemo, useState} from 'react';
import {Empty, JsonView, PageHeader, Status, StepTrack, Tile, api, session, toMs, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';

const FILTERS = [['', 'All'], ['running', 'Running'], ['needs_approval', 'Needs approval'], ['succeeded', 'Succeeded'], ['failed', 'Failed']];
const KINDS = [['', 'All agents'], ['run', 'Tasks'], ['action', 'Connected systems'], ['build', 'App Builder'], ['agent_run', 'Agents you built']];

function duration(item) {
  if (!item.started_at || !item.finished_at) return '';
  const s = Math.max(0, Math.round((item.finished_at - item.started_at) / 1000));
  return s < 60 ? s + ' s' : Math.floor(s / 60) + ' min ' + (s % 60) + ' s';
}

function Detail({item, tenant}) {
  const [view, setView] = useState('visual');
  const [detail, setDetail] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    setDetail(null); setError('');
    session().api(item.detail_url.replace(/^\/api\//, '')).then(setDetail).catch(e => setError(e.message));
  }, [item.detail_url, item.status]);
  return <div className="ax-detail">
    <div className="studio-view-switch" role="group" aria-label="Log view">
      <button type="button" aria-pressed={view === 'visual'} onClick={() => setView('visual')}>Steps</button>
      <button type="button" aria-pressed={view === 'json'} onClick={() => setView('json')}>Technical log</button>
    </div>
    {view === 'visual' ? <div className="ax-timeline">
      <ol>
        <li data-state="done"><strong>Started</strong><span>{when(item.started_at)}</span></li>
        {item.steps.map((s, i) => <li key={i} data-state={s.state}><strong>{s.label}</strong><span>{s.message || s.state}</span></li>)}
        {item.finished_at && <li data-state={item.status === 'succeeded' ? 'done' : 'failed'}><strong>Finished</strong><span>{when(item.finished_at)} {duration(item) && '· ' + duration(item)}</span></li>}
      </ol>
      {item.error && <p className="erp-error">{item.error}</p>}
      {detail?.results && Array.isArray(detail.results) && item.kind === 'run' && <Outputs results={detail.results} />}
      {item.kind === 'action' && detail?.records && <div className="at-table-wrap"><table className="at-table ax-records">
        <thead><tr><th scope="col">#</th>{Object.keys(detail.records[0] || {}).map(k => <th key={k} scope="col">{k}</th>)}<th scope="col">Result</th></tr></thead>
        <tbody>{detail.records.map((r, i) => {
          const res = detail.results.find(x => x.index === i);
          return <tr key={i}><td>{i + 1}</td>{Object.keys(detail.records[0] || {}).map(k => <td key={k}>{r[k] ?? ''}</td>)}
            <td>{res ? <><Status value={res.ok ? 'succeeded' : 'failed'} /> <small>{res.message}</small></> : <Status value={detail.status === 'running' ? 'running' : 'queued'} />}</td></tr>;
        })}</tbody></table></div>}
    </div> : (error ? <p className="erp-error">{error}</p> : detail ? <JsonView value={detail} /> : <p className="erp-muted">Loading the log…</p>)}
  </div>;
}

function Outputs({results}) {
  return <div className="ax-outputs">{results.map((r, i) => {
    const text = typeof r?.output === 'string' ? r.output : r?.summary?.text || r?.answer || null;
    return <div key={i} className="ax-output"><span className="ax-kind">Step {i + 1} output</span>
      {text ? <p>{text.slice(0, 1200)}</p> : <JsonView value={r} />}</div>;
  })}</div>;
}

export function Monitor() {
  const path = useRoute();
  const active = path === '/runs';
  const {data, error, reload, tenant, ready} = useTenantData('/activity', {active, every: active ? 5000 : 0});
  const {role} = useSession();
  const [status, setStatus] = useState('');
  const [kind, setKind] = useState('');
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState('');
  const [note, setNote] = useState('');
  const items = useMemo(() => (data?.items || []).filter(i => (!status || i.status === status || (status === 'running' && i.status === 'queued') || (status === 'failed' && i.status === 'partial')) && (!kind || i.kind === kind) &&
    (!query || (i.title + i.agent + i.source).toLowerCase().includes(query.toLowerCase()))), [data, status, kind, query]);
  if (!ready) return null;
  const canControl = role === 'owner' || role === 'admin';
  const c = data?.counts || {};

  async function control(action) {
    if (action === 'stop' && !confirm('Stop all agents now? Everything that is waiting or running for your organization is cancelled, and no agent can start until you turn them back on.')) return;
    try { await api(tenant, '/control/' + action, 'POST'); setNote(action === 'stop' ? 'All agents are stopped. Waiting and running work was cancelled.' : 'Agents are on again. Cancelled work does not restart by itself; run it again when you are ready.'); reload(); }
    catch (e) { setNote(e.message); }
  }
  async function cancel(item) {
    try { await api(tenant, `/runs/${item.id}/cancel`, 'POST'); reload(); } catch (e) { setNote(e.message); }
  }

  return <div className="ax-page">
    <PageHeader title="Activity" actions={<>
      <button type="button" onClick={reload}>Refresh</button>
      {canControl && data && (data.automation_stopped
        ? <button type="button" className="ax-primary" onClick={() => control('resume')}>Turn agents back on</button>
        : <button type="button" className="ax-danger" onClick={() => control('stop')}>Stop all agents</button>)}</>}>
      Everything your agents have done or are doing now. Select a line to see each step and its result.
    </PageHeader>
    {data?.automation_stopped && <p className="erp-error" role="alert">All agents are stopped for your organization. {canControl ? 'Select “Turn agents back on” to continue.' : 'Ask an owner or admin to turn them back on.'}</p>}
    {note && <p className="ax-note" role="status">{note}</p>}
    {error && <p className="erp-error" role="alert">{error}</p>}
    <div className="at-tiles">
      <Tile label="Running now" value={(c.running || 0) + (c.queued || 0)} tone={(c.running || c.queued) ? 'info' : ''} hint="Running or queued" />
      <Tile label="Needs approval" value={c.needs_approval || 0} tone={c.needs_approval ? 'warn' : ''} href="/control-tower" hint="Open Approvals" />
      <Tile label="Succeeded" value={c.succeeded || 0} tone="good" />
      <Tile label="Failed" value={c.failed || 0} tone={c.failed ? 'bad' : ''} />
    </div>
    <section className="ax-panel">
      <div className="ax-filters">
        <label className="ax-search"><span className="visually-hidden">Find a run</span><input type="search" placeholder="Search by task, agent or system" value={query} onChange={e => setQuery(e.target.value)} /></label>
        <div className="mk-chips" role="group" aria-label="Status">{FILTERS.map(([k, l]) => <button key={k || 'all'} type="button" aria-pressed={status === k} onClick={() => setStatus(k)}>{l}</button>)}</div>
        <label className="ax-kind-filter"><span className="visually-hidden">Kind of work</span><select value={kind} onChange={e => setKind(e.target.value)}>{KINDS.map(([k, l]) => <option key={k || 'all'} value={k}>{l}</option>)}</select></label>
      </div>
      {!data && !error && <p className="erp-muted">Loading activity…</p>}
      {data && !items.length && (data.items.length ? <Empty title="Nothing matches" action={<button type="button" onClick={() => { setStatus(''); setKind(''); setQuery(''); }}>Show everything</button>}>Try another search or filter.</Empty>
        : <Empty title="Nothing has run yet" action={<a className="ax-link" href="/actions" data-page>Give an agent work</a>}>When an agent works, you can follow each step here.</Empty>)}
      <ul className="ax-list ax-runs">
        {items.map(item => <li key={item.kind + item.id} data-open={open === item.kind + item.id}>
          <button type="button" className="ax-run-row" aria-expanded={open === item.kind + item.id} onClick={() => setOpen(open === item.kind + item.id ? '' : item.kind + item.id)}>
            <span className="ax-run-main"><span className="ax-kind">{item.agent} · {item.source}</span><strong>{workTitle(item.title, item.agent)}</strong>
              <small>{when(item.started_at)}{duration(item) && ' · ' + duration(item)}{item.total != null && ` · ${item.posted} of ${item.total} posted`}</small></span>
            <StepTrack steps={item.steps.slice(0, 12)} />
            <Status value={item.status} />
          </button>
          {open === item.kind + item.id && <>
            {item.kind === 'run' && ['queued', 'running'].includes(item.status) && <button type="button" className="ax-link" onClick={() => cancel(item)}>Cancel this run</button>}
            <Detail item={item} tenant={tenant} />
          </>}
        </li>)}
      </ul>
    </section>
  </div>;
}
