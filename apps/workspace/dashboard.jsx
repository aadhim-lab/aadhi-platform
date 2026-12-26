import React from 'react';
import {ApprovalsInbox} from './approvals.jsx';
import {GoalCard, NewGoal} from './orchestration.jsx';
import {Empty, Status, StepTrack, Tile, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';

const HEALTH_TONE = {attention: 'bad', needs_approval: 'warn', active: 'info', ready: 'good', paused: 'muted', planned: 'muted'};
const HEALTH_TEXT = {attention: 'Needs attention', needs_approval: 'Needs approval', active: 'Running', ready: 'Ready', paused: 'Paused', planned: 'Coming later'};

export function Dashboard() {
  const path = useRoute();
  const active = path === '/app';
  const {ready, tenant} = useSession();
  const activity = useTenantData('/activity', {active, every: active ? 10000 : 0});
  const tower = useTenantData('/agent-tower', {active});
  const connections = useTenantData('/connectors', {active});
  const approvals = useTenantData('/approvals', {active, every: active ? 15000 : 0});
  const work = useTenantData('/orchestration', {active, every: active ? 10000 : 0});
  if (!ready) return null;
  const goals = work.data?.missions || [];
  const counts = activity.data?.counts || {};
  const items = activity.data?.items || [];
  const waiting = approvals.data?.items.length || 0;
  const agents = (tower.data?.agents || []).filter(a => a.package?.installed || a.built || a.runs.succeeded + a.runs.failed + a.runs.running + a.runs.queued > 0 || a.awaiting_approval);
  const connected = (connections.data || []).filter(c => c.status === 'active');
  const steps = [
    ['Say what you need', 'Write it above in your own words and press Start. It works without any setup.', goals.length + items.length > 0, '/orchestration'],
    ['See the result', 'It is here when it is ready. Agents wait for your yes before they change anything.', goals.some(g => ['done', 'scheduled'].includes(g.status)) || items.some(i => i.status === 'succeeded'), '/orchestration'],
    ['Connect your own system', 'So that agents can work with your customers, invoices or stock. You can do this later.', connected.length > 0, '/integrations'],
  ];
  const done = steps.filter(s => s[2]).length;
  // Until everything has loaded, zeros and "nothing yet" would be wrong, so show that it is loading.
  const loaded = Boolean(activity.data && connections.data && (work.data || work.error));
  const count = value => activity.data ? value : '…';

  return <div className="ax-page">
    {active && <NewGoal tenant={tenant} heading="h1" onCreated={goal => window.aadhiNavigate('/orchestration?goal=' + goal.id)} onBuild={() => window.aadhiNavigate('/orchestration?build=1')} />}
    {goals.length > 0 && <section className="ax-panel" aria-labelledby="goals-title">
      <div className="ax-panel-head ax-row"><h2 id="goals-title">What you asked for</h2><a href="/orchestration" data-page className="ax-link">See all</a></div>
      <ul className="st-cards">{goals.slice(0, 3).map(g => <GoalCard key={g.id} m={g} onOpen={() => window.aadhiNavigate('/orchestration?goal=' + g.id)} />)}</ul>
    </section>}
    {loaded && done < steps.length && <section className="ax-panel" aria-labelledby="start-title">
      <div className="ax-panel-head ax-row"><h2 id="start-title">Get started</h2><span className="erp-muted">{done} of {steps.length} done</span></div>
      <ol className="ax-start-steps">{steps.map(([title, text, ok, href], i) => <li key={title} data-done={ok}>
        <span className="ax-start-num" aria-hidden="true">{ok ? '✓' : i + 1}</span>
        <span><strong>{title}</strong><small>{text}</small></span>
        {!ok && <a href={href} data-page className="ax-link">Start</a>}
      </li>)}</ol>
      <p className="erp-muted">Only want to look first? <a href="/demo-agents" data-page>Try a demo agent on real public data</a>. It needs no setup. Or read <a href="/guide" data-page>the short guide</a>.</p>
    </section>}
    {/* A new organization sees only the first steps; numbers and lists appear with the first work. */}
    {!(loaded && approvals.data && !items.length && !waiting) && <>
    <div className="at-tiles">
      <Tile label="Waiting for your approval" value={approvals.data ? waiting : '…'} tone={waiting ? 'warn' : ''} href="/control-tower" hint="From every agent" />
      <Tile label="Running now" value={count((counts.running || 0) + (counts.queued || 0))} tone={(counts.running || counts.queued) ? 'info' : ''} href="/runs" />
      <Tile label="Finished" value={count(counts.succeeded || 0)} tone="good" href="/runs" />
      <Tile label="Failed" value={count(counts.failed || 0)} tone={counts.failed ? 'bad' : ''} href="/runs" />
      <Tile label="Connected systems" value={connections.data ? connected.length : '…'} href="/integrations" hint={connected.slice(0, 2).map(c => c.name).join(', ') || (connections.data ? 'None yet' : 'Loading')} />
    </div>
    <div className="ax-columns">
      <section className="ax-panel" aria-labelledby="dash-approvals">
        <div className="ax-panel-head ax-row"><h2 id="dash-approvals">Needs your approval</h2><a href="/control-tower" data-page className="ax-link">All approvals</a></div>
        <ApprovalsInbox limit={4} compact active={active} onChange={activity.reload} />
      </section>
      <section className="ax-panel" aria-labelledby="dash-activity">
        <div className="ax-panel-head ax-row"><h2 id="dash-activity">Recent activity</h2><a href="/runs" data-page className="ax-link">All activity</a></div>
        {!activity.data ? <p className={activity.error ? 'erp-error' : 'erp-muted'}>{activity.error || 'Loading activity…'}</p> : !items.length ? <Empty title="Nothing has run yet" action={<a className="ax-link" href="/actions" data-page>Give an agent work</a>}>Give an agent work and its progress shows here.</Empty> :
          <ul className="ax-list">{items.slice(0, 6).map(i => <li key={i.kind + i.id} className="ax-activity">
            <span><span className="ax-kind">{i.agent}</span><strong>{workTitle(i.title, i.agent)}</strong><small>{when(i.started_at)}</small></span>
            <StepTrack steps={i.steps.slice(0, 8)} /><Status value={i.status} />
          </li>)}</ul>}
      </section>
    </div>
    <section className="ax-panel" aria-labelledby="dash-agents">
      <div className="ax-panel-head ax-row"><h2 id="dash-agents">Your agents</h2><a href="/agent-tower" data-page className="ax-link">Agent Tower</a></div>
      {!tower.data ? <p className={tower.error ? 'erp-error' : 'erp-muted'}>{tower.error || 'Loading agents…'}</p> : !agents.length ? <Empty title="No agents in use yet" action={<a className="ax-link" href="/marketplace" data-page>Open the Marketplace</a>}>Agents appear here once you give them work or add them from the Marketplace.</Empty> :
        <div className="ax-agent-grid">{agents.slice(0, 9).map(a => <a key={a.id} className="ax-agent-card" href={a.package?.route || '/agent-tower'} data-page>
          <span className="at-status" data-tone={HEALTH_TONE[a.health]}>{HEALTH_TEXT[a.health]}</span>
          <strong>{a.name}</strong><small>{a.category}</small>
          <span className="ax-agent-stats"><span>✓ {a.runs.succeeded}</span><span>▶ {a.runs.running + a.runs.queued}</span><span>✕ {a.runs.failed}</span>{a.awaiting_approval > 0 && <span>⏳ {a.awaiting_approval}</span>}</span>
        </a>)}</div>}
    </section>
    </>}
  </div>;
}
