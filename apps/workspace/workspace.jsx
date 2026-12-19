import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {ErpAgent} from './erp.jsx';
import {AppBuilder} from './builder.jsx';
import {FactoryApps} from './factory.jsx';
import {Marketplace} from './marketplace.jsx';
import {AgentTower} from './agent-tower.jsx';
import {AgentBuilder} from './agentbuilder.jsx';
import {Dashboard} from './dashboard.jsx';
import {Monitor} from './monitor.jsx';
import {ModelPlans} from './plans.jsx';
import {Tasks} from './tasks.jsx';
import {AgentActions} from './actions.jsx';
import {ControlTowerApprovals} from './approvals.jsx';
import {NotificationBell} from './bell.jsx';
import {Icon, navigationGroups} from './nav.jsx';
import {MobileShell} from './mobile.jsx';
import {AgentHostBanner} from './agenthost.jsx';
import {AccountBanner, Billing, WorkspaceSettings, OperatorAdmin} from './account-center.jsx';
import {AssistantPanel} from './assistant.jsx';

function Navigation() {
  const [route, setRoute] = useState({path: location.pathname, signedIn: false});
  useEffect(() => {
    const onRoute = event => setRoute(event.detail);
    document.addEventListener('aadhi-route', onRoute);
    showProduct();
    return () => document.removeEventListener('aadhi-route', onRoute);
  }, []);
  useEffect(() => {
    if (!matchMedia('(max-width:760px)').matches) return;
    const nav = document.querySelector('#workspace-sidebar nav');
    const current = nav?.querySelector('a[aria-current=page]');
    if (nav && current) nav.scrollLeft = current.offsetLeft - 12;
  }, [route.path]);
  return <><div className="drawer-head">
    <img src="/public/aadhi-mark-96.png" alt="Aadhi" width="32" height="32" />
    <button type="button" className="icon-button" aria-label="Close menu"
      onClick={() => document.dispatchEvent(new Event('aadhi-close-panels'))}><Icon name="close" /></button>
  </div><nav aria-label="Workspace">
    {navigationGroups.map(([group, links]) => (
      <div className="nav-group" key={group} role="group" aria-label={group}>
        <span className="nav-group-title" aria-hidden="true">{group}</span>
        {links.filter(link => (!link[4] || route.signedIn) && !(link[5] && route.signedIn) && (!link[6] || document.body.dataset.platformAdmin === 'true')).map(([path, name, icon, routePath = path]) => {
          const active = routePath === route.path ||
            (routePath === '/agents' && route.path.startsWith('/agents/'));
          return <a key={path} data-page href={path} aria-current={active ? 'page' : undefined}>
            <Icon name={icon} className="nav-icon" /><span>{name}</span>
          </a>;
        })}
      </div>
    ))}
  </nav></>;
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
const agentDescriptions = {
  '2': 'Identify the scope, constraints, acceptance criteria, and open questions for a requirement.',
  '26': 'Summarize CRM opportunities by stage using a sample dataset.',
  '27': 'Summarize ERP orders by status using a sample dataset.',
  '55': 'Select specified columns from a set of JSON records.',
  '56': 'Calculate descriptive statistics for supplied numbers or a projected column.',
  '57': 'Produce a baseline forecast from numeric history or an earlier projection.',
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
  const [availability, setAvailability] = useState('ready');
  const [sort, setSort] = useState('catalogue');
  const [view, setView] = useState('grid');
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

  const availabilityOf = agent => businessSamples[agent.id] ? 'sample'
    : catalogue?.supported.has(String(agent.id)) ? 'ready' : 'planned';
  const categories = [...new Set(catalogue?.agents.map(agent => agent.category).filter(Boolean))].sort();
  const matches = catalogue?.agents.filter(agent =>
    (!category || agent.category === category) &&
    (!availability || availabilityOf(agent) === availability ||
      (availability === 'ready' && availabilityOf(agent) === 'sample')) &&
    [agent.name, agent.category, agentDescriptions[agent.id]].join(' ').toLowerCase()
      .includes(query.trim().toLowerCase())) ?? [];
  if (sort === 'name') matches.sort((a, b) => a.name.localeCompare(b.name));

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
    <div className="studio-reference-header">
      <span className="studio-agent-icon"><Icon name="agent" /></span>
      <div><h1>Agent Studio</h1><p>Find a specialist for your task, then prepare a run for review.</p></div>
      <a className="cta" href="/automation" data-page>Start a task</a>
    </div>
    <nav className="studio-sections" aria-label="Agent Studio sections">
      <a data-page href="/agents" aria-current="page"><Icon name="agents" />Agent Library</a>
      <a data-page href="/automation"><Icon name="schedule" />Workflows</a>
      <a data-page href="/runs"><Icon name="runs" />Execution &amp; Logs</a>
    </nav>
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
      <label className="studio-category">Availability
        <select value={availability} onChange={event => setAvailability(event.target.value)}>
          <option value="">All statuses</option>
          <option value="ready">Available to run</option>
          <option value="sample">Sample data preview</option>
          <option value="planned">Planned capability</option>
        </select>
      </label>
      <div className="studio-view-switch" role="group" aria-label="Agent library layout">
        <button type="button" aria-pressed={view === 'grid'} onClick={() => setView('grid')}>Grid view</button>
        <button type="button" aria-pressed={view === 'list'} onClick={() => setView('list')}>List view</button>
      </div>
    </div>
    <div className="studio-library-heading">
      <h2>Agent Library</h2>
      <label>Sort agents
        <select value={sort} onChange={event => setSort(event.target.value)}>
          <option value="catalogue">Catalogue order</option>
          <option value="name">Name A–Z</option>
        </select>
      </label>
    </div>
    <p id="status" role="status">{failed ? 'Catalogue unavailable.' :
      catalogue ? matches.length + ' of ' + catalogue.agents.length + ' registered roles' : 'Loading catalogue…'}</p>
    {failed && <button type="button" onClick={() => {setFailed(false);setAttempt(attempt + 1);}}>Retry catalogue</button>}
    {catalogue && !matches.length && <button type="button" onClick={() => {
      setQuery('');
      setCategory('');
      setAvailability('');
    }}>Clear filters</button>}
    <div id="agents" className="cards" data-view={view}>
      {matches.map(agent => {
        const available = catalogue.supported.has(String(agent.id));
        return <article className="agent studio-card" key={agent.id} data-available={available}>
          <div className="studio-card-heading">
            <span className="studio-agent-icon"><Icon name="agent" /></span>
            <div><h3>{agent.name || agent.id}</h3><small>{agent.category || 'Agent'}</small></div>
          </div>
          {agentDescriptions[agent.id] && <p className="studio-description">{agentDescriptions[agent.id]}</p>}
          <p className="studio-status" data-state={availabilityOf(agent)}>{businessSamples[agent.id] ? 'Sample data preview · read-only' : available ? 'Available for approved runs' : 'Planned capability'}</p>
          <div className="studio-card-actions">
            <a data-page className="agent-detail-link" href={'/agents/' + agent.id}
              aria-label={'View ' + agent.name}>View details</a>
            {available && <button className="agent-action" type="button"
              aria-label={'Try ' + (agent.name || agent.id)} onClick={() => tryAgent(agent)}>Try in workspace</button>}
          </div>
        </article>;
      })}
    </div>
  </>;
}

createRoot(document.getElementById('workspace-sidebar')).render(<Navigation />);
createRoot(document.getElementById('studio-root')).render(<Studio />);
createRoot(document.getElementById('erp-root')).render(<ErpAgent />);
createRoot(document.getElementById('builder-root')).render(<AppBuilder />);
createRoot(document.getElementById('factory-apps-root')).render(<FactoryApps />);
createRoot(document.getElementById('marketplace-root')).render(<Marketplace />);
createRoot(document.getElementById('agent-tower-root')).render(<AgentTower />);
createRoot(document.getElementById('agent-builder-root')).render(<AgentBuilder />);
createRoot(document.getElementById('dashboard-root')).render(<Dashboard />);
createRoot(document.getElementById('monitor-root')).render(<Monitor />);
createRoot(document.getElementById('tasks-root')).render(<Tasks />);
createRoot(document.getElementById('actions-root')).render(<AgentActions />);
createRoot(document.getElementById('ct-approvals-root')).render(<ControlTowerApprovals />);
createRoot(document.getElementById('bell-root')).render(<NotificationBell />);
createRoot(document.getElementById('plans-root')).render(<ModelPlans />);
createRoot(document.getElementById('mobile-root')).render(<MobileShell />);
createRoot(document.getElementById('agent-host-root')).render(<AgentHostBanner />);
createRoot(document.getElementById('account-banner-root')).render(<AccountBanner />);
createRoot(document.getElementById('billing-root')).render(<Billing />);
createRoot(document.getElementById('security-root')).render(<WorkspaceSettings />);
createRoot(document.getElementById('admin-root')).render(<OperatorAdmin />);
createRoot(document.getElementById('assistant-root')).render(<AssistantPanel />);
