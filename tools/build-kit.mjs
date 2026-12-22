#!/usr/bin/env node
// Builds the one-package edition of this kit, @uppercut-labs/<kit>: every module under packages/ becomes a
// subpath of it, so a new module ships in the next version and never needs a new npm package name.
//
//   node tools/build-kit.mjs [--check]
//
// Run it after the modules are built. It copies their built files to packages/<kit>/modules/ and writes the
// `exports`, `bin`, peer dependencies and README table. --check only fails when those are out of date in Git.
import { cpSync, existsSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, posix } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const readJson = (path) => JSON.parse(readFileSync(path, 'utf8'));
const kit = readJson(join(root, 'package.json')).name;
const kitDir = join(root, 'packages', kit);
const SCOPE = '@uppercut-labs/';

const modules = readdirSync(join(root, 'packages')).sort()
  .filter((folder) => folder !== kit && existsSync(join(root, 'packages', folder, 'package.json')))
  .map((folder) => ({ folder, dir: join(root, 'packages', folder), manifest: readJson(join(root, 'packages', folder, 'package.json')) }));
const siblings = new Set(modules.map(({ manifest }) => manifest.name));

const inKit = (folder, path) => `./${posix.join('modules', folder, path)}`;
const moveTargets = (folder, target) => (typeof target === 'string' ? inKit(folder, target) : Object.fromEntries(Object.entries(target).map(([key, value]) => [key, moveTargets(folder, value)])));

const exports = {};
const bin = {};
const peers = {};
let node = 0;
for (const { folder, manifest } of modules) {
  if (manifest.name !== SCOPE + folder) throw new Error(`packages/${folder} is named ${manifest.name}; name it ${SCOPE}${folder}`);
  for (const [subpath, target] of Object.entries(manifest.exports)) exports[posix.join('./', folder, subpath).replace(/^/, './')] = moveTargets(folder, target);
  for (const [command, path] of Object.entries(manifest.bin ?? {})) bin[command] = inKit(folder, path);
  // Someone who installs the kit for one module should not download another module's libraries.
  for (const [name, range] of Object.entries({ ...manifest.dependencies, ...manifest.peerDependencies })) {
    if (siblings.has(name)) continue;
    // Ranges side by side mean "all of these". "||" inside one would change that.
    if (range.includes('||')) throw new Error(`packages/${folder} asks for ${name} ${range}; use a range without "||"`);
    peers[name] = [...new Set([...(peers[name]?.split(' ') ?? []), range])].sort().join(' ');
  }
  node = Math.max(node, Number(manifest.engines.node.match(/\d+/)[0]));
}

const manifestFile = join(kitDir, 'package.json');
const sorted = (object) => Object.fromEntries(Object.entries(object).sort(([a], [b]) => a.localeCompare(b)));
const manifest = {
  ...readJson(manifestFile),
  engines: { node: `>=${node}` },
  exports: { ...sorted(exports), './package.json': './package.json' },
  bin: sorted(bin),
  peerDependencies: sorted(peers),
  peerDependenciesMeta: Object.fromEntries(Object.keys(sorted(peers)).map((name) => [name, { optional: true }])),
};

const readmeFile = join(kitDir, 'README.md');
const START = '<!-- modules: written by tools/build-kit.mjs -->';
const END = '<!-- end of modules -->';
const [intro, , outro] = readFileSync(readmeFile, 'utf8').replaceAll('\r\n', '\n').split(new RegExp(`${START}|${END}`));
if (outro === undefined) throw new Error(`${readmeFile} needs the lines ${START} and ${END}`);
const table = ['| Import | What it does | Also install |', '| --- | --- | --- |', ...modules.map(({ folder, manifest: { description, dependencies, peerDependencies } }) => {
  const needs = Object.keys({ ...dependencies, ...peerDependencies }).filter((name) => !siblings.has(name)).map((name) => `\`${name}\``).join(', ');
  return `| [\`${SCOPE}${kit}/${folder}\`](https://github.com/uppercut-labs/${kit}/tree/main/packages/${folder}#readme) | ${description} | ${needs} |`;
})].join('\n');

const files = [[manifestFile, `${JSON.stringify(manifest, null, 2)}\n`], [readmeFile, `${intro}${START}\n${table}\n${END}${outro}`]];
if (process.argv.includes('--check')) {
  const stale = files.filter(([path, text]) => readFileSync(path, 'utf8').replaceAll('\r\n', '\n') !== text).map(([path]) => path);
  if (stale.length) throw new Error(`Out of date: ${stale.join(', ')}. Run npm run build and commit the result.`);
} else {
  for (const [path, text] of files) writeFileSync(path, text);
  rmSync(join(kitDir, 'modules'), { recursive: true, force: true });
  const siblingImport = new RegExp(`(['"])${SCOPE}(${modules.map(({ folder }) => folder).join('|')})(?=['"/])`, 'g');
  for (const { folder, dir, manifest: { files: shipped } } of modules) {
    for (const entry of shipped.filter((name) => !/^(README\.md|LICENSE)$/.test(name))) cpSync(join(dir, entry), join(kitDir, 'modules', folder, entry), { recursive: true });
    for (const entry of readdirSync(join(kitDir, 'modules', folder), { recursive: true })) {
      if (!/\.(js|d\.ts)$/.test(entry)) continue;
      const path = join(kitDir, 'modules', folder, entry);
      const text = readFileSync(path, 'utf8');
      const moved = text.replace(siblingImport, `$1${SCOPE}${kit}/$2`);
      if (moved !== text) writeFileSync(path, moved);
    }
  }
  console.log(`${SCOPE}${kit}: ${modules.length} modules, ${Object.keys(exports).length} imports, ${Object.keys(bin).length} commands`);
}
