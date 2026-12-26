import React, {useEffect, useRef, useState} from 'react';
import {api, useRoute, useSession, useTenantData, when, workTitle} from './ui.jsx';

const ICON = {approval: '⏳', success: '✓', failure: '!', info: 'i'};

export function NotificationBell() {
  const {ready, tenant} = useSession();
  const {data, reload} = useTenantData('/notifications', {every: 20000});
  const [open, setOpen] = useState(false);
  const panel = useRef(null);
  const path = useRoute();
  useEffect(() => { reload(); }, [path]);
  useEffect(() => {
    if (!open) return undefined;
    const close = event => { if (panel.current && !panel.current.contains(event.target)) setOpen(false); };
    const esc = event => { if (event.key === 'Escape') setOpen(false); };
    document.addEventListener('click', close); document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('click', close); document.removeEventListener('keydown', esc); };
  }, [open]);
  if (!ready) return null;
  const unread = data?.unread || 0;
  async function toggle() {
    const next = !open; setOpen(next);
    if (!next) return;
    try { if (unread) await api(tenant, '/notifications/read', 'POST'); } catch {}
    reload();
  }
  return <div className="ax-bell" ref={panel}>
    <button type="button" aria-expanded={open} aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`} onClick={toggle}>
      <svg viewBox="0 0 24 24" aria-hidden="true" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 0 0 4 0" /></svg>
      {unread > 0 && <span className="ax-bell-count">{unread > 9 ? '9+' : unread}</span>}
    </button>
    {open && <div className="ax-bell-panel" role="dialog" aria-label="Notifications">
      <strong className="ax-bell-title">Notifications</strong>
      {!(data?.items || []).length ? <p className="erp-muted">Nothing yet. You'll be told here when an agent needs approval or finishes work.</p> :
        <ul>{data.items.map(n => <li key={n.id} data-kind={n.kind} data-unread={n.unread}>
          <span className="ax-bell-icon" aria-hidden="true">{ICON[n.kind] || 'i'}</span>
          <span>{n.link ? <a href={n.link} data-page onClick={() => setOpen(false)}>{workTitle(n.title)}</a> : <strong>{workTitle(n.title)}</strong>}
            {n.body && <small>{n.body}</small>}<small>{when(n.created_at)}</small></span>
        </li>)}</ul>}
    </div>}
  </div>;
}
