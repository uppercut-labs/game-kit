#!/usr/bin/env node
// Release npm packages from this repository.
//
//   node tools/release.mjs <package> [<package> ...] [--draft]
//
// <package> is a folder name under packages/. For each one this packs the tarball, runs the release gate on it
// and creates the GitHub release <package>@<version> with the tarball attached. Publishing that release starts
// .github/workflows/publish.yml, which uploads the tarball to npm with no token and no approval. The command
// then waits until npm serves the same bytes. --draft stops at a draft release, which uploads nothing.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const draft = args.includes('--draft');
const folders = args.filter((arg) => arg !== '--draft');
const NPM_WAIT_MS = 10 * 60_000;
/** The package that holds every module, named after the repository. */
const kit = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8')).name;

function run(command, commandArgs, { capture = false } = {}) {
  // npm is a .cmd file on Windows, which spawn only starts through a shell.
  const shell = process.platform === 'win32' && command === 'npm';
  const result = spawnSync(command, commandArgs, { cwd: root, shell, encoding: 'utf8', stdio: capture ? ['ignore', 'pipe', 'inherit'] : 'inherit' });
  if (result.status !== 0) throw new Error(`${command} ${commandArgs.join(' ')} failed`);
  return capture ? result.stdout.trim() : '';
}

async function publishedShasum(name, version) {
  const response = await fetch(`https://registry.npmjs.org/${name.replace('/', '%2f')}`, { cache: 'no-store' });
  if (!response.ok) throw new Error(`npm answered ${response.status} for ${name}; a new npm name needs the owner, see RELEASING.md`);
  return (await response.json()).versions[version]?.dist.shasum ?? null;
}

async function waitForNpm({ name, version, shasum }) {
  for (const deadline = Date.now() + NPM_WAIT_MS; Date.now() < deadline; await sleep(10_000)) {
    const published = await publishedShasum(name, version);
    if (published === shasum) return console.log(`${name}@${version} is on npm and matches the gated tarball.`);
    if (published) throw new Error(`${name}@${version} on npm (${published}) is not the gated tarball (${shasum})`);
  }
  throw new Error(`${name}@${version} did not reach npm in ${NPM_WAIT_MS / 60_000} minutes; read the "Publish to npm" run on GitHub and re-run it`);
}

if (!folders.length) throw new Error('Name at least one package folder, for example: node tools/release.mjs static-file-server');
if (!folders.includes(kit)) throw new Error(`Release ${kit} too, because it carries a copy of every module: node tools/release.mjs ${folders.join(' ')} ${kit}`);
if (run('git', ['status', '--porcelain'], { capture: true })) throw new Error('The working tree is not clean.');
run('git', ['fetch', '--quiet', 'origin', 'main']);
const commit = run('git', ['rev-parse', 'HEAD'], { capture: true });
run('git', ['merge-base', '--is-ancestor', commit, 'origin/main']);

const packages = folders.map((folder) => ({ folder, ...JSON.parse(readFileSync(join(root, 'packages', folder, 'package.json'), 'utf8')) }));
for (const { name, version, private: isPrivate } of packages) {
  if (isPrivate) throw new Error(`${name} has no npm name of its own; it ships in ${kit}, so release only ${kit}`);
  if (await publishedShasum(name, version)) throw new Error(`${name}@${version} is already on npm; bump its version first`);
}

run('npm', ['run', 'check']);
mkdirSync(join(root, 'dist-pack'), { recursive: true });
for (const { folder, name, version } of packages) {
  const [{ filename }] = JSON.parse(run('npm', ['pack', '--json', '--workspace', `packages/${folder}`, '--pack-destination', 'dist-pack'], { capture: true }));
  const tarball = join('dist-pack', filename);
  run(process.platform === 'win32' ? 'python' : 'python3', ['tools/release_gate.py', '--artifact', tarball]);
  const tag = `${folder}@${version}`;
  run('gh', ['release', 'create', tag, tarball, '--target', commit, '--title', `${folder} ${version}`, '--notes', `\`npm install ${name}@${version}\``, ...(draft ? ['--draft'] : [])]);
  const shasum = createHash('sha1').update(readFileSync(join(root, tarball))).digest('hex');
  if (!draft) await waitForNpm({ name, version, shasum });
}
