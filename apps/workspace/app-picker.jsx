import React, {useState} from 'react';

// Which of the organization's connected systems an agent works in. Mailboxes, payment accounts
// and chat channels are connections too, but not applications to work in.
const NOT_APPS = ['smtp_email', 'rest_resend', 'rest_brevo', 'rest_sendgrid', 'rest_microsoft_graph', 'rest_razorpayx', 'rest_slack', 'rest_whatsapp'];
export const APP_TEMPLATES = ['custom', 'email_report', 'support_triage'];
export const appsOf = connectors => (connectors || []).filter(c => c.status === 'active' && !NOT_APPS.includes(c.template));
const kindOf = c => c.template === 'webapp_forms' ? 'web app, no API' : c.template.startsWith('mcp_') ? 'MCP' : c.template === 'sample_erp' ? 'sample data' : 'API';

/** The connected application a request names, to preselect it. */
export function suggestApp(text, connectors) {
  const wordsOf = value => (value || '').toLowerCase().match(/[a-z0-9]+/g) || [];
  const spoken = ` ${wordsOf(text).join(' ')} `;
  const words = new Set(wordsOf(text));
  const exact = appsOf(connectors).find(c => { const name = wordsOf(c.name).join(' '); return name.length >= 3 && spoken.includes(` ${name} `); });
  if (exact) return exact.id;
  const generic = ['management', 'solution', 'system', 'application', 'company', 'sample'];
  return appsOf(connectors).find(c => {
    const tokens = (c.name.toLowerCase().match(/[a-z0-9]+/g) || []).filter(w => w.length >= 4 && !generic.includes(w));
    return tokens.length > 0 && tokens.every(w => words.has(w));
  })?.id || '';
}

export function AppSelect({connectors, value, onChange, none = 'No connected application', disabled}) {
  return <select value={value} disabled={disabled} onChange={e => onChange(e.target.value)}>
    <option value="">{none}</option>
    {appsOf(connectors).map(c => <option key={c.id} value={c.id}>{c.name} ({kindOf(c)})</option>)}
  </select>;
}

/** Shown while designing: choose the application before the agent is deployed. */
export function ChooseApp({connectors, value, onChange}) {
  const any = appsOf(connectors).length > 0;
  return <section className="agb-connections" aria-labelledby="agb-app-title">
    <h3 id="agb-app-title">Which application should it work in?</h3>
    {any ? <label className="agb-app-label">Connected application<AppSelect connectors={connectors} value={value} onChange={onChange} /></label>
      : !connectors ? <p>Loading your applications…</p>
      : <p>No application is connected yet. Any web application you sign in to works, even without an API or MCP.</p>}
    <p className="erp-muted">{any ? 'Not in the list? ' : ''}<a data-page href="/integrations?connect=webapp_forms">Connect a web app (no API needed)</a> or <a data-page href="/integrations">see other ways to connect</a>.</p>
  </section>;
}

/** Shown on a deployed agent: change its application and who gets the result by email. */
export function AppSettings({agent, connectors, busy, canManage, onSave}) {
  const settings = agent.blueprint?.settings || {};
  const suggested = settings.app === undefined ? suggestApp(agent.purpose, connectors) : '';
  const [app, setApp] = useState(settings.app?.connector_id || suggested);
  const [emails, setEmails] = useState((settings.report_to || []).join(', '));
  const reports = agent.template === 'custom';
  const known = appsOf(connectors);
  const missing = settings.app?.connector_id && !known.some(c => c.id === settings.app.connector_id);
  function submit(event) {
    event.preventDefault();
    const change = {app: {connector_id: app || null}};
    if (reports) change.report_to = emails.split(/[,;\s]+/).filter(Boolean);
    onSave(change);
  }
  return <section className="agb-connections" aria-labelledby="agb-app-settings">
    <h3 id="agb-app-settings">Your application</h3>
    <p className="erp-muted">{missing ? `${settings.app.connector} is no longer connected. Choose another application, or connect it again.`
      : settings.app?.connector_id ? `This agent works in ${settings.app.connector}. It reads; it never changes records by itself.`
      : 'Choose the application this agent should read each time it runs.'}</p>
    {canManage && <form className="agb-own-form" onSubmit={submit}>
      <label>Connected application<AppSelect connectors={connectors} value={known.some(c => c.id === app) ? app : ''} onChange={setApp} disabled={!known.length} /></label>
      {reports && <label>Email each result to (optional)<input value={emails} onChange={e => setEmails(e.target.value)} placeholder="you@company.com" maxLength={600} /></label>}
      <div className="erp-row"><button type="submit" className="erp-primary" disabled={Boolean(busy)}>{busy === 'app' ? 'Saving…' : 'Save'}</button>
        <a data-page href="/integrations?connect=webapp_forms">Connect a web app (no API needed)</a></div>
      {reports && <p className="erp-muted">The email goes out after every run, and also says so when a run was interrupted.</p>}
    </form>}
  </section>;
}
