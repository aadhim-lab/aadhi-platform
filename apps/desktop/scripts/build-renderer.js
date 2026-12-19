'use strict';
// Bundles the renderer (app.js + CodeMirror + marked + DOMPurify) into dist/.
const path = require('node:path');
const fs = require('node:fs');
const esbuild = require('esbuild');

const root = path.join(__dirname, '..');
const dist = path.join(root, 'dist');
fs.rmSync(dist, {recursive: true, force: true});
fs.mkdirSync(path.join(dist, 'assets'), {recursive: true});

esbuild.buildSync({
  entryPoints: [path.join(root, 'src/renderer/app.js')],
  bundle: true, minify: true, sourcemap: false, format: 'iife', target: 'chrome130',
  outfile: path.join(dist, 'app.js'), legalComments: 'none',
});
for (const file of ['index.html', 'styles.css']) fs.copyFileSync(path.join(root, 'src/renderer', file), path.join(dist, file));
for (const file of ['aadhi-wordmark.png', 'mark.png', 'mark-simple.png', 'InterVariable.woff2']) fs.copyFileSync(path.join(root, 'assets', file), path.join(dist, 'assets', file));
console.log('Renderer built to dist/');
