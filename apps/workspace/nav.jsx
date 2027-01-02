import React from 'react';

export const iconPaths = {
  "home": "M3 10l9-7 9 7M5 9v11h5v-6h4v6h5V9",
  "workspace": "M3 4h18v16H3zM3 9h18M9 9v11",
  "browser": "M3 5h18v14H3zM3 9h18M7 7h.01M10 7h.01M9 14h6",
  "hub": "M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3z",
  "agents": "M8 4h8v5H8zM4 15h6v5H4zM14 15h6v5h-6zM12 9v3M7 15v-3h10v3",
  "schedule": "M4 6h16v14H4zM8 4v4M16 4v4M4 10h16M8 14h2M14 14h2",
  "factory": "M12 3l9 5-9 5-9-5 9-5zM3 12l9 5 9-5M3 16l9 5 9-5",
  "tower": "M3 18h18M6 18v-7M12 18V6M18 18v-4",
  "runs": "M3 12h4l3-6 4 12 3-6h4",
  "team": "M14 19v-2c0-2-2-3-5-3s-5 1-5 3v2M16 14c2 0 4 1 4 3v2M12 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM16 5a3 3 0 0 1 0 6",
  "erp": "M4 20V9l8-5 8 5v11M9 20v-6h6v6M4 12h16",
  "shop": "M4 7h16l-1.5 12h-13zM9 7a3 3 0 0 1 6 0",
  "agent": "M6 7h12v12H6zM12 4v3M9 12h.01M15 12h.01M9 16h6M3 11v4M21 11v4",
  "plug": "M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4",
  "post": "M4 10v4h3l9 4V6l-9 4zM19 9.5a4 4 0 010 5M8 14l1.5 5",
  "video": "M3 6h12v12H3zM15 10.5l6-3.5v10l-6-3.5",
  "menu": "M4 7h16M4 12h16M4 17h16",
  "close": "M6 6l12 12M18 6L6 18",
  "user": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 4-6 8-6s8 2 8 6",
  "flow": "M4 4h6v5H4zM14 15h6v5h-6zM4 15h6v5H4zM7 9v6M10 17.5h4M10 6.5h7V15",
  "check": "M5 12l4 4 10-10",
  "book": "M12 6c-2-1.5-5-2-8-2v14c3 0 6 .5 8 2 2-1.5 5-2 8-2V4c-3 0-6 .5-8 2zM12 6v14",
  "spark": "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6"
};

export function Icon({name, className}) {
  return <svg className={className} aria-hidden="true" focusable="false" viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
    <path d={iconPaths[name]} />
  </svg>;
}

// Path, name, icon, page, only when signed in, only when signed out, only for operators.
// The groups on top are what people use every day. The rest waits under "More", which stays closed until it is needed.
export const navigationGroups = [
  ['', [
    ['/app', 'Home', 'home', '/app', true],
    ['/overview', 'Welcome', 'workspace', '/overview', false, true],
    ['/workspace', 'Sign in', 'user', '/workspace', false, true],
  ]],
  ['Work', [
    ['/actions', 'Give an agent work', 'spark', '/actions', true],
    ['/orchestration', 'Orchestration', 'flow', '/orchestration', true],
    ['/social', 'Social Media Agent', 'post', '/social', true],
    ['/control-tower', 'Approvals', 'check', '/workspace', true],
    ['/runs', 'Activity', 'runs', '/runs', true],
  ]],
  ['Build', [
    ['/agent-builder', 'Agent Builder', 'agent', '/agent-builder', true],
    ['/my-agents', 'My agents', 'agents', '/my-agents', true],
    ['/builder', 'App Builder', 'factory', '/builder', true],
    ['/factory', 'My apps', 'workspace', '/applications', true],
    ['/videos', 'Video Maker', 'video', '/videos', true],
  ]],
  ['Set up', [
    ['/integrations', 'Connect your systems', 'plug', '/integrations', true],
    ['/guide', 'Guide', 'book', '/guide', true],
  ]],
];
export const moreNavigation = [
  ['More agents', [
    ['/agents', 'Agent library', 'agents'],
    ['/demo-agents', 'Demo agents', 'spark', '/demo-agents', true],
    ['/marketplace', 'Marketplace', 'shop', '/marketplace', true],
    ['/erp', 'ERP Agent', 'erp', '/erp', true],
    ['/agent-tower', 'Agent Tower', 'tower', '/agent-tower', true],
    ['/tasks', 'Tasks & schedules', 'schedule', '/tasks', true],
  ]],
  ['Settings', [
    ['/settings', 'Team', 'team', '/team', true],
    ['/billing', 'Plan & billing', 'shop', '/billing', true],
    ['/ai-hub', 'AI models', 'hub', '/ai-hub', true],
    ['/security', 'Workspace settings', 'workspace', '/security', true],
    ['/admin', 'Operator admin', 'tower', '/admin', true, false, true],
  ]],
];
