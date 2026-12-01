import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';

const navigationGroups = [
  ['Workspace', [
    ['/', 'Overview', '⌂'], ['/app', 'Workspace', '▦', '/app', true],
    ['/browser', 'AI Browser', '◎'], ['/ai-hub', 'AI Hub', '✦', '/ai-hub', true],
  ]],
  ['Build', [
    ['/agents', 'Agent Studio', '◇'], ['/automation', 'Tasks & schedules', '↳', '/tasks', true],
    ['/factory', 'Application Factory', '▤', '/applications', true],
  ]],
  ['Operate', [
    ['/control-tower', 'Control Tower', '◉', '/workspace'],
    ['/runs', 'Execution Monitoring', '▷', '/runs', true],
    ['/settings', 'Team', '⚙', '/team', true],
  ]],
];

function Navigation() {
  const [route, setRoute] = useState({path: location.pathname, signedIn: false});
  useEffect(() => {
    const onRoute = event => setRoute(event.detail);
    document.addEventListener('aadhi-route', onRoute);
    showProduct();
    return () => document.removeEventListener('aadhi-route', onRoute);
  }, []);
  return <nav aria-label="Workspace">
    {navigationGroups.map(([group, links]) => (
      <div className="nav-group" key={group} role="group" aria-label={group}>
        <span className="nav-group-title" aria-hidden="true">{group}</span>
        {links.filter(link => !link[4] || route.signedIn).map(([path, name, icon, routePath = path]) => {
          const active = routePath === route.path ||
            (routePath === '/agents' && route.path.startsWith('/agents/'));
          return <a key={path} data-page href={path} aria-current={active ? 'page' : undefined}>
            <span className="nav-icon" aria-hidden="true">{icon}</span>{name}
          </a>;
        })}
      </div>
    ))}
  </nav>;
}

async function loadJson(path, signal) {
  const response = await fetch(path, {signal});
  if (!response.ok) throw new Error('Catalogue request failed');
  return response.json();
}

const businessSamples = {
  '26': [{id: 'OPP-01', stage: 'qualified'}, {id: 'OPP-02', stage: 'proposal'}],
  '27': [{id: 'PO-01', status: 'open'}, {id: 'PO-02', status: 'closed'}],
};
const examples = {
  '55': '{"records":[{"sales":10}],"columns":["sales"]}',
  '56': '[10, 20, 30]',
  '57': '{"history":[10,20,30],"periods":2}',
};

function Studio() {
  const [path, setPath] = useState(location.pathname);
  const [catalogue, setCatalogue] = useState(null);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('');
  const [onlyReady, setOnlyReady] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const onRoute = event => setPath(event.detail.path);
    document.addEventListener('aadhi-route', onRoute);
    return () => document.removeEventListener('aadhi-route', onRoute);
  }, []);

  useEffect(() => {
    const request = new AbortController();
    Promise.all([
      loadJson('/api/agents', request.signal),
      loadJson('/api/agents/capabilities', request.signal),
    ]).then(([data, capabilities]) => {
      setCatalogue({agents: Array.isArray(data) ? data : data.agents, supported: new Set(capabilities.supported)});
    }).catch(error => {
      if (error.name !== 'AbortError') setFailed(true);
    });
    return () => request.abort();
  }, [attempt]);

  const categories = [...new Set(catalogue?.agents.map(agent => agent.category).filter(Boolean))].sort();
  const matches = catalogue?.agents.filter(agent =>
    (!category || agent.category === category) &&
    (!onlyReady || catalogue.supported.has(String(agent.id))) &&
    [agent.name, agent.category].join(' ').toLowerCase().includes(query.trim().toLowerCase())) ?? [];

  function tryAgent(agent) {
    const id = String(agent.id);
    navigate(document.body.dataset.signedIn === 'true' ? '/tasks' : '/workspace');
    document.dispatchEvent(new CustomEvent('aadhi-agent-draft', {detail: {
      id, name: agent.name || id, sample: businessSamples[id] ? JSON.stringify(businessSamples[id], null, 2) : '', example: examples[id] || 'Describe the task and the result you expect',
    }}));
  }

  const detailId = path.match(/^\/agents\/(\d+)$/)?.[1];
  if (detailId) {
    const agent = catalogue?.agents.find(role => String(role.id) === detailId);
    const available = catalogue?.supported.has(detailId);
    return <>
      <a data-page className="agent-library-back" href="/agents">← Agent library</a>
      {failed && <p role="alert">Agent catalogue unavailable. Reload to retry.</p>}
      {!failed && !catalogue && <p role="status">Loading role…</p>}
      {catalogue && !agent && <p role="status">Agent role not found.</p>}
      {agent && <>
        <div className="studio-intro"><p>{agent.category}</p><h1>{agent.name}</h1></div>
        <section className="agent agent-detail" aria-labelledby="agent-capabilities">
          <h2 id="agent-capabilities">Execution capability</h2>
          {available ? <>
            <p>Prepare a task draft with this agent selected. Review the plan before queuing or scheduling it.</p>
            {businessSamples[detailId] && <>
              <h3>Read-only sample input</h3>
              <pre>{JSON.stringify(businessSamples[detailId], null, 2)}</pre>
            </>}
            <button className="agent-action" type="button" onClick={() => tryAgent(agent)}>Prepare agent task</button>
          </> : <p>This role is registered in the catalogue. Execution support is pending.</p>}
        </section>
      </>}
    </>;
  }

  return <>
    <div className="studio-intro">
      <h1>Agent Studio</h1>
      <p>Find a specialist for your task, then prepare a run for review.</p>
    </div>
    {catalogue && <dl className="studio-counts">
      <div><dt>Registered roles</dt><dd>{catalogue.agents.length}</dd></div>
      <div><dt>Available to run</dt><dd>{catalogue.supported.size}</dd></div>
      <div><dt>Categories</dt><dd>{categories.length}</dd></div>
    </dl>}
    <div className="studio-toolbar">
      <label htmlFor="search">Search agents
        <input id="search" type="search" placeholder="Name or category" value={query}
          onChange={event => setQuery(event.target.value)} />
      </label>
      <label className="studio-category">Category
        <select value={category} onChange={event => setCategory(event.target.value)}>
          <option value="">All categories</option>
          {categories.map(name => <option key={name}>{name}</option>)}
        </select>
      </label>
      <label className="studio-toggle">
        <input type="checkbox" checked={onlyReady} onChange={event => setOnlyReady(event.target.checked)} />
        Available to run
      </label>
    </div>
    <p id="status" role="status">{failed ? 'Catalogue unavailable.' :
      catalogue ? matches.length + ' of ' + catalogue.agents.length + ' registered roles' : 'Loading catalogue…'}</p>
    {failed && <button type="button" onClick={() => {setFailed(false);setAttempt(attempt + 1);}}>Retry catalogue</button>}
    {catalogue && !matches.length && <button type="button" onClick={() => {
      setQuery('');
      setCategory('');
      setOnlyReady(false);
    }}>Clear filters</button>}
    <div id="agents" className="cards">
      {matches.map(agent => {
        const available = catalogue.supported.has(String(agent.id));
        return <article className="agent studio-card" key={agent.id} data-available={available}>
          <span className="studio-agent-icon" aria-hidden="true">{(agent.name || 'A').charAt(0)}</span><small>{agent.category || 'Agent'}</small>
          <h3>{agent.name || agent.id}</h3>
          <p className="studio-status">{businessSamples[agent.id] ? 'Sample data preview · read-only' : available ? 'Available for approved runs' : 'Planned capability'}</p>
          <a data-page className="agent-detail-link" href={'/agents/' + agent.id}
            aria-label={'View ' + agent.name}>View details</a>
          {available && <button className="agent-action" type="button"
            aria-label={'Try ' + (agent.name || agent.id)} onClick={() => tryAgent(agent)}>Try in workspace</button>}
        </article>;
      })}
    </div>
  </>;
}

createRoot(document.getElementById('workspace-sidebar')).render(<Navigation />);
createRoot(document.getElementById('studio-root')).render(<Studio />);
