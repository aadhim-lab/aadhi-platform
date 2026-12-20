'use strict';
// Builds the Windows x64 app folder, a portable zip and the NSIS installer.
// Runs on Linux or Windows. Needs: network access to GitHub releases (Electron),
// makensis (NSIS 3) on PATH, and `zip` for the portable archive.
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const ResEdit = require('resedit');
const PE = require('pe-library');

const root = path.join(__dirname, '..');
const pkg = require(path.join(root, 'package.json'));
const electronVersion = require(path.join(root, 'node_modules/electron/package.json')).version;
const out = path.join(root, 'build');
const appDir = path.join(out, 'win-unpacked');
const cache = path.join(out, 'cache');
const zipName = `electron-v${electronVersion}-win32-x64.zip`;
const run = (cmd, args, opts = {}) => execFileSync(cmd, args, {stdio: 'inherit', ...opts});

async function download() {
  fs.mkdirSync(cache, {recursive: true});
  const file = path.join(cache, zipName);
  if (fs.existsSync(file)) return file;
  const url = `https://github.com/electron/electron/releases/download/v${electronVersion}/${zipName}`;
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

function patchExe(exe) {
  const data = fs.readFileSync(exe);
  const executable = PE.NtExecutable.from(data);
  const res = PE.NtExecutableResource.from(executable);
  const iconFile = ResEdit.Data.IconFile.from(fs.readFileSync(path.join(root, 'assets/icon.ico')));
  ResEdit.Resource.IconGroupEntry.replaceIconsForResource(res.entries, 1, 1033, iconFile.icons.map(item => item.data));
  const [version] = ResEdit.Resource.VersionInfo.fromEntries(res.entries);
  const [major, minor, patch] = pkg.version.split('.').map(Number);
  version.setFileVersion(major, minor, patch, 0, 1033);
  version.setProductVersion(major, minor, patch, 0, 1033);
  version.setStringValues({lang: 1033, codepage: 1200}, {
    FileDescription: 'Aadhi', ProductName: 'Aadhi', CompanyName: 'Ekam Inno Labs Private Limited',
    InternalName: 'Aadhi', OriginalFilename: 'Aadhi.exe', LegalCopyright: `© ${new Date().getFullYear()} Ekam Inno Labs Private Limited`,
    FileVersion: pkg.version, ProductVersion: pkg.version,
  });
  version.outputToResourceEntries(res.entries);
  res.outputResource(executable);
  fs.writeFileSync(exe, Buffer.from(executable.generate()));
}

async function main() {
  const zip = await download();
  fs.rmSync(appDir, {recursive: true, force: true});
  fs.mkdirSync(appDir, {recursive: true});
  run('unzip', ['-q', zip, '-d', appDir]);
  fs.renameSync(path.join(appDir, 'electron.exe'), path.join(appDir, 'Aadhi.exe'));
  patchExe(path.join(appDir, 'Aadhi.exe'));
  fs.rmSync(path.join(appDir, 'resources', 'default_app.asar'), {force: true});

  // Application files and production dependencies only.
  const app = path.join(appDir, 'resources', 'app');
  fs.mkdirSync(app, {recursive: true});
  const manifest = {name: pkg.name, productName: pkg.productName, version: pkg.version, description: pkg.description, main: pkg.main, dependencies: pkg.dependencies};
  fs.writeFileSync(path.join(app, 'package.json'), JSON.stringify(manifest, null, 2));
  fs.copyFileSync(path.join(root, 'package-lock.json'), path.join(app, 'package-lock.json'));
  for (const dir of ['src/main', 'dist', 'assets']) fs.cpSync(path.join(root, dir), path.join(app, dir), {recursive: true});
  run('npm', ['ci', '--omit=dev', '--ignore-scripts', '--no-audit', '--no-fund'], {cwd: app});
  fs.rmSync(path.join(app, 'package-lock.json'));

  const portable = path.join(out, `Aadhi-${pkg.version}-win-x64-portable.zip`);
  fs.rmSync(portable, {force: true});
  run('zip', ['-qr', portable, '.'], {cwd: appDir});

  const nsis = path.join(root, 'installer', 'aadhi-setup.nsi');
  run('makensis', ['-V2', `-DPRODUCT_VERSION=${pkg.version}`, `-DAPP_DIR=${appDir}`, `-DOUT_FILE=${path.join(out, `Aadhi-Setup-${pkg.version}.exe`)}`,
    `-DICON=${path.join(root, 'assets/icon.ico')}`, nsis]);
  console.log('Built', path.join(out, `Aadhi-Setup-${pkg.version}.exe`), 'and', portable);
}

main().catch(error => { console.error(error); process.exit(1); });
