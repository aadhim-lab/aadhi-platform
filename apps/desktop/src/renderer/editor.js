// CodeMirror 6 editor with language detection and Ctrl+S.
import {EditorView, basicSetup} from 'codemirror';
import {keymap} from '@codemirror/view';
import {EditorState} from '@codemirror/state';
import {javascript} from '@codemirror/lang-javascript';
import {python} from '@codemirror/lang-python';
import {html} from '@codemirror/lang-html';
import {css} from '@codemirror/lang-css';
import {json} from '@codemirror/lang-json';
import {markdown} from '@codemirror/lang-markdown';
import {oneDark} from '@codemirror/theme-one-dark';

function language(path) {
  const ext = String(path).split('.').pop().toLowerCase();
  if (['js', 'mjs', 'cjs', 'jsx'].includes(ext)) return javascript({jsx: true});
  if (['ts', 'tsx'].includes(ext)) return javascript({typescript: true, jsx: ext === 'tsx'});
  if (ext === 'py') return python();
  if (['html', 'htm', 'vue', 'svelte'].includes(ext)) return html();
  if (['css', 'scss'].includes(ext)) return css();
  if (ext === 'json') return json();
  if (['md', 'markdown'].includes(ext)) return markdown();
  return [];
}

export function createEditor(parent, content, path, {dark = true, onChange, onSave} = {}) {
  const view = new EditorView({
    parent,
    state: EditorState.create({
      doc: content,
      extensions: [
        basicSetup,
        language(path),
        dark ? oneDark : [],
        EditorView.lineWrapping,
        keymap.of([{key: 'Mod-s', preventDefault: true, run: () => { onSave?.(); return true; }}]),
        EditorView.updateListener.of(update => { if (update.docChanged) onChange?.(); }),
      ],
    }),
  });
  return {getValue: () => view.state.doc.toString(), destroy: () => view.destroy(), view};
}
