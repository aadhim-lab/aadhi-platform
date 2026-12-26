import React, {useCallback, useEffect, useRef, useState} from 'react';

/** Keeps one broken screen from leaving a blank page: says what happened and offers a way on. */
export class ErrorBoundary extends React.Component {
  constructor(props) { super(props); this.state = {failed: false}; }
  static getDerivedStateFromError() { return {failed: true}; }
  render() {
    if (!this.state.failed) return this.props.children;
    if (this.props.quiet) return null;
    return <div className="ax-page"><div className="ax-empty" role="alert"><strong>This page could not be shown</strong>
      <p>Your work is safe. Reload the page; if it happens again, contact support and tell us which page it was.</p>
      <button type="button" className="ax-primary" onClick={() => location.reload()}>Reload the page</button></div></div>;
  }
}

const MODEL_NAMES = {auto: 'Auto (recommended)', aadhi: 'Aadhi Universe', local: 'Private (Aadhi servers only)'};
export const modelName = id => MODEL_NAMES[id] || id;

/** A short, readable title for work: without the results of earlier steps that came with it, and without pasted data (JSON). */
export function workTitle(text, agent, size = 160) {
  const value = String(text || '').split(/\n\s*Details found by earlier steps:/)[0].trim();
  if (!/^[[{]/.test(value)) return value.length > size ? value.slice(0, size - 1).trimEnd() + '…' : value;
  return (agent ? agent + ': ' : '') + 'pasted data';
}

export const session = () => window.aadhiSession;

export function useSession() {
  const [state, setState] = useState({ready: false, tenant: '', role: ''});
  useEffect(() => {
    const sync = () => {
      const signedIn = Boolean(session()?.signedIn());
      setState({ready: signedIn, tenant: signedIn ? session().tenant() : '', role: signedIn ? session().role() : ''});
    };
    sync();
    document.addEventListener('aadhi-session', sync);
    document.addEventListener('aadhi-tenant', sync);
    return () => { document.removeEventListener('aadhi-session', sync); document.removeEventListener('aadhi-tenant', sync); };
  }, []);
  return state;
}

export function useRoute() {
  const [path, setPath] = useState(location.pathname);
  useEffect(() => {
    const onRoute = event => setPath(event.detail.path);
    document.addEventListener('aadhi-route', onRoute);
    return () => document.removeEventListener('aadhi-route', onRoute);
  }, []);
  return path;
}

export const tenantPath = (tenant, path) => 'tenants/' + encodeURIComponent(tenant) + path;
export const api = (tenant, path, method, body) => session().api(tenantPath(tenant, path), method, body);

/** Load data for the signed-in organization while `active`, refreshing every `every` ms. */
export function useTenantData(path, {active = true, every = 0} = {}) {
  const {ready, tenant} = useSession();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const load = useCallback(async () => {
    if (!ready || !tenant || !active) return;
    setLoading(true);
    try { setData(await api(tenant, path)); setError(''); }
    catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }, [ready, tenant, active, path]);
  useEffect(() => { setData(null); }, [tenant]);
  useEffect(() => {
    load();
    if (!every || !active) return undefined;
    const timer = setInterval(load, every);
    return () => clearInterval(timer);
  }, [load, every, active]);
  return {data, error, loading, reload: load, ready, tenant};
}

export const STATUS = {
  succeeded: ['Succeeded', 'good'], running: ['Running', 'info'], queued: ['Queued', 'info'],
  failed: ['Failed', 'bad'], cancelled: ['Cancelled', 'muted'], needs_approval: ['Needs approval', 'warn'],
  awaiting_approval: ['Needs approval', 'warn'], partial: ['Partly done', 'warn'], rejected: ['Rejected', 'muted'],
  preparing: ['Preparing', 'info'], draft: ['Draft', 'muted'], scheduled: ['Scheduled', 'info'], requires_review: ['Needs approval', 'warn'], approved: ['Approved', 'good'],
};

export function Status({value}) {
  const [text, tone] = STATUS[value] || [String(value || '').replaceAll('_', ' '), 'muted'];
  return <span className="at-status" data-tone={tone}>{text}</span>;
}

export function Tile({label, value, tone, hint, href}) {
  const body = <><span>{label}</span><strong>{value}</strong>{hint && <small>{hint}</small>}</>;
  return href ? <a className="at-tile ax-tile-link" data-tone={tone} href={href} data-page>{body}</a>
    : <div className="at-tile" data-tone={tone}>{body}</div>;
}

export function when(ms) {
  if (!ms) return '—';
  const diff = Math.max(0, Date.now() - ms) / 1000;
  if (diff < 60) return 'Just now';
  if (diff < 3600) return Math.round(diff / 60) + ' min ago';
  if (diff < 86400) return Math.round(diff / 3600) + ' h ago';
  return new Date(ms).toLocaleString('en-IN', {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});
}

export function toMs(value) {
  if (!value) return null;
  if (typeof value === 'number') return value < 1e11 ? value * 1000 : value;
  const parsed = Date.parse(value.includes('T') || value.endsWith('Z') ? value : value.replace(' ', 'T') + 'Z');
  return Number.isNaN(parsed) ? null : parsed;
}

export function PageHeader({title, children, actions}) {
  return <div className="ax-header">
    <div><h1>{title}</h1>{children && <p className="ax-lede">{children}</p>}</div>
    {actions && <div className="ax-header-actions">{actions}</div>}
  </div>;
}

export function Empty({title, children, action}) {
  return <div className="ax-empty"><strong>{title}</strong>{children && <p>{children}</p>}{action}</div>;
}

export function StepTrack({steps}) {
  return <ol className="ax-steps" aria-label="Steps">
    {steps.map((s, i) => <li key={i} data-state={s.state} title={s.message || ''}>
      <span className="ax-step-dot" aria-hidden="true" /><span className="ax-step-label">{s.label}</span>
      <span className="visually-hidden"> ({s.state})</span>
    </li>)}
  </ol>;
}

export function JsonView({value}) {
  return <pre className="ax-json" tabIndex={0}>{JSON.stringify(value, null, 2)}</pre>;
}

export function usePrevious(value) {
  const ref = useRef(value);
  useEffect(() => { ref.current = value; }, [value]);
  return ref.current;
}
