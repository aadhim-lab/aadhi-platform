'use strict';
// Builds Aadhi for macOS and Linux from the prebuilt Electron runtime, with the
// same app files (and so the same UI) as the Windows build.
//   node scripts/package-unix.js linux        -> build/Aadhi-<v>-linux-x64.tar.gz and build/aadhi_<v>_amd64.deb
//   node scripts/package-unix.js mac [arch]   -> build/Aadhi-<v>-mac-<arch>.zip (arch: arm64 | x64, default both)
// The macOS build must run on macOS so the bundle can be re-signed (ad hoc, or
// with a Developer ID when MAC_SIGN_IDENTITY is set). Linux needs unzip, tar and dpkg-deb.
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');

const root = path.join(__dirname, '..');
const pkg = require(path.join(root, 'package.json'));
const electronVersion = require(path.join(root, 'node_modules/electron/package.json')).version;
const out = path.join(root, 'build');
const cache = path.join(out, 'cache');
const run = (cmd, args, opts = {}) => execFileSync(cmd, args, {stdio: 'inherit', ...opts});
const COMPANY = 'Ekam Inno Labs Private Limited';
const BUNDLE_ID = 'online.aadhi.desktop';

async function download(platform, arch) {
  fs.mkdirSync(cache, {recursive: true});
  const name = `electron-v${electronVersion}-${platform}-${arch}.zip`;
  const file = path.join(cache, name);
  if (fs.existsSync(file)) return file;
  const url = `https://github.com/electron/electron/releases/download/v${electronVersion}/${name}`;
  console.log('Downloading', url);
  // GitHub release downloads sometimes drop the connection; retry with backoff.
  let data;
  for (let attempt = 1; ; attempt++) {
    try {
      const response = await fetch(url);
      if (!response.ok) throw new Error(`Download failed: ${response.status} ${url}`);
      data = Buffer.from(await response.arrayBuffer());
      break;
    } catch (error) {
      if (attempt >= 4) throw error;
      console.warn(`Download attempt ${attempt} failed (${error.cause?.message || error.message}); retrying`);
      await new Promise(resolve => setTimeout(resolve, attempt * 5000));
    }
  }
  fs.writeFileSync(file + '.part', data);
  fs.renameSync(file + '.part', file);
  return file;
}

// Copies the app code and installs production dependencies (all pure JavaScript,
// so they are the same on every platform).
function stageApp(resources) {
  fs.rmSync(path.join(resources, 'default_app.asar'), {force: true});
  const app = path.join(resources, 'app');
  fs.mkdirSync(app, {recursive: true});
  const manifest = {name: pkg.name, productName: pkg.productName, version: pkg.version, description: pkg.description, main: pkg.main, dependencies: pkg.dependencies};
  fs.writeFileSync(path.join(app, 'package.json'), JSON.stringify(manifest, null, 2));
  fs.copyFileSync(path.join(root, 'package-lock.json'), path.join(app, 'package-lock.json'));
  for (const dir of ['src/main', 'dist', 'assets']) fs.cpSync(path.join(root, dir), path.join(app, dir), {recursive: true});
  run('npm', ['ci', '--omit=dev', '--ignore-scripts', '--no-audit', '--no-fund'], {cwd: app});
  fs.rmSync(path.join(app, 'package-lock.json'));
}

function setPlistString(xml, key, value) {
  const escaped = value.replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const pattern = new RegExp(`(<key>${key}</key>\\s*<string>)[^<]*(</string>)`);
  if (pattern.test(xml)) return xml.replace(pattern, `$1${escaped}$2`);
  return xml.replace(/<dict>/, `<dict>\n\t<key>${key}</key>\n\t<string>${escaped}</string>`);
}

async function mac(arch) {
  const zip = await download('darwin', arch);
  const dir = path.join(out, `mac-${arch}`);
  fs.rmSync(dir, {recursive: true, force: true});
  fs.mkdirSync(dir, {recursive: true});
  if (process.platform === 'darwin') run('ditto', ['-x', '-k', zip, dir]);
  else run('unzip', ['-q', zip, '-d', dir]);
  const bundle = path.join(dir, 'Aadhi.app');
  fs.renameSync(path.join(dir, 'Electron.app'), bundle);
  const contents = path.join(bundle, 'Contents');
  const plistPath = path.join(contents, 'Info.plist');
  let plist = fs.readFileSync(plistPath, 'utf8');
  for (const [key, value] of Object.entries({
    CFBundleDisplayName: 'Aadhi', CFBundleName: 'Aadhi', CFBundleIdentifier: BUNDLE_ID,
    CFBundleShortVersionString: pkg.version, CFBundleVersion: pkg.version,
    NSHumanReadableCopyright: `© ${new Date().getFullYear()} ${COMPANY}`,
  })) plist = setPlistString(plist, key, value);
  if (!plist.includes('CFBundleURLTypes')) {
    plist = plist.replace(/<dict>/, `<dict>\n\t<key>CFBundleURLTypes</key>\n\t<array><dict><key>CFBundleURLName</key><string>Aadhi</string><key>CFBundleURLSchemes</key><array><string>aadhi</string></array></dict></array>`);
  }
  fs.writeFileSync(plistPath, plist);
  fs.copyFileSync(path.join(root, 'assets', 'icon.icns'), path.join(contents, 'Resources', 'electron.icns'));
  stageApp(path.join(contents, 'Resources'));

  const target = path.join(out, `Aadhi-${pkg.version}-mac-${arch}.zip`);
  fs.rmSync(target, {force: true});
  if (process.platform === 'darwin') {
    // Changing Info.plist and resources breaks Electron's original signature, and
    // Apple silicon refuses to run unsigned code, so the bundle is always re-signed.
    const identity = process.env.MAC_SIGN_IDENTITY || '-';
    const args = ['--force', '--deep', '--sign', identity];
    if (identity !== '-') args.push('--options', 'runtime', '--timestamp');
    run('codesign', [...args, bundle]);
    run('codesign', ['--verify', '--deep', '--strict', bundle]);
    run('ditto', ['-c', '-k', '--sequesterRsrc', '--keepParent', bundle, target]);
  } else {
    console.warn('Not on macOS: the bundle is not re-signed and will not open on Apple silicon until it is.');
    run('zip', ['-qry', target, 'Aadhi.app'], {cwd: dir});
  }
  console.log('Built', target);
}

async function linux() {
  const arch = 'x64';
  const zip = await download('linux', arch);
  const dir = path.join(out, 'linux-unpacked');
  const appDir = path.join(dir, 'Aadhi');
  fs.rmSync(dir, {recursive: true, force: true});
  fs.mkdirSync(appDir, {recursive: true});
  run('unzip', ['-q', zip, '-d', appDir]);
  fs.renameSync(path.join(appDir, 'electron'), path.join(appDir, 'aadhi'));
  stageApp(path.join(appDir, 'resources'));
  fs.copyFileSync(path.join(root, 'assets', 'icon.png'), path.join(appDir, 'aadhi.png'));
  const desktopEntry = (exec, icon) => [
    '[Desktop Entry]', 'Name=Aadhi', 'Comment=AI workspace, AI browser and MCP hub', `Exec=${exec} %U`, `Icon=${icon}`,
    'Terminal=false', 'Type=Application', 'Categories=Development;Network;Office;', 'StartupWMClass=Aadhi', 'MimeType=x-scheme-handler/aadhi;', '',
  ].join('\n');
  fs.writeFileSync(path.join(appDir, 'aadhi.desktop'), desktopEntry('aadhi', 'aadhi'));
  fs.writeFileSync(path.join(appDir, 'README-LINUX.txt'), [
    `Aadhi ${pkg.version} for Linux (x64)`, '',
    'Run ./aadhi from this folder.',
    'If it exits with a sandbox error (Ubuntu 24.04 and later restrict user namespaces), either install the .deb package',
    'from the same download page, or run once:  sudo chown root chrome-sandbox && sudo chmod 4755 chrome-sandbox', '',
  ].join('\n'));

  const tarball = path.join(out, `Aadhi-${pkg.version}-linux-x64.tar.gz`);
  fs.rmSync(tarball, {force: true});
  run('tar', ['-czf', tarball, '-C', dir, 'Aadhi']);

  // Debian / Ubuntu package
  const deb = path.join(out, 'deb');
  fs.rmSync(deb, {recursive: true, force: true});
  fs.mkdirSync(path.join(deb, 'DEBIAN'), {recursive: true});
  fs.mkdirSync(path.join(deb, 'opt'), {recursive: true});
  fs.cpSync(appDir, path.join(deb, 'opt', 'Aadhi'), {recursive: true, verbatimSymlinks: true});
  fs.mkdirSync(path.join(deb, 'usr', 'bin'), {recursive: true});
  fs.symlinkSync('/opt/Aadhi/aadhi', path.join(deb, 'usr', 'bin', 'aadhi'));
  fs.mkdirSync(path.join(deb, 'usr', 'share', 'applications'), {recursive: true});
  fs.writeFileSync(path.join(deb, 'usr', 'share', 'applications', 'aadhi.desktop'), desktopEntry('/opt/Aadhi/aadhi', 'aadhi'));
  const icons = path.join(deb, 'usr', 'share', 'icons', 'hicolor', '512x512', 'apps');
  fs.mkdirSync(icons, {recursive: true});
  fs.copyFileSync(path.join(root, 'assets', 'icon.png'), path.join(icons, 'aadhi.png'));
  const size = Number(execFileSync('du', ['-sk', path.join(deb, 'opt')]).toString().split(/\s/)[0]);
  fs.writeFileSync(path.join(deb, 'DEBIAN', 'control'), [
    'Package: aadhi', `Version: ${pkg.version}`, 'Section: devel', 'Priority: optional', 'Architecture: amd64',
    `Maintainer: ${COMPANY} <support@aadhi.io>`, `Installed-Size: ${size}`,
    'Depends: libgtk-3-0 | libgtk-3-0t64, libnss3, libxss1, libasound2 | libasound2t64, libgbm1, libsecret-1-0, xdg-utils',
    'Homepage: https://aadhi.io', 'Description: Aadhi Desktop', ' AI workspace, AI-first browser, agents and MCP connector hub.', '',
  ].join('\n'));
  const postinst = path.join(deb, 'DEBIAN', 'postinst');
  fs.writeFileSync(postinst, '#!/bin/sh\nset -e\nchown root:root /opt/Aadhi/chrome-sandbox\nchmod 4755 /opt/Aadhi/chrome-sandbox\nupdate-desktop-database -q /usr/share/applications 2>/dev/null || true\n');
  fs.chmodSync(postinst, 0o755);
  const debFile = path.join(out, `aadhi_${pkg.version}_amd64.deb`);
  fs.rmSync(debFile, {force: true});
  run('dpkg-deb', ['--root-owner-group', '-Zxz', '--build', deb, debFile]);
  console.log('Built', tarball, 'and', debFile);
}

async function main() {
  const [target, arch] = process.argv.slice(2);
  if (target === 'linux') return linux();
  if (target === 'mac') {
    for (const a of arch ? [arch] : ['arm64', 'x64']) await mac(a);
    return;
  }
  throw new Error('Usage: package-unix.js linux | mac [arm64|x64]');
}

main().catch(error => { console.error(error); process.exit(1); });
