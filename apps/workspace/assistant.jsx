import React, {useEffect, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {api, modelName, useSession} from './ui.jsx';
import {Icon} from './nav.jsx';

// Aadhi assistant: a side panel on desktop and a full-screen sheet on phones, with a
// conversation that keeps context, suggestions to start from, model choice and copy.

const SUGGESTIONS = [
  ['Plan an automation', 'Help me plan an automation that sends overdue invoice reminders every Monday. What steps and approvals would it need?'],
  ['Draft an email', 'Draft a short, polite email to a supplier asking for an updated delivery date on a late purchase order.'],
  ['Explain a report', 'Explain three-way invoice matching in simple terms and what each mismatch usually means.'],
  ['Write a spec', 'Write a one-page spec for a stock room tracker app: users, screens, data and reports.'],
];
const storeKey = tenant => 'aadhi-assistant-' + tenant;

function load(tenant) {
  try { return JSON.parse(sessionStorage.getItem(storeKey(tenant)) || '[]'); } catch { return []; }
}

/** Minimal Markdown (headings, lists, bold, inline code, code blocks, links) rendered as React elements, never as HTML. */
function inline(text, keyBase) {
  const parts = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
  let last = 0, match, i = 0;
  while ((match = pattern.exec(text))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith('**')) parts.push(<strong key={keyBase + i++}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith('`')) parts.push(<code key={keyBase + i++}>{token.slice(1, -1)}</code>);
    else {
      const [, label, href] = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      parts.push(<a key={keyBase + i++} href={href} target="_blank" rel="noopener noreferrer">{label}</a>);
    }
    last = match.index + token.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export function Markdown({text}) {
  const blocks = [];
  const lines = String(text || '').replace(/\r/g, '').split('\n');
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith('```')) {
      const code = [];
      i++;
      while (i < lines.length && !lines[i].startsWith('```')) code.push(lines[i++]);
      i++;
      blocks.push(<pre key={blocks.length}><code>{code.join('\n')}</code></pre>);
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) { blocks.push(<h4 key={blocks.length}>{inline(heading[2], 'h')}</h4>); i++; continue; }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items = [];
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ''));
      const List = ordered ? 'ol' : 'ul';
      blocks.push(<List key={blocks.length}>{items.map((item, n) => <li key={n}>{inline(item, 'l' + n)}</li>)}</List>);
      continue;
    }
    if (!line.trim()) { i++; continue; }
    const para = [];
    while (i < lines.length && lines[i].trim() && !lines[i].startsWith('```') && !/^(#{1,4})\s/.test(lines[i]) && !/^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) para.push(lines[i++]);
    blocks.push(<p key={blocks.length}>{inline(para.join(' '), 'p')}</p>);
  }
  return <>{blocks}</>;
}

export function AssistantPanel() {
  const {ready, tenant} = useSession();
  const [open, setOpen] = useState(false);
  const [config, setConfig] = useState(null);
  const [model, setModel] = useState('');
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(-1);
  const log = useRef(null);
  const input = useRef(null);

  useEffect(() => { if (tenant) setMessages(load(tenant)); }, [tenant]);
  useEffect(() => { if (tenant) try { sessionStorage.setItem(storeKey(tenant), JSON.stringify(messages.slice(-40))); } catch { /* storage full or blocked */ } }, [messages, tenant]);
  useEffect(() => {
    if (!ready || !tenant) { setConfig(null); return; }
    api(tenant, '/assistant').then(value => { setConfig(value); setModel(m => m || value.models?.[0] || ''); }).catch(() => setConfig({enabled: false, models: [], failed: true}));
  }, [ready, tenant]);
  useEffect(() => {
    const show = () => setOpen(true);
    document.addEventListener('aadhi-open-assistant', show);
    if (new URLSearchParams(location.search).get('open-assistant') === '1') setOpen(true);
    return () => document.removeEventListener('aadhi-open-assistant', show);
  }, []);
  useEffect(() => {
    document.body.dataset.assistant = open ? 'open' : '';
    if (open) setTimeout(() => input.current?.focus(), 50);
    const onKey = e => { if (e.key === 'Escape' && open) setOpen(false); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open]);
  useEffect(() => { log.current?.scrollTo({top: log.current.scrollHeight, behavior: 'smooth'}); }, [messages, busy]);

  if (!ready) return null;

  async function send(text) {
    const prompt = (text ?? draft).trim();
    if (!prompt || busy || !config?.enabled) return;
    const history = messages.filter(m => !m.error).map(m => ({role: m.role, content: m.content})).slice(-12);
    setMessages(list => [...list, {role: 'user', content: prompt, at: Date.now()}]);
    setDraft(''); setBusy(true);
    try {
      const body = {prompt, model: model || undefined};
      if (history.length) body.messages = history;
      const result = await api(tenant, '/assistant', 'POST', body);
      setMessages(list => [...list, {role: 'assistant', content: result.answer, at: Date.now(), model}]);
    } catch (e) {
      setMessages(list => [...list, {role: 'assistant', content: e.message, error: true, at: Date.now(), retry: prompt}]);
    } finally { setBusy(false); }
  }

  function onKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); }
  }

  async function copy(text, index) {
    try { await navigator.clipboard.writeText(text); setCopied(index); setTimeout(() => setCopied(-1), 1500); } catch { /* clipboard blocked */ }
  }

  const disabledReason = !config ? 'Connecting…' : config.failed ? 'The assistant could not be reached.' : !config.enabled ? 'The AI assistant is turned off by your administrator.' : '';
  return <>
    {createPortal(<button type="button" className="ai-launcher" aria-expanded={open} aria-controls="ai-panel" onClick={() => setOpen(!open)}>
      <Icon name="spark" /><span>Ask Aadhi</span>
    </button>, document.getElementById('ask-root'))}
    <aside id="ai-panel" className="ai-panel" data-open={open} aria-label="Aadhi assistant" aria-hidden={!open} inert={!open}>
      <header className="ai-head">
        <span className="ai-avatar" aria-hidden="true"><img src="/public/aadhi-mark-96.png" alt="" width="24" height="24" /></span>
        <div className="ai-title"><strong>Aadhi assistant</strong><small>{busy ? 'Thinking…' : disabledReason || 'Ready to help'}</small></div>
        {config?.models?.length > 1 && <label className="ai-model"><span className="visually-hidden">Model</span>
          <select value={model} onChange={e => setModel(e.target.value)}>{config.models.map(m => <option key={m} value={m}>{modelName(m)}</option>)}</select></label>}
        <button type="button" className="icon-button" title="New chat" aria-label="New chat" disabled={!messages.length || busy} onClick={() => setMessages([])}>
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M12 5v14M5 12h14" /></svg></button>
        <button type="button" className="icon-button" aria-label="Close assistant" onClick={() => setOpen(false)}><Icon name="close" /></button>
      </header>
      <div className="ai-log" ref={log} aria-live="polite">
        {!messages.length && <div className="ai-empty">
          <img src="/public/aadhi-mark.png" alt="" width="64" height="64" />
          <h2>How can I help today?</h2>
          <p>Ask a question, draft a message or plan a piece of work. I answer in text; agents act only after you approve their plans.</p>
          <div className="ai-chips">{SUGGESTIONS.map(([label, prompt]) =>
            <button key={label} type="button" disabled={!config?.enabled} onClick={() => send(prompt)}>{label}</button>)}</div>
        </div>}
        {messages.map((m, index) => <div key={index} className="ai-msg" data-role={m.role} data-error={m.error || undefined}>
          <div className="ai-bubble">{m.role === 'assistant' ? <Markdown text={m.content} /> : m.content}</div>
          {m.role === 'assistant' && <div className="ai-msg-tools">
            {!m.error && <button type="button" onClick={() => copy(m.content, index)}>{copied === index ? 'Copied' : 'Copy'}</button>}
            {m.retry && <button type="button" onClick={() => send(m.retry)}>Try again</button>}
          </div>}
        </div>)}
        {busy && <div className="ai-msg" data-role="assistant"><div className="ai-bubble ai-typing" aria-label="Aadhi is typing"><i /><i /><i /></div></div>}
      </div>
      <form className="ai-composer" method="post" onSubmit={e => { e.preventDefault(); send(); }}>
        <label className="visually-hidden" htmlFor="ai-input">Message Aadhi</label>
        <textarea id="ai-input" ref={input} rows={1} maxLength={4000} value={draft} disabled={!config?.enabled}
          placeholder={config?.enabled ? 'Message Aadhi…' : disabledReason} onKeyDown={onKeyDown}
          onChange={e => { setDraft(e.target.value); e.target.style.height = 'auto'; e.target.style.height = Math.min(e.target.scrollHeight, 180) + 'px'; }} />
        <button type="submit" className="ai-send" aria-label="Send" disabled={!draft.trim() || busy || !config?.enabled}>
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h13M13 6l6 6-6 6" /></svg>
        </button>
      </form>
      <p className="ai-foot">Enter to send · Shift+Enter for a new line · Answers can be wrong; check important facts.</p>
    </aside>
    {open && <div className="ai-scrim" aria-hidden="true" onClick={() => setOpen(false)} />}
  </>;
}
