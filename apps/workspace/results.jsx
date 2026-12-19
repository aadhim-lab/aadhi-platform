import React, {useMemo, useState} from 'react';
import {JsonView} from './ui.jsx';

// Readable agent results: Markdown answers (headings, lists, tables, code), forecasts,
// statistics and record tables, with copy and download, and a "next step" for each result.

function inline(text, keyBase) {
  // **bold**, `code`, [label](https://link)
  const parts = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\((?:https?:\/\/|\/)[^)\s]+\))/g;
  let last = 0, match, n = 0;
  while ((match = pattern.exec(text))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith('**')) parts.push(<strong key={keyBase + '-' + n++}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith('`')) parts.push(<code key={keyBase + '-' + n++}>{token.slice(1, -1)}</code>);
    else {
      const [, label, href] = token.match(/\[([^\]]+)\]\(([^)]+)\)/);
      parts.push(<a key={keyBase + '-' + n++} href={href} target={href.startsWith('/') ? undefined : '_blank'} rel="noopener noreferrer">{label}</a>);
    }
    last = match.index + token.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

const EXT = {html: 'html', css: 'css', javascript: 'js', js: 'js', python: 'py', json: 'json', sql: 'sql', yaml: 'yml', yml: 'yml', bash: 'sh', sh: 'sh', dart: 'dart', kotlin: 'kt', java: 'java', typescript: 'ts', tsx: 'tsx', jsx: 'jsx', markdown: 'md', md: 'md', xml: 'xml', go: 'go', solidity: 'sol'};

export function download(name, text, type = 'text/plain') {
  const url = URL.createObjectURL(new Blob([text], {type}));
  const a = document.createElement('a');
  a.href = url; a.download = name; document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function CodeBlock({lang, code, onBuild}) {
  const [copied, setCopied] = useState(false);
  const ext = EXT[(lang || '').toLowerCase()] || 'txt';
  return <figure className="rx-code">
    <figcaption><span>{lang || 'text'}</span><span className="rx-code-actions">
      <button type="button" onClick={async () => { try { await navigator.clipboard.writeText(code); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch {} }}>{copied ? 'Copied' : 'Copy'}</button>
      <button type="button" onClick={() => download('aadhi-output.' + ext, code)}>Download</button>
      {ext === 'html' && onBuild && <button type="button" onClick={() => onBuild(code)}>Build as an app</button>}
    </span></figcaption>
    <pre tabIndex={0}><code>{code}</code></pre>
  </figure>;
}

export function Markdown({text, onBuild}) {
  const blocks = useMemo(() => {
    const lines = String(text || '').replace(/\r/g, '').split('\n');
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const fence = line.match(/^\s*```\s*([\w+-]*)/);
      if (fence) {
        const body = [];
        i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
        i++;
        out.push({type: 'code', lang: fence[1], text: body.join('\n')});
        continue;
      }
      const heading = line.match(/^(#{1,6})\s+(.*)/);
      if (heading) { out.push({type: 'h', level: Math.min(4, heading[1].length + 1), text: heading[2].replace(/#+\s*$/, '')}); i++; continue; }
      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        const row = l => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
        const head = row(line); i += 2;
        const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(row(lines[i++]));
        out.push({type: 'table', head, rows});
        continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
        const ordered = /^\s*\d+[.)]/.test(line);
        const items = [];
        while (i < lines.length && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*+]|\d+[.)])\s+/, ''));
        out.push({type: ordered ? 'ol' : 'ul', items});
        continue;
      }
      if (/^\s*(---|\*\*\*)\s*$/.test(line)) { out.push({type: 'hr'}); i++; continue; }
      if (!line.trim()) { i++; continue; }
      const para = [];
      while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|\s*```|\s*([-*+]|\d+[.)])\s+|\s*\|)/.test(lines[i])) para.push(lines[i++]);
      if (!para.length) para.push(lines[i++]);
      out.push({type: 'p', text: para.join(' ')});
    }
    return out;
  }, [text]);
  return <div className="rx-md">{blocks.map((b, k) => {
    if (b.type === 'code') return <CodeBlock key={k} lang={b.lang} code={b.text} onBuild={onBuild} />;
    if (b.type === 'h') return React.createElement('h' + b.level, {key: k}, inline(b.text, k));
    if (b.type === 'ul') return <ul key={k}>{b.items.map((t, j) => <li key={j}>{inline(t, k + '-' + j)}</li>)}</ul>;
    if (b.type === 'ol') return <ol key={k}>{b.items.map((t, j) => <li key={j}>{inline(t, k + '-' + j)}</li>)}</ol>;
    if (b.type === 'hr') return <hr key={k} />;
    if (b.type === 'table') return <div key={k} className="at-table-wrap"><table className="at-table">
      <thead><tr>{b.head.map((h, j) => <th key={j} scope="col">{inline(h, k + 'h' + j)}</th>)}</tr></thead>
      <tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, x) => <td key={x}>{inline(c, k + '-' + j + '-' + x)}</td>)}</tr>)}</tbody></table></div>;
    return <p key={k}>{inline(b.text, k)}</p>;
  })}</div>;
}

function Bars({values, labels, highlightFrom}) {
  const max = Math.max(...values.map(v => Math.abs(v)), 1);
  return <div className="rx-bars" role="img" aria-label={labels.map((l, i) => `${l}: ${fmt(values[i])}`).join(', ')}>
    {values.map((v, i) => <div key={i} className="rx-bar" data-kind={highlightFrom != null && i >= highlightFrom ? 'forecast' : 'actual'}>
      <span className="rx-bar-fill" style={{height: Math.max(3, Math.round(Math.abs(v) / max * 100)) + '%'}} />
      <small>{fmt(v)}</small><em>{labels[i]}</em>
    </div>)}
  </div>;
}

const fmt = v => typeof v === 'number' ? v.toLocaleString('en-IN', {maximumFractionDigits: 2}) : String(v ?? '');

function RecordTable({records, columns}) {
  const cols = columns || [...new Set(records.flatMap(r => Object.keys(r || {})))];
  return <div className="at-table-wrap"><table className="at-table">
    <thead><tr>{cols.map(c => <th key={c} scope="col">{c}</th>)}</tr></thead>
    <tbody>{records.slice(0, 200).map((r, i) => <tr key={i}>{cols.map(c => <td key={c}>{typeof r?.[c] === 'object' ? JSON.stringify(r[c]) : fmt(r?.[c])}</td>)}</tr>)}</tbody>
  </table></div>;
}

function toCsv(records) {
  const cols = [...new Set(records.flatMap(r => Object.keys(r || {})))];
  const cell = v => { const s = v == null ? '' : typeof v === 'object' ? JSON.stringify(v) : String(v); return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
  return [cols.join(','), ...records.map(r => cols.map(c => cell(r?.[c])).join(','))].join('\n');
}

/** One step's result, rendered for people. `task` is the step input (for forecasts). */
export function StepResult({result, task, onBuild, onAction}) {
  const r = result;
  if (r == null) return null;
  if (typeof r === 'string') return <Markdown text={r} onBuild={onBuild} />;
  const text = typeof r.output === 'string' ? r.output : typeof r.analysis === 'string' ? r.analysis : null;
  const next = r.next_action;
  const action = next && onAction ? <div className="rx-next"><span>Next step</span><button type="button" className="ax-primary" onClick={() => onAction(next)}>{next.label || 'Continue'}</button></div> : null;
  if (text) return <div className="rx-result">
    <div className="rx-toolbar"><span className="ax-kind">{r.agent || 'Agent answer'}</span>
      <span className="rx-code-actions">
        <button type="button" onClick={() => navigator.clipboard?.writeText(text)}>Copy</button>
        <button type="button" onClick={() => download('aadhi-answer.md', text, 'text/markdown')}>Download .md</button>
      </span></div>
    <Markdown text={text} onBuild={onBuild} />{action}
  </div>;
  if (r.scope === 'linear_trend_baseline') {
    let history = [];
    try { history = JSON.parse(task || '{}').history || []; } catch {}
    const values = [...history, ...r.forecast];
    const labels = values.map((_, i) => i < history.length ? 'P' + (i + 1) : 'F' + (i - history.length + 1));
    return <div className="rx-result">
      <p className="rx-lead">Trend: <strong>{r.slope >= 0 ? '+' : ''}{fmt(r.slope)}</strong> per period. Next {r.forecast.length}: <strong>{r.forecast.map(fmt).join(', ')}</strong></p>
      <Bars values={values} labels={labels} highlightFrom={history.length} />
      <p className="erp-muted">Grey bars are your history; gold bars are the forecast (straight-line trend baseline).</p>
    </div>;
  }
  if (r.scope === 'descriptive_statistics') return <div className="rx-result"><div className="at-tiles rx-stats">
    {['count', 'mean', 'median', 'min', 'max', 'sum'].map(k => <div key={k} className="at-tile"><span>{k}</span><strong>{fmt(r[k])}</strong></div>)}
  </div></div>;
  const records = Array.isArray(r.records) ? r.records : Array.isArray(r.items) ? r.items : Array.isArray(r.rows) ? r.rows : null;
  const counts = r.counts && typeof r.counts === 'object' ? r.counts : null;
  if (records || counts) return <div className="rx-result">
    {counts && <div className="at-tiles rx-stats">{Object.entries(counts).map(([k, v]) => <div key={k} className="at-tile"><span>{k.replaceAll('_', ' ')}</span><strong>{fmt(v)}</strong></div>)}</div>}
    {records && <><div className="rx-toolbar"><span className="ax-kind">{records.length} records</span>
      <span className="rx-code-actions"><button type="button" onClick={() => download('aadhi-records.csv', toCsv(records), 'text/csv')}>Download CSV</button></span></div>
      <RecordTable records={records} columns={r.columns} /></>}
    {action}
  </div>;
  const simple = Object.entries(r).filter(([, v]) => v == null || typeof v !== 'object');
  if (simple.length && simple.length === Object.keys(r).length) return <dl className="rx-facts">{simple.map(([k, v]) => <div key={k}><dt>{k.replaceAll('_', ' ')}</dt><dd>{fmt(v)}</dd></div>)}</dl>;
  return <JsonView value={r} />;
}

/** A whole run: each step's result in order, with a JSON toggle for auditors. */
export function RunResult({run, steps, agentName, onBuild, onAction}) {
  const [json, setJson] = useState(false);
  if (!run) return null;
  const results = run.results || [];
  return <div className="rx-run">
    <div className="ax-row rx-run-head">
      <button type="button" className="ax-link" onClick={() => setJson(!json)}>{json ? 'Show readable result' : 'Show JSON log'}</button>
      {results.length > 0 && <button type="button" className="ax-link" onClick={() => download('aadhi-run-' + String(run.id).slice(0, 8) + '.json', JSON.stringify(run, null, 2), 'application/json')}>Download log</button>}
    </div>
    {json ? <JsonView value={run} /> : results.map((r, i) => <section key={i} className="rx-step">
      {results.length > 1 && <h3>Step {i + 1}{steps?.[i] ? ' · ' + (agentName?.(steps[i].agent_id) || 'Agent ' + steps[i].agent_id) : ''}</h3>}
      <StepResult result={r} task={steps?.[i]?.task} onBuild={onBuild} onAction={onAction} />
    </section>)}
    {['queued', 'running'].includes(run.status) && <p className="ax-note"><span className="erp-spinner" aria-hidden="true" /> {run.status === 'queued' ? 'Waiting for the next free agent…' : `Working on step ${(run.step || 0) + 1}…`}</p>}
    {run.error && <p className="erp-error">{run.error}</p>}
  </div>;
}
