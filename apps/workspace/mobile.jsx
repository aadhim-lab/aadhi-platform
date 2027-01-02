import React, {useEffect, useState} from 'react';
import {Icon} from './nav.jsx';

// Phone layout: a bottom tab bar for the five places people use most, a slide-in
// menu with the full navigation, and an account sheet for organization, joining
// and signing out. On wider screens none of this is shown.
const tabs = [
  ['/app', 'Home', 'home', ['/app']],
  ['/actions', 'Agents', 'agent', ['/actions', '/orchestration', '/erp', '/agent-builder', '/my-agents', '/agents', '/marketplace', '/agent-tower']],
  ['/control-tower', 'Approvals', 'check', ['/workspace']],
  ['/builder', 'Apps', 'factory', ['/builder', '/applications']],
];

function setPanel(name, open) {
  if (open) document.body.dataset.panel = name;
  else if (document.body.dataset.panel === name) delete document.body.dataset.panel;
  for (const [id, panel] of [['menu-toggle', 'menu'], ['account-toggle', 'account']]) {
    document.getElementById(id)?.setAttribute('aria-expanded', String(document.body.dataset.panel === panel));
  }
}

export function MobileShell() {
  const [route, setRoute] = useState({path: document.body.dataset.page || location.pathname, signedIn: document.body.dataset.signedIn === 'true'});
  const [panel, setPanelState] = useState('');

  useEffect(() => {
    const sync = () => setPanelState(document.body.dataset.panel || '');
    const toggle = name => () => { setPanel(name, document.body.dataset.panel !== name); sync(); };
    const menu = document.getElementById('menu-toggle');
    const account = document.getElementById('account-toggle');
    const openMenu = toggle('menu');
    const openAccount = toggle('account');
    menu?.addEventListener('click', openMenu);
    account?.addEventListener('click', openAccount);
    const onRoute = event => {
      setRoute(event.detail);
      setPanel('menu', false); setPanel('account', false); sync();
    };
    const onKey = event => {
      if (event.key === 'Escape' && document.body.dataset.panel) {
        const was = document.body.dataset.panel;
        setPanel(was, false); sync();
        document.getElementById(was === 'menu' ? 'menu-toggle' : 'account-toggle')?.focus();
      }
    };
    const onClose = () => {
      const was = document.body.dataset.panel;
      if (!was) return;
      setPanel(was, false); sync();
      document.getElementById(was === 'menu' ? 'menu-toggle' : 'account-toggle')?.focus();
    };
    document.addEventListener('aadhi-route', onRoute);
    document.addEventListener('keydown', onKey);
    document.addEventListener('aadhi-close-panels', onClose);
    return () => {
      menu?.removeEventListener('click', openMenu);
      account?.removeEventListener('click', openAccount);
      document.removeEventListener('aadhi-route', onRoute);
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('aadhi-close-panels', onClose);
    };
  }, []);

  const close = () => { setPanel(panel, false); setPanelState(''); };
  return <>
    {panel && <div className="mobile-scrim" onClick={close} aria-hidden="true" />}
    {route.signedIn && <nav className="mobile-tabs" aria-label="Quick navigation">
      {tabs.map(([href, label, icon, paths]) => (
        <a key={href} href={href} data-page aria-current={paths.includes(route.path) ? 'page' : undefined}>
          <Icon name={icon} /><span>{label}</span>
        </a>
      ))}
      <button type="button" aria-expanded={panel === 'menu'} aria-controls="workspace-sidebar"
        onClick={() => { setPanel('menu', panel !== 'menu'); setPanelState(panel === 'menu' ? '' : 'menu'); }}>
        <Icon name="menu" /><span>More</span>
      </button>
    </nav>}
  </>;
}
