import React, {useState} from 'react';
import {PageHeader, api, useRoute, useTenantData, when} from './ui.jsx';

const ENGINE_TONE = {active: 'good', configured: 'info', available: 'info'};

/** AI models & plan: what powers the organization's agents and how to move to a bigger package. */
export function ModelPlans() {
  const path = useRoute();
  const overview = useTenantData('/ai-plan', {active: path === '/ai-hub'});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const data = overview.data;
  if (!overview.ready) return null;

  async function saveSettings(change) {
    setBusy(true); setMessage('');
    try { await api(overview.tenant, '/ai-plan/settings', 'PUT', change); overview.reload(); setMessage('Saved. New requests from the assistant, agents and App Builder use this choice.'); }
    catch (e) { setMessage(e.message); }
    finally { setBusy(false); }
  }

  const usage = data?.usage;
  const pct = usage ? Math.min(100, Math.round(100 * usage.used / Math.max(1, usage.limit))) : 0;
  return <div className="ax-page">
    <PageHeader title="AI models">
      Choose the AI that answers your questions and runs your agents. Not sure? Keep Auto; it picks a good one for each job.
    </PageHeader>
    {overview.error && <p role="alert" className="ax-error">{overview.error}</p>}
    {data && <>
      <section className="ax-panel" aria-labelledby="plan-usage">
        <div className="ax-panel-head"><h2 id="plan-usage">AI package: {data.plans.find(p => p.id === data.plan)?.name}</h2>
          <span className="at-status" data-tone="good">{data.plan === 'free' ? 'Free' : 'Active'}</span></div>
        <div className="ax-meter" role="meter" aria-valuemin={0} aria-valuemax={usage.limit} aria-valuenow={usage.used} aria-label="AI requests used today">
          <span style={{width: pct + '%'}} /></div>
        <p className="ax-note">{usage.used} of {usage.limit} AI assistant requests used today · starts again at 5:30 am India time · <a href="/billing" data-page>See plans and prices</a></p>
      </section>

      <section className="ax-panel" aria-labelledby="plan-modes">
        <div className="ax-panel-head"><h2 id="plan-modes">Which AI should Aadhi use?</h2>
          <p>Your choice applies to everyone in your organization: the assistant, agents, App Builder and the desktop app.</p></div>
        <div className="ai-modes" role="radiogroup" aria-label="Model choice">
          {data.modes.map(m => {
            const selected = data.settings.mode === m.id;
            const blocked = !m.included || (!data.settings.allow_cloud && m.cloud);
            return <button key={m.id} type="button" role="radio" aria-checked={selected} className="ai-mode" data-selected={selected}
              disabled={busy || !data.can_manage || blocked} onClick={() => saveSettings({mode: m.id})}>
              <span className="ai-mode-top"><strong>{m.name}</strong>
                {selected ? <span className="at-status" data-tone="good">Selected</span>
                  : !m.included ? <span className="at-status" data-tone="muted">Paid plan</span>
                  : !m.ready ? <span className="at-status" data-tone="warn">Not set up</span> : null}</span>
              <small>{m.summary}</small>
            </button>;
          })}
        </div>
        {data.settings.effective_mode !== data.settings.mode && <p className="ax-note">Now using {data.modes.find(m => m.id === data.settings.effective_mode)?.name}: {data.settings.allow_cloud ? 'your plan does not include the model you picked.' : 'cloud models are turned off.'}</p>}
        <label className="ai-cloud">
          <input type="checkbox" checked={data.settings.allow_cloud} disabled={busy || !data.can_manage}
            onChange={e => saveSettings(e.target.checked ? {allow_cloud: true} : {allow_cloud: false, mode: ['claude', 'openai', 'deepseek'].includes(data.settings.mode) ? 'local' : data.settings.mode})} />
          <span><strong>Allow outside AI providers</strong>
            <small>When on, what you write and the information a request needs can go to DeepSeek, OpenAI or Anthropic, under their own terms. Most requests go to DeepSeek. Turn it off to keep the AI on Aadhi's own servers; it is much slower then.</small></span>
        </label>
        {message && <p className="ax-note" role="status">{message}</p>}
        {data.modes.some(m => !m.included) && <p className="ax-note">Always using one provider, such as Claude or GPT, comes with a paid plan. Auto can already use them. <a href="/billing" data-page>See plans and prices</a></p>}
        {!data.can_manage && <p className="ax-note">Only an owner or admin can change these settings.</p>}
      </section>

      <section className="ax-panel" aria-labelledby="plan-engines">
        <h2 id="plan-engines">Models behind your agents</h2>
        <ul className="ax-list">{data.engines.map(e => <li key={e.id} className="ax-history">
          <div><strong>{e.name}</strong><small>{e.detail} · {e.plans.map(p => data.plans.find(x => x.id === p)?.name.replace('Aadhi ', '')).join(', ')}</small></div>
          <span className="at-status" data-tone={ENGINE_TONE[e.status] || 'muted'}>{e.status === 'active' ? 'In use' : e.status === 'configured' ? 'Ready' : e.status === 'available' ? 'Available' : 'Paid plan'}</span>
        </li>)}</ul>
        <p className="ax-note">On every plan, Auto and Aadhi Universe can use any model that is ready here. A paid plan lets you fix one of them for all requests.</p>
      </section>

      {data.requests.length > 0 && <section className="ax-panel" aria-labelledby="plan-history">
        <h2 id="plan-history">Plan requests</h2>
        <ul className="ax-list">{data.requests.map(r => <li key={r.id} className="ax-history"><div><strong>{data.plans.find(p => p.id === r.plan)?.name}</strong>
          <small>{when(r.created_at)}{r.note ? ' · ' + r.note : ''}</small></div><span className="at-status" data-tone="info">Requested</span></li>)}</ul>
      </section>}
    </>}
  </div>;
}
