import React, {useCallback, useEffect, useRef, useState} from 'react';

const session = () => window.aadhiSession;

const TEMPLATES = [
  ['Inventory & stock', 'Stock Room', 'An inventory app for a small manufacturer: items with SKU, category, unit, quantity on hand and reorder level; stock-in and stock-out movements with date and reference; low-stock alerts; supplier list; a dashboard with stock value and items to reorder.'],
  ['Clinic appointments', 'CareDesk', 'An appointment manager for a multi-doctor clinic: patients, doctors with specialities and working hours, booking and rescheduling appointments, a day view per doctor, appointment status (booked, checked in, completed, no-show), and a dashboard of today’s visits.'],
  ['School fees', 'FeeTrack', 'A fee collection app for a school: students by class and section, fee plans per class, recording payments with receipt numbers and payment mode, outstanding dues per student, reminders list, and a dashboard of collected versus pending fees by class.'],
  ['Field service jobs', 'FieldOps', 'A field service job tracker: customers and sites, jobs with priority, assigned technician, scheduled date and status (new, assigned, in progress, done), checklists per job, parts used, and a board view grouped by status.'],
  ['Sales CRM', 'DealFlow', 'A lightweight sales CRM: companies, contacts, deals with value, stage (lead, qualified, proposal, negotiation, won, lost) and expected close date, activities log, a kanban pipeline by stage, and a dashboard of pipeline value and win rate.'],
];

const STAGES = ['Designing the app blueprint', 'Designing screens, data and sample records', 'Packaging an immutable version'];

const slugify = text => text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'my-app';
const when = seconds => new Date(seconds * 1000).toLocaleString('en-IN', {dateStyle: 'medium', timeStyle: 'short'});

function Badge({tone, children}) {
  return <span className="erp-badge" data-tone={tone}>{children}</span>;
}

function Step({number, title, done, badge, children}) {
  return <li className="erp-step" data-done={Boolean(done)}>
    <div className="erp-step-head"><span className="erp-step-number">{number}</span><h2>{title}</h2>{badge}</div>
    {children}
  </li>;
}

export function AppBuilder() {
  const [ready, setReady] = useState(false);
  const [tenant, setTenant] = useState('');
  const [name, setName] = useState(TEMPLATES[0][1]);
  const [requirement, setRequirement] = useState(TEMPLATES[0][2]);
  const [plan, setPlan] = useState(null);
  const [versions, setVersions] = useState([]);
  const [current, setCurrent] = useState(null);
  const [checks, setChecks] = useState(null);
  const [preview, setPreview] = useState('');
  const [device, setDevice] = useState('desktop');
  const [change, setChange] = useState('');
  const [slug, setSlug] = useState(slugify(TEMPLATES[0][1]));
  const [sites, setSites] = useState([]);
  const [subdomain, setSubdomain] = useState(null);
  const [busy, setBusy] = useState('');
  const [stage, setStage] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState('');
  const [publishError, setPublishError] = useState('');
  const timer = useRef(0);
  const role = ready ? session()?.role() : '';
  const canManage = role === 'owner' || role === 'admin';
  const base = 'tenants/' + encodeURIComponent(tenant);

  useEffect(() => {
    const sync = () => {
      const signedIn = Boolean(session()?.signedIn());
      setReady(signedIn);
      setTenant(signedIn ? session().tenant() : '');
    };
    sync();
    document.addEventListener('aadhi-session', sync);
    document.addEventListener('aadhi-tenant', sync);
    fetch('/api/sites/config').then(r => r.json()).then(c => setSubdomain(c.subdomain)).catch(() => {});
    const onIdea = event => {
      const {name: ideaName, requirement: ideaText} = event.detail || {};
      if (!ideaName || !ideaText) return;
      setName(ideaName); setRequirement(ideaText); setSlug(slugify(ideaName)); setPlan(null); setError('');
    };
    document.addEventListener('aadhi-builder-idea', onIdea);
    return () => { document.removeEventListener('aadhi-session', sync); document.removeEventListener('aadhi-tenant', sync); document.removeEventListener('aadhi-builder-idea', onIdea); clearInterval(timer.current); };
  }, []);

  const loadSites = useCallback(async () => {
    if (!tenant) return;
    try { setSites(await session().api(base + '/sites')); } catch (e) { setError(e.message); }
  }, [tenant]);
  useEffect(() => { setPlan(null); setVersions([]); setCurrent(null); setChecks(null); setPreview(''); loadSites(); }, [loadSites]);

  const siteUrl = s => subdomain ? `https://${s}.${subdomain}/` : `${location.origin}/sites/${s}/`;
  const live = sites.find(s => s.slug === slug && s.status === 'live');

  function pickTemplate([, title, text]) {
    setName(title); setRequirement(text); setSlug(slugify(title)); setPlan(null);
  }

  async function createPlan(event) {
    event.preventDefault();
    setBusy('plan'); setError('');
    try {
      const description = `Build a web application named "${name.trim()}". ${requirement.trim()}`;
      const job = await session().api(base + '/jobs', 'POST', {description, source: 'builder'});
      const created = await session().api(`${base}/jobs/${job.id}/plans`, 'POST', {agent_id: '4'});
      setPlan({...created, description}); setVersions([]); setCurrent(null); setChecks(null); setPreview('');
      setSlug(slugify(name));
    } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function validate(artifactId) {
    const result = await session().api(`${base}/artifacts/${artifactId}/validations`, 'POST');
    setChecks(result);
    const signed = await session().api(`${base}/artifacts/${artifactId}/preview-token`, 'POST');
    setPreview(`/preview/${encodeURIComponent(tenant)}/${signed.token}/`);
    return result;
  }

  function progress() {
    setStage(0);
    clearInterval(timer.current);
    timer.current = setInterval(() => setStage(s => Math.min(s + 1, STAGES.length - 1)), 14000);
  }

  // Builds run in the background on the server; poll until the new version is ready.
  async function runBuild(body) {
    setElapsed(0);
    const started = await session().api(`${base}/plans/${plan.id}/builds`, 'POST', body);
    const deadline = Date.now() + 50 * 60 * 1000;
    while (Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 3000));
      const build = await session().api(`${base}/builds/${started.id}`);
      setElapsed(build.elapsed_seconds || 0);
      if (build.status === 'succeeded') return {id: build.artifact_id, digest: build.digest};
      if (build.status !== 'running') throw new Error(build.error || 'the build failed');
    }
    throw new Error('the build is taking too long');
  }

  async function approveAndBuild() {
    setBusy('build'); setError('');
    try {
      if (plan.status !== 'approved') {
        await session().api(`${base}/plans/${plan.id}/review`, 'POST', {decision: 'approved'});
        setPlan(p => ({...p, status: 'approved'}));
      }
      progress();
      const artifact = await runBuild({});
      const version = {id: artifact.id, digest: artifact.digest, label: 'Version 1', note: 'Initial build'};
      setVersions([version]); setCurrent(version);
      await validate(artifact.id);
    } catch (e) { setError('The build did not finish: ' + e.message + '. You can retry.'); }
    finally { clearInterval(timer.current); setBusy(''); }
  }

  async function refine(event) {
    event.preventDefault();
    if (!change.trim()) return;
    setBusy('refine'); setError('');
    try {
      progress();
      const artifact = await runBuild({base_id: current.id, change_request: change.trim()});
      const version = {id: artifact.id, digest: artifact.digest, label: 'Version ' + (versions.length + 1), note: change.trim()};
      setVersions(v => [...v, version]); setCurrent(version); setChange('');
      await validate(artifact.id);
    } catch (e) { setError('The change was not applied: ' + e.message); }
    finally { clearInterval(timer.current); setBusy(''); }
  }

  async function openVersion(version) {
    setCurrent(version); setBusy('version');
    try { await validate(version.id); } catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  async function publish() {
    setBusy('publish'); setPublishError('');
    try {
      await session().api(base + '/sites', 'POST', {artifact_id: current.id, slug});
      await loadSites();
    } catch (e) { setPublishError(e.message === 'Request conflicts with current state or limits' ? 'That address is already taken. Choose another.' : e.message); }
    finally { setBusy(''); }
  }

  async function unpublish(site) {
    if (!confirm(`Take ${site.slug} offline?`)) return;
    setBusy('unpublish');
    try { await session().api(`${base}/sites/${site.slug}`, 'DELETE'); await loadSites(); }
    catch (e) { setError(e.message); } finally { setBusy(''); }
  }

  if (!ready) return <div className="erp-hero"><div><h1>App Builder</h1><p>Sign in to build and publish applications.</p><a className="cta" data-page href="/workspace">Sign in</a></div></div>;

  const passed = checks?.status === 'static_passed';
  return <div className="erp builder">
    <div className="erp-hero builder-hero">
      <div>
        <p className="erp-eyebrow">Agent · Application development</p>
        <h1>App Builder</h1>
        <p>Describe the application you need. The agent designs it, writes the code, checks it, and shows you a working preview. Ask for changes in plain language, then publish it to a live address in one click.</p>
      </div>
      <ul className="erp-trust">
        <li><Badge tone="info">Approval gate</Badge>An owner or admin approves each build</li>
        <li><Badge tone="good">Versioned</Badge>Every change is a new immutable version</li>
        <li><Badge tone="good">Sandboxed</Badge>Published apps run isolated from your workspace</li>
      </ul>
    </div>
    {error && <p role="alert" className="erp-error">{error}</p>}

    <ol className="erp-steps">
      <Step number="1" title="Describe the app" done={Boolean(plan)}>
        <div className="erp-chips" role="group" aria-label="Start from an example">
          {TEMPLATES.map(t => <button type="button" key={t[0]} aria-pressed={name === t[1]} onClick={() => pickTemplate(t)}>{t[0]}</button>)}
        </div>
        <form className="erp-ask" onSubmit={createPlan}>
          <label>App name<input required maxLength={60} value={name} onChange={e => setName(e.target.value)} /></label>
          <label htmlFor="builder-requirement">What should it do?</label>
          <textarea id="builder-requirement" rows={5} required maxLength={4000} value={requirement} onChange={e => setRequirement(e.target.value)} />
          <button type="submit" className="erp-primary" disabled={busy === 'plan'}>{busy === 'plan' ? 'Preparing…' : 'Prepare build plan'}</button>
        </form>
      </Step>

      {plan && <Step number="2" title="Approve and build" done={Boolean(current)}
        badge={<Badge tone={plan.status === 'approved' ? 'good' : 'warn'}>{plan.status === 'approved' ? 'Approved' : 'Awaiting approval'}</Badge>}>
        <div className="erp-plan">
          <ol className="erp-checks">
            <li><strong>Blueprint</strong><span>Name, summary and the features the app must have.</span></li>
            <li><strong>Source code</strong><span>Responsive HTML, CSS and JavaScript with sample data saved in the browser.</span></li>
            <li><strong>Checks</strong><span>Document structure, missing files and remote resources.</span></li>
            <li><strong>Preview</strong><span>Run the app in an isolated frame before anyone else sees it.</span></li>
          </ol>
          <dl className="erp-plan-facts">
            <div><dt>App</dt><dd>{name}</dd></div>
            <div><dt>Agent</dt><dd>Solution architecture (catalogue #4)</dd></div>
            <div><dt>Access</dt><dd>Writes a new source version only. Nothing is published until you choose to.</dd></div>
          </dl>
        </div>
        {!current && (canManage ? <div className="erp-row">
          <button type="button" className="erp-primary" onClick={approveAndBuild} disabled={Boolean(busy)}>{busy === 'build' ? 'Building…' : plan.status === 'approved' ? 'Retry build' : 'Approve and build'}</button>
        </div> : <p className="erp-muted">An owner or admin needs to approve this build.</p>)}
        {(busy === 'build' || busy === 'refine') && <ol className="builder-stages" aria-live="polite">
          {STAGES.map((s, i) => <li key={s} data-state={i < stage ? 'done' : i === stage ? 'active' : 'waiting'}>{i === stage && <span className="erp-spinner" aria-hidden="true" />}{s}</li>)}
          {elapsed >= 30 && <li className="builder-elapsed" data-state="note">Working for {Math.floor(elapsed / 60)}m {String(elapsed % 60).padStart(2, '0')}s. Larger apps can take a few minutes; you can leave this page open.</li>}
        </ol>}
      </Step>}

      {current && <Step number="3" title="Preview and refine" done={passed}
        badge={checks && <Badge tone={passed ? 'good' : 'bad'}>{passed ? 'Checks passed' : `${checks.issues?.length || 0} issues found`}</Badge>}>
        {checks && !passed && <ul className="erp-issues builder-issues">{checks.issues.map((i, n) => <li key={n}><code>{i.file}</code> {i.message}</li>)}</ul>}
        <div className="builder-toolbar">
          <div className="studio-view-switch" role="group" aria-label="Preview size">
            {['desktop', 'tablet', 'mobile'].map(d => <button key={d} type="button" aria-pressed={device === d} onClick={() => setDevice(d)}>{d[0].toUpperCase() + d.slice(1)}</button>)}
          </div>
          {preview && <a href={preview} target="_blank" rel="noopener">Open preview in a new tab</a>}
        </div>
        <div className="builder-frame" data-device={device}>
          {preview ? <iframe title={`Preview of ${name}`} src={preview} sandbox="allow-scripts allow-forms allow-modals allow-popups" /> : <p role="status">Preparing preview…</p>}
        </div>
        <div className="builder-versions" role="group" aria-label="Versions">
          {versions.map(v => <button key={v.id} type="button" aria-pressed={current.id === v.id} onClick={() => openVersion(v)} title={v.note}>{v.label}</button>)}
        </div>
        {canManage && <form className="erp-ask" onSubmit={refine}>
          <label htmlFor="builder-change">Ask for a change</label>
          <textarea id="builder-change" rows={2} maxLength={2000} value={change} onChange={e => setChange(e.target.value)} placeholder="e.g. Add a CSV export on the items table and make the header dark blue" />
          <button type="submit" className="erp-primary" disabled={Boolean(busy) || !change.trim()}>{busy === 'refine' ? 'Applying…' : 'Apply change'}</button>
        </form>}
      </Step>}

      {current && <Step number="4" title="Publish" done={Boolean(live && live.artifact_id === current.id)}>
        {canManage ? <>
          <div className="builder-publish">
            <label>Address
              <span className="builder-address">{subdomain ? <><input value={slug} onChange={e => setSlug(slugify(e.target.value))} /><span>.{subdomain}</span></> : <><span>{location.host}/sites/</span><input value={slug} onChange={e => setSlug(slugify(e.target.value))} /></>}</span>
            </label>
            <button type="button" className="erp-primary" disabled={!passed || Boolean(busy)} onClick={publish}>{busy === 'publish' ? 'Publishing…' : live ? (live.artifact_id === current.id ? 'Republish' : 'Publish this version') : 'Publish'}</button>
          </div>
          {publishError && <p role="alert" className="erp-error">{publishError}</p>}
          {!passed && <p className="erp-muted">Publishing is available once the checks pass.</p>}
        </> : <p className="erp-muted">An owner or admin publishes apps.</p>}
        {live && <div className="builder-live">
          <Badge tone="good">Live</Badge>
          <a href={siteUrl(live.slug)} target="_blank" rel="noopener">{siteUrl(live.slug)}</a>
          <button type="button" onClick={() => navigator.clipboard?.writeText(siteUrl(live.slug))}>Copy link</button>
        </div>}
        <p className="erp-muted">Test and share your app on its free address. Every change you publish replaces the live version, and earlier versions stay in history. Want it on your own domain, such as app.yourcompany.com? <a href="https://aadhi.io/#demo" target="_blank" rel="noopener">Contact us</a> and we set it up for you.</p>
      </Step>}
    </ol>

    {sites.length > 0 && <section className="erp-history" aria-labelledby="builder-sites-title">
      <h2 id="builder-sites-title">Published apps</h2>
      <div className="erp-table-scroll">
        <table className="erp-table">
          <thead><tr><th scope="col">App</th><th scope="col">Address</th><th scope="col">Status</th><th scope="col">Last release</th><th scope="col">Releases</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
          <tbody>{sites.map(s => <tr key={s.slug}>
            <td>{s.title}</td>
            <td>{s.status === 'live' ? <a href={siteUrl(s.slug)} target="_blank" rel="noopener">{siteUrl(s.slug).replace(/^https?:\/\//, '')}</a> : s.slug}</td>
            <td><Badge tone={s.status === 'live' ? 'good' : 'info'}>{s.status === 'live' ? 'Live' : 'Offline'}</Badge></td>
            <td>{when(s.published_at)} by {s.published_by}</td>
            <td>{s.releases.length}</td>
            <td>{canManage && s.status === 'live' && <button type="button" onClick={() => unpublish(s)} disabled={Boolean(busy)}>Take offline</button>}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </section>}
  </div>;
}
