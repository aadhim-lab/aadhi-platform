import React from 'react';

/** Where a result comes from: the original page, the exact data that was read, when, and the licence. */
export function Sources({sources}) {
  if (!sources?.length) return null;
  return <ul className="da-sources" aria-label="Original sources">{sources.map(s => <li key={s.name + s.url}>
    <strong>Original source:</strong> <a href={s.url} target="_blank" rel="noopener noreferrer">{s.name}</a>
    {s.data_url && <> · <a href={s.data_url} target="_blank" rel="noopener noreferrer">See the data itself</a></>}
    {s.read_at && <> · read {new Date(s.read_at * 1000).toLocaleString('en-IN', {dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata'})} IST</>}
    {s.licence && <> · {s.licence_url ? <a href={s.licence_url} target="_blank" rel="noopener noreferrer">{s.licence}</a> : s.licence}</>}
  </li>)}</ul>;
}
