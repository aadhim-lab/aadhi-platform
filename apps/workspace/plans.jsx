import React, {useState} from 'react';
import {PageHeader, api, useRoute, useTenantData, when} from './ui.jsx';

const ENGINE_TONE = {active: 'good', configured: 'info', available: 'info'};

/** AI models & plan: what powers the organization's agents and how to move to a bigger package. */
export function ModelPlans() {
  const path = useRoute();
  const overview = useTenantData('/ai-plan', {active: path === '/ai-hub'});
  const [choice, setChoice] = useState('');
  const [note, setNote] = useState('');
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

  async function request(event) {
    event.preventDefault();
    setBusy(true); setMessage('');
    try {
      await api(overview.tenant, '/ai-plan/requests', 'POST', {plan: choice, note});
      setMessage('Request sent. The Aadhi team will contact you to set up billing; you will get a notification when your agents switch over.');
      setChoice(''); setNote(''); overview.reload();
    } catch (e) { setMessage(e.message); }
    finally { setBusy(false); }
  }

  const usage = data?.usage;
  const pct = usage ? Math.min(100, Math.round(100 * usage.used / Math.max(1, usage.limit))) : 0;
  return <div className="ax-page">
    <PageHeader eyebrow="Automate" title="AI models & plan">
      Every organization starts free on the Aadhi open model, hosted by Aadhi. When you need faster, higher-quality
      results, Aadhi Pro switches App Builder, Application Factory and your agents to premium models such as Claude and GPT,
      billed through Aadhi so there are no keys to manage.
    </PageHeader>
    {overview.error && <p role="alert" className="ax-error">{overview.error}</p>}
    {data && <>
      <section className="ax-panel" aria-labelledby="plan-usage">
        <div className="ax-panel-head"><h2 id="plan-usage">Your plan: {data.plans.find(p => p.id === data.plan)?.name}</h2>
          <span className="at-status" data-tone="good">{data.plan === 'free' ? 'Free' : 'Active'}</span></div>
        <div className="ax-meter" role="meter" aria-valuemin={0} aria-valuemax={usage.limit} aria-valuenow={usage.used} aria-label="AI requests used today">
          <span style={{width: pct + '%'}} /></div>
        <p className="ax-note">{usage.used} of {usage.limit} AI assistant requests used today · resets at midnight UTC</p>
      </section>

      <section className="ax-panel" aria-labelledby="plan-modes">
        <div className="ax-panel-head"><h2 id="plan-modes">How Aadhi picks models</h2>
          <p>One choice for the whole organization: the assistant, agents, App Builder and the desktop app follow it. Aadhi picks the exact model for each request.</p></div>
        <div className="ai-modes" role="radiogroup" aria-label="Model choice">
          {data.modes.map(m => {
            const selected = data.settings.mode === m.id;
            const blocked = !m.included || (!data.settings.allow_cloud && m.cloud);
            return <button key={m.id} type="button" role="radio" aria-checked={selected} className="ai-mode" data-selected={selected}
              disabled={busy || !data.can_manage || blocked} onClick={() => saveSettings({mode: m.id})}>
              <span className="ai-mode-top"><strong>{m.name}</strong>
                {selected ? <span className="at-status" data-tone="good">Selected</span>
                  : !m.included ? <span className="at-status" data-tone="muted">With Pro</span>
                  : !m.ready ? <span className="at-status" data-tone="warn">Not set up</span> : null}</span>
              <small>{m.summary}</small>
            </button>;
          })}
        </div>
        {data.settings.effective_mode !== data.settings.mode && <p className="ax-note">Now using {data.modes.find(m => m.id === data.settings.effective_mode)?.name}: {data.settings.allow_cloud ? 'your plan does not include the model you picked.' : 'cloud models are turned off.'}</p>}
        <label className="ai-cloud">
          <input type="checkbox" checked={data.settings.allow_cloud} disabled={busy || !data.can_manage}
            onChange={e => saveSettings(e.target.checked ? {allow_cloud: true} : {allow_cloud: false, mode: ['claude', 'openai', 'deepseek'].includes(data.settings.mode) ? 'local' : data.settings.mode})} />
          <span><strong>Allow cloud model providers</strong>
            <small>When on, requests may be processed by Anthropic, OpenAI or DeepSeek under their business terms (no training on your data). Turn it off to keep every request on Aadhi's own servers.</small></span>
        </label>
        {!data.can_manage && <p className="ax-note">Only an owner or admin can change these settings.</p>}
      </section>

      <div className="ax-plan-grid">
        {data.plans.map(p => <article key={p.id} className="ax-plan-card" data-current={p.id === data.plan}>
          <div className="ax-plan-top"><h3>{p.name}</h3><strong>{p.price}</strong></div>
          <p className="ax-plan-engine">{p.engine}</p>
          <p>{p.summary}</p>
          <ul>{p.limits.map(l => <li key={l}>{l}</li>)}</ul>
          {p.id === data.plan ? <span className="ax-plan-current">Current plan</span>
            : p.id !== 'free' && data.can_manage && <button type="button" className={p.id === 'pro' ? 'ax-primary' : ''} onClick={() => setChoice(p.id)}>
              {p.id === 'pro' ? 'Upgrade to Pro' : 'Talk to us'}</button>}
        </article>)}
      </div>

      {choice && <form className="ax-panel" onSubmit={request} method="post" aria-labelledby="plan-request">
        <h2 id="plan-request">Request {data.plans.find(p => p.id === choice)?.name}</h2>
        <label>Anything we should know? (optional)
          <textarea rows="3" maxLength={1000} value={note} onChange={e => setNote(e.target.value)} placeholder="Expected number of users, apps per month, a preferred model…" /></label>
        <div className="ax-row"><button className="ax-primary" disabled={busy}>{busy ? 'Sending…' : 'Send request'}</button>
          <button type="button" onClick={() => setChoice('')}>Cancel</button></div>
      </form>}
      {message && <p className="ax-note" role="status">{message}</p>}

      <section className="ax-panel" aria-labelledby="plan-engines">
        <h2 id="plan-engines">Models behind your agents</h2>
        <ul className="ax-list">{data.engines.map(e => <li key={e.id} className="ax-history">
          <div><strong>{e.name}</strong><small>{e.detail} · {e.plans.map(p => data.plans.find(x => x.id === p)?.name.replace('Aadhi ', '')).join(', ')}</small></div>
          <span className="at-status" data-tone={ENGINE_TONE[e.status] || 'muted'}>{e.status === 'active' ? 'In use' : e.status === 'configured' ? 'Ready' : e.status === 'available' ? 'Available' : 'With Pro'}</span>
        </li>)}</ul>
        <p className="ax-note">Claude and ChatGPT do not offer free API access, so premium models come with Aadhi Pro. The free plan never sends your data to a third-party model provider.</p>
      </section>

      {data.requests.length > 0 && <section className="ax-panel" aria-labelledby="plan-history">
        <h2 id="plan-history">Plan requests</h2>
        <ul className="ax-list">{data.requests.map(r => <li key={r.id} className="ax-history"><div><strong>{data.plans.find(p => p.id === r.plan)?.name}</strong>
          <small>{when(r.created_at)}{r.note ? ' · ' + r.note : ''}</small></div><span className="at-status" data-tone="info">Requested</span></li>)}</ul>
      </section>}
    </>}
  </div>;
}
