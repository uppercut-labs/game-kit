import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const packageDir = fileURLToPath(new URL('..', import.meta.url));
const manifest = JSON.parse(readFileSync(`${packageDir}/package.json`, 'utf8')) as { name: string; exports: Record<string, string | Record<string, string>> };
const modules = Object.entries(manifest.exports).filter(([, target]) => typeof target === 'object').map(([subpath]) => subpath.replace('.', manifest.name));

describe('game-kit in one package', () => {
  it('lists every module in package.json and the README', () => {
    execFileSync(process.execPath, ['../../tools/build-kit.mjs', '--check'], { cwd: packageDir });
  });

  // Node resolves the package by its own name here, through the same exports map its users get.
  it.each(modules)('%s imports', (specifier) => {
    const names = execFileSync(process.execPath, ['--input-type=module', '-e', `console.log(Object.keys(await import(${JSON.stringify(specifier)})).length)`], { cwd: packageDir, encoding: 'utf8' });
    expect(Number(names)).toBeGreaterThan(0);
  }, 30_000);
});
