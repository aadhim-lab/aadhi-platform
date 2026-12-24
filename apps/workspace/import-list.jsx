import React, {useState} from 'react';
import {api} from './ui.jsx';

const readFile = file => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
  reader.onerror = () => reject(new Error('This file could not be opened. Choose it again.'));
  reader.readAsDataURL(file);
});
const MAX_FILE = 10 * 1024 * 1024;
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** Add many records from an Excel or CSV file or a shared Google link: read, match the columns, then prepare. */
export function ImportList({tenant, target, agent, canPrepare, onCreated}) {
  const [file, setFile] = useState(null); // {name, data_base64}
  const [url, setUrl] = useState('');
  const [found, setFound] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const source = file ? {name: file.name, data_base64: file.data_base64} : {url: url.trim()};

  async function preview(from, mapping) {
    setBusy('read'); setError('');
    try { setFound(await api(tenant, '/agent-action-imports', 'POST', {connector_id: target.connector_id, tool: target.tool, ...from, ...(mapping ? {mapping} : {})})); }
    catch (e) { setError(e.message); if (!mapping) setFound(null); }
    finally { setBusy(''); }
  }
  async function pick(event) {
    const chosen = event.target.files?.[0];
    event.target.value = '';
    if (!chosen) return;
    setFound(null); setError('');
    if (chosen.size > MAX_FILE) { setError('This file is larger than 10 MB. Split the list into smaller files.'); return; }
    try {
      const next = {name: chosen.name, data_base64: await readFile(chosen)};
      setFile(next); setUrl('');
      await preview(next);
    } catch (e) { setError(e.message); }
  }
  function remap(field, column) {
    const mapping = {...found.mapping};
    if (column) mapping[field] = column; else delete mapping[field];
    preview(source, mapping);
  }
  async function prepare() {
    setBusy('prepare'); setError('');
    try {
      const from = file ? file.name : 'your shared list';
      onCreated(await api(tenant, '/agent-actions', 'POST', {agent, connector_id: target.connector_id, tool: target.tool,
        instruction: `${target.title}: ${plural(found.records.length, 'row')} from ${from}`, records: found.records}));
      setFound(null); setFile(null); setUrl('');
    } catch (e) { setError(e.message); }
    finally { setBusy(''); }
  }

  const shown = found ? found.fields.filter(f => found.mapping[f.name]) : [];
  return <div className="ax-import">
    <p className="erp-muted">The first row must hold the column names. Up to 1,000 rows at a time. Nothing is added until you approve it.</p>
    <div className="ax-import-sources">
      <label className="ax-button ax-file">{file ? 'Choose another file' : 'Choose an Excel or CSV file'}
        <input type="file" className="visually-hidden" accept=".xlsx,.csv,.tsv,.txt" onChange={pick} disabled={Boolean(busy)} /></label>
      <span className="erp-muted">or</span>
      <label className="ax-import-link"><span className="visually-hidden">Google Sheets or Google Drive link</span>
        <input type="url" value={url} onChange={e => { setUrl(e.target.value); setFile(null); setFound(null); }} placeholder="Paste a Google Sheets or Google Drive link"
          onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); if (url.trim() && !busy) preview({url: url.trim()}); } }} /></label>
      <button type="button" disabled={!url.trim() || Boolean(busy)} onClick={() => preview({url: url.trim()})}>Read the list</button>
    </div>
    {url && !found && <p className="erp-muted">In Google, open Share and choose “Anyone with the link” so that Aadhi can read it.</p>}
    {busy === 'read' && <p className="ax-note" role="status"><span className="erp-spinner" aria-hidden="true" /> Reading your list…</p>}
    {error && <p className="erp-error" role="alert">{error}</p>}
    {found && <>
      <p className="ax-note" role="status"><strong>{file ? file.name : 'Your list'}: {plural(found.total, 'row')} found, {found.records.length} ready to add.</strong>
        {found.more ? ' The list is longer than 1,000 rows. Add the rest afterwards as a second list.' : ''}</p>
      <fieldset className="ax-match"><legend>Check that each field gets the right column</legend>
        {found.fields.map(f => <label key={f.name}>{f.label}{f.required ? ' (needed)' : ''}
          <select value={found.mapping[f.name] || ''} disabled={Boolean(busy)} data-missing={f.required && !found.mapping[f.name]} onChange={e => remap(f.name, e.target.value)}>
            <option value="">{f.required ? 'Choose a column' : 'Leave empty'}</option>
            {found.columns.map(c => <option key={c} value={c}>{c}</option>)}
          </select></label>)}
      </fieldset>
      {found.unused.length > 0 && <p className="erp-muted">Not used: {found.unused.join(', ')}</p>}
      {found.problem_count > 0 && <details className="ax-problems" open={found.problem_count <= 5}><summary>{plural(found.problem_count, 'thing')} to check in your list</summary>
        <ul>{found.problems.map((p, i) => <li key={i}>Row {p.row}: {p.problem}</li>)}</ul></details>}
      {found.records.length > 0 && <div className="at-table-wrap"><table className="at-table ax-records">
        <caption className="visually-hidden">First rows of the list</caption>
        <thead><tr>{shown.map(f => <th key={f.name} scope="col">{f.label}</th>)}</tr></thead>
        <tbody>{found.records.slice(0, 5).map((r, i) => <tr key={i}>{shown.map(f => <td key={f.name}>{showValue(r[f.name], target.fields?.[f.name])}</td>)}</tr>)}</tbody>
      </table></div>}
      {found.records.length > 5 && <p className="erp-muted">The first 5 of {found.records.length}. You see all of them in the next step.</p>}
      <div className="ax-row ax-start"><button type="button" className="ax-primary" disabled={Boolean(busy) || !found.records.length || !canPrepare} onClick={prepare}>
        {busy === 'prepare' ? 'Preparing…' : `Prepare ${plural(found.records.length, 'record')}`}</button>
        {!canPrepare && <span className="erp-muted">First allow “{target.title}” above.</span>}</div>
    </>}
  </div>;
}

/** A value as the application shows it: the words of a dropdown choice, not its internal code. */
export function showValue(value, field) {
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  const index = field?.enum && field['x-labels'] ? field.enum.map(String).indexOf(String(value)) : -1;
  return (index >= 0 && field['x-labels'][index]) || (value ?? '');
}
