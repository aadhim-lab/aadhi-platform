import React from 'react';
import {ApprovalsInbox} from './approvals.jsx';
import {Empty, PageHeader, Status, StepTrack, Tile, useRoute, useSession, useTenantData, when} from './ui.jsx';

const HEALTH_TONE = {attention: 'bad', needs_approval: 'warn', active: 'info', ready: 'good', paused: 'muted', planned: 'muted'};
const HEALTH_TEXT = {attention: 'Needs attention', needs_approval: 'Awaiting approval', active: 'Running', ready: 'Ready', paused: 'Paused', planned: 'Planned'};

export function Dashboard() {
  const path = useRoute();
  const active = path === '/app';
  const {ready} = useSession();
  const activity = useTenantData('/activity', {active, every: active ? 10000 : 0});
  const tower = useTenantData('/agent-tower', {active});
  const connections = useTenantData('/connectors', {active});
  const installs = useTenantData('/marketplace/installs', {active});
  const approvals = useTenantData('/approvals', {active, every: active ? 15000 : 0});
  if (!ready) return null;
  const counts = activity.data?.counts || {};
  const items = activity.data?.items || [];
  const waiting = approvals.data?.items.length || 0;
  const agents = (tower.data?.agents || []).filter(a => a.package?.installed || a.built || a.runs.succeeded + a.runs.failed + a.runs.running + a.runs.queued > 0 || a.awaiting_approval);
  const connected = (connections.data || []).filter(c => c.status === 'active');
  const steps = [
    ['Install an agent', 'Pick the ERP Agent, App Builder or others from the Marketplace.', (installs.data || []).length > 0, '/marketplace'],
    ['Connect your system', 'Link your ERP, CRM or any web application, with or without an API.', connected.length > 0, '/actions'],
    ['Give an agent work', 'Describe the task. The agent prepares it for your review.', items.length > 0, '/actions'],
    ['Approve and track', 'Approve in Control Tower and watch it run in Execution Monitoring.', items.some(i => i.status === 'succeeded'), '/control-tower'],
  ];
  const done = steps.filter(s => s[2]).length;

  return <div className="ax-page">
    <PageHeader eyebrow="Dashboard" title="Your agents at a glance" actions={<>
      <a className="ax-primary ax-button" href="/actions" data-page>Give an agent work</a>
      <a className="ax-button" href="/marketplace" data-page>Add agents</a></>}>
      What is running, what needs your approval, and what your agents finished.
    </PageHeader>
    {done < steps.length && <section className="ax-panel ax-start" aria-labelledby="start-title">
      <div className="ax-panel-head ax-row"><h2 id="start-title">Get started</h2><span className="erp-muted">{done} of {steps.length} done</span></div>
      <ol className="ax-start-steps">{steps.map(([title, text, ok, href], i) => <li key={title} data-done={ok}>
        <span className="ax-start-num" aria-hidden="true">{ok ? '✓' : i + 1}</span>
        <span><strong>{title}</strong><small>{text}</small></span>
        {!ok && <a href={href} data-page className="ax-link">Start</a>}
      </li>)}</ol>
    </section>}
    <div className="at-tiles">
      <Tile label="Waiting for your approval" value={waiting} tone={waiting ? 'warn' : ''} href="/control-tower" hint="From every agent" />
      <Tile label="Running now" value={(counts.running || 0) + (counts.queued || 0)} tone={(counts.running || counts.queued) ? 'info' : ''} href="/runs" />
      <Tile label="Completed" value={counts.succeeded || 0} tone="good" href="/runs" />
      <Tile label="Failed" value={counts.failed || 0} tone={counts.failed ? 'bad' : ''} href="/runs" />
      <Tile label="Connected systems" value={connected.length} href="/integrations" hint={connected.slice(0, 2).map(c => c.name).join(', ') || 'None yet'} />
    </div>
    <div className="ax-columns">
      <section className="ax-panel" aria-labelledby="dash-approvals">
        <div className="ax-panel-head ax-row"><h2 id="dash-approvals">Needs your approval</h2><a href="/control-tower" data-page className="ax-link">Control Tower</a></div>
        <ApprovalsInbox limit={4} compact active={active} onChange={activity.reload} />
      </section>
      <section className="ax-panel" aria-labelledby="dash-activity">
        <div className="ax-panel-head ax-row"><h2 id="dash-activity">Recent activity</h2><a href="/runs" data-page className="ax-link">Execution Monitoring</a></div>
        {!items.length ? <Empty title="No runs yet">Give an agent work and its progress shows here.</Empty> :
          <ul className="ax-list">{items.slice(0, 6).map(i => <li key={i.kind + i.id} className="ax-activity">
            <span><span className="ax-kind">{i.agent}</span><strong>{i.title}</strong><small>{when(i.started_at)}</small></span>
            <StepTrack steps={i.steps.slice(0, 8)} /><Status value={i.status} />
          </li>)}</ul>}
      </section>
    </div>
    <section className="ax-panel" aria-labelledby="dash-agents">
      <div className="ax-panel-head ax-row"><h2 id="dash-agents">Your agents</h2><a href="/agent-tower" data-page className="ax-link">Agent Tower</a></div>
      {!agents.length ? <Empty title="No agents in use yet" action={<a className="ax-link" href="/marketplace" data-page>Open the Marketplace</a>}>Install an agent to see it here.</Empty> :
        <div className="ax-agent-grid">{agents.slice(0, 9).map(a => <a key={a.id} className="ax-agent-card" href={a.package?.route || '/agent-tower'} data-page>
          <span className="at-status" data-tone={HEALTH_TONE[a.health]}>{HEALTH_TEXT[a.health]}</span>
          <strong>{a.name}</strong><small>{a.category}</small>
          <span className="ax-agent-stats"><span>✓ {a.runs.succeeded}</span><span>▶ {a.runs.running + a.runs.queued}</span><span>✕ {a.runs.failed}</span>{a.awaiting_approval > 0 && <span>⏳ {a.awaiting_approval}</span>}</span>
        </a>)}</div>}
    </section>
  </div>;
}
