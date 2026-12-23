import { spawnSync } from 'node:child_process';
import { mkdtemp, readFile, readdir, rm, stat, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, describe, expect, it } from 'vitest';
import type { OperationContext, OperationResult } from '@uppercut-labs/cappy-adapter';
import { type FlycastScriptRun, createFlycastRenderer, luaValue, readFlycastEnv, runFlycastScript } from '../src/index.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const fakeFlycast = path.join(here, 'fake-flycast.mjs');

/** A Lua 5.3 or later: `LUA`, or the first of the usual names on PATH. */
const lua = [process.env.LUA, 'lua5.4', 'lua-5.4', 'lua'].find((name) => {
  if (name === undefined || name === '') return false;
  const probe = spawnSync(name, ['-e', 'assert(string.pack)'], { stdio: 'ignore' });
  return probe.status === 0;
});

const folders: string[] = [];
afterEach(async () => {
  for (const folder of folders.splice(0)) await rm(folder, { recursive: true, force: true });
});
async function scratch(): Promise<string> {
  const folder = await mkdtemp(path.join(os.tmpdir(), 'flycast-driver-'));
  folders.push(folder);
  return folder;
}

interface Rig {
  folder: string;
  run: FlycastScriptRun;
  calls: () => Promise<string[]>;
}

/** A run of `body` as the game script, against the fake Flycast. `body` sees `driver` and `params`. */
async function rig(body: string, env: Record<string, string> = {}): Promise<Rig> {
  const folder = await scratch();
  const script = path.join(folder, 'scenario.lua');
  const content = path.join(folder, 'game.gdi');
  const log = path.join(folder, 'calls.log');
  await writeFile(script, `local driver, params = ...\n${body}\n`);
  await writeFile(content, 'DISC');
  await writeFile(path.join(folder, 'flycast'), 'EXE');
  return {
    folder,
    run: {
      flycast: {
        executable: path.join(folder, 'flycast'),
        content: [content],
        wrapper: [process.execPath, fakeFlycast],
        env: { FAKE_LUA: lua ?? '', STUB_LOG: log, ...env },
      },
      script,
      runDir: path.join(folder, 'run'),
      exitGraceMs: 2_000,
      timeoutMs: 20_000,
    },
    calls: async () => (await readFile(log, 'utf8')).split(/\r?\n/).filter(Boolean),
  };
}

describe('luaValue', () => {
  it('writes literals Lua reads back unchanged', () => {
    expect(luaValue({ name: 'a "b"\n', list: [1, -2.5, true, null], skip: undefined })).toBe(
      '{["name"] = "a \\034b\\034\\010", ["list"] = {1, -2.5, true, nil}}',
    );
    expect(() => luaValue(Number.NaN)).toThrow(TypeError);
  });
});

describe('readFlycastEnv', () => {
  it('takes the machine paths from the environment and names the one that is missing', () => {
    const env = { FLYCAST_BIN: 'flycast', FLYCAST_CONTENT: 'game.gdi', FLYCAST_WORK_DIR: 'work' };
    expect(readFlycastEnv(env)).toEqual({ executable: 'flycast', content: 'game.gdi', workDir: 'work' });
    expect(() => readFlycastEnv({ ...env, FLYCAST_CONTENT: '' })).toThrow('set FLYCAST_CONTENT');
  });
});

describe.skipIf(lua === undefined)('the driver under Lua with a stubbed flycast table', () => {
  it('presses the pad, releases it on time and writes full trigger pulls', async () => {
    const { run, calls } = await rig(`
      local BTN = driver.BTN
      driver:attach(function(d)
        if d.frame == 1 then d:press(BTN.START, 3, { lt = 255, rt = 100 }) end
        if d.frame == 10 then d:setStick(12000, -12000) end
        if d.frame == 11 then d:finish() end
      end)`);
    const result = await runFlycastScript(run);

    const input = (await calls()).filter((line) => /^(press|release|axis)/.test(line));
    expect(input.slice(0, 7)).toEqual(['axis 1 5 65535', 'axis 1 6 25700', 'press 1 8', 'release 1 8', 'axis 1 5 0', 'axis 1 6 0', 'axis 1 1 12000']);
    expect(input).toContain('axis 1 2 -12000');
    expect(result).toMatchObject({ vblanks: 11, shots: [], movieFrames: 0, exitForced: false });
  });

  it('takes stills, reads memory in chunks and dumps the framebuffer', async () => {
    const { run, calls } = await rig(`
      driver:attach(function(d)
        assert(d:readFloat(0x8C000010) == 1.5)
        local words = d:readWords(0x8C000000, 0x4001)
        assert(#words == 0x4001 and words[0x4001] == 0)
        d:dumpMemory("ram.bin", 0x8C000000, 0x10004)
        d:dumpFramebuffer("fb.bin")
        d:screenshot("title.png", "title \\"one\\"")
        d:finish()
      end)`);
    const result = await runFlycastScript(run);

    expect(result.shots).toEqual([{ file: path.join(result.outDir, 'title.png'), tag: 'title "one"', frame: 1 }]);
    const chunks = (await calls()).filter((line) => line.startsWith('readTable32'));
    expect(chunks[0]).toBe(`readTable32 ${0x8c000000} ${0x4000}`);
    expect(chunks[1]).toBe(`readTable32 ${0x8c010000} 1`);
    expect((await stat(path.join(result.outDir, 'ram.bin'))).size).toBe(0x10004);
    expect((await stat(path.join(result.outDir, 'fb.bin'))).size).toBe(320 * 4 * 4);
    expect(JSON.parse(await readFile(path.join(result.outDir, 'framebuffers.jsonl'), 'utf8'))).toMatchObject({
      file: 'fb.bin', words_per_line: 320, lines: 4, stride_words: 320, fb_r_sof1: 0x200000,
    });
  });

  it.each([
    [60, 60],
    [30, 30],
    [24, 24],
  ])('records %i fps as %i frames from one second of vblanks', async (frameRate, frames) => {
    const { folder, run } = await rig(`
      driver:attach(function(d)
        if d.frame == 1 then d:startAudio() end
        d:movieFrame()
        if d.frame == 60 then d:finish() end
      end)`);
    const directory = path.join(folder, 'movie');
    const result = await runFlycastScript({ ...run, movie: { directory, frameRate } });

    expect(result.movieFrames).toBe(frames);
    expect(result.audioPath).toBe(path.join(directory, 'frame.wav'));
    const written = (await readdir(directory)).filter((name) => name.endsWith('.png')).sort();
    expect(written).toHaveLength(frames);
    expect(written.at(-1)).toBe(`frame${String(frames - 1).padStart(8, '0')}.png`);
  });

  it('marks events on the movie frames that show them', async () => {
    const { folder, run } = await rig(`
      driver:attach(function(d)
        if d.frame == 3 then d:event("before") end
        d:movieFrame()
        if d.frame == 3 then d:event("after", { who = "beat", hits = 2, list = { 1, 2.5 } }) end
        if d.frame == 4 then d:event("between") end
        if d.frame == 8 then d:finish() end
      end)`);
    const result = await runFlycastScript({ ...run, movie: { directory: path.join(folder, 'movie'), frameRate: 30 } });

    expect(result.events).toEqual([
      { name: 'before', vblank: 3, movieFrame: 1 },
      { name: 'after', vblank: 3, movieFrame: 1, payload: { hits: 2, list: [1, 2.5], who: 'beat' } },
      { name: 'between', vblank: 4, movieFrame: 2 },
    ]);
  });

  it('lists events without a movie frame in a run with no movie, and refuses a payload JSON cannot hold', async () => {
    const plain = await rig(`driver:attach(function(d) d:event("start", "text"); d:finish() end)`);
    expect((await runFlycastScript(plain.run)).events).toEqual([{ name: 'start', vblank: 1, payload: 'text' }]);
    const bad = await rig(`driver:attach(function(d) d:event("odd", { [1] = 1, x = 2 }) end)`);
    await expect(runFlycastScript(bad.run)).rejects.toMatchObject({ code: 'FLYCAST_SCRIPT_FAILED', message: expect.stringMatching(/not strings/) });
  });

  it('reads symbol addresses from a GNU ld map file and refuses a missing or duplicated name', async () => {
    const map = [
      'Memory Configuration',
      '',
      ' .text          0x8c010000     0x2000 build/main.o',
      '                0x8c010000                _main',
      '                0x8c012340                _studio',
      '                0x8c012340                _studio',
      ' .bss           0x8c400000      0x100 build/state.o',
      '                0x8c400010                _tasks',
      '                0x8c400020                _twice',
      '                0x8c400024                _twice',
      '                0x00000000                _ignored = 0x10',
      '',
    ].join('\n');
    const script = (names: string) => `
      driver:attach(function(d)
        local found = d:symbols(params.map, { ${names} })
        d:event("symbols", found)
        d:finish()
      end)`;
    const good = await rig(script(`"_studio", "_tasks"`));
    await writeFile(path.join(good.folder, 'game.map'), map);
    const result = await runFlycastScript({ ...good.run, params: { map: path.join(good.folder, 'game.map') } });
    expect(result.events[0]?.payload).toEqual({ _studio: 0x8c012340, _tasks: 0x8c400010 });

    for (const [names, message] of [
      [`"_missing"`, /has no symbol _missing/],
      [`"_twice"`, /lists _twice at 0x8c400020 and 0x8c400024/],
      [`"_ignored"`, /has no symbol _ignored/],
    ] as const) {
      const bad = await rig(script(names));
      await writeFile(path.join(bad.folder, 'game.map'), map);
      await expect(runFlycastScript({ ...bad.run, params: { map: path.join(bad.folder, 'game.map') } })).rejects.toMatchObject({
        code: 'FLYCAST_SCRIPT_FAILED',
        message: expect.stringMatching(message),
      });
    }
  });

  it('stops a Flycast that hangs after the script ended and still returns the capture', async () => {
    const { run } = await rig(`driver:attach(function(d) d:screenshot("a.png"); d:finish() end)`, { FAKE_HANG: '1' });
    const result = await runFlycastScript({ ...run, exitGraceMs: 300 });
    expect(result.exitForced).toBe(true);
    expect(result.shots).toHaveLength(1);
  });

  it.each<[string, string, Record<string, string>, string, RegExp]>([
    ['an error in the script', `driver:attach(function() error("boom") end)`, {}, 'FLYCAST_SCRIPT_FAILED', /boom/],
    ['an error while loading', `error("bad load")`, {}, 'FLYCAST_SCRIPT_FAILED', /bad load/],
    ['a script that never attaches', ``, {}, 'FLYCAST_SCRIPT_FAILED', /never called driver:attach/],
    ['a frame below the render height', `driver:attach(function(d) d:screenshot("a.png") end)`, { STUB_HEIGHT: '480' }, 'FLYCAST_SCRIPT_FAILED', /480 pixels high/],
    ['a build with no screenshot API', `driver:attach(function(d) d:screenshot("a.png") end)`, { STUB_PLAIN: '1' }, 'FLYCAST_SCRIPT_FAILED', /cannot capture from Lua/],
    ['a Flycast that dies first', ``, { FAKE_CRASH: '1' }, 'FLYCAST_EXITED', /exited with 9.*renderer lost/s],
  ])('fails on %s', async (_name, body, env, code, message) => {
    const { run } = await rig(body, env);
    await expect(runFlycastScript(run)).rejects.toMatchObject({ code, message: expect.stringMatching(message) });
  });

  it('fails a script that runs past its vblank limit', async () => {
    const { run } = await rig(`driver:attach(function() end)`);
    await expect(runFlycastScript({ ...run, maxVblanks: 20 })).rejects.toThrow('did not finish within 20 vblanks');
  });

  it('cancels a run and stops Flycast', async () => {
    const { run } = await rig(`driver:attach(function() end)`, { FAKE_HANG: '1', STUB_VBLANKS: '5' });
    const cancel = new AbortController();
    setTimeout(() => cancel.abort(), 500);
    await expect(runFlycastScript(run, { signal: cancel.signal })).rejects.toMatchObject({ code: 'OPERATION_CANCELLED' });
  });

  it('renders a Cappy frame-exact scenario into the movie folder', async () => {
    const { folder, run } = await rig(`
      driver:attach(function(d)
        local frame = d:movieFrame()
        if frame == 2 then d:event("GOAL", { player = 1 }) end
        if frame == params.frames - 1 then d:finish() end
      end)`);
    const directory = await scratch();
    const renderer = createFlycastRenderer({
      scenarios: [{ id: 'clip', name: 'Clip' }],
      workDir: path.join(folder, 'work'),
      argv: ['--movie-dir', directory],
      env: { CAPPY_FRAME_RATE: '60' },
      job: (request) => ({ flycast: run.flycast, script: run.script, params: { frames: request.scenario.parameters.frames as number } }),
    });
    const operation = await renderer.handler.prepareScenario!({ op: 'op-1', scenario: 'clip', parameters: { frames: 6 }, presentation: undefined } as never);
    const events: unknown[][] = [];
    const context = {
      op: 'op-1',
      signal: new AbortController().signal,
      started: () => true,
      event: (...args: unknown[]) => events.push(args),
    } as unknown as OperationContext;
    const outcome = (await operation.start!(context)) as OperationResult;

    expect(outcome.result).toMatchObject({ frames: 6, vblanks: 6, exitForced: false });
    expect(events).toEqual([['GOAL', (2 * 1000) / 60, { player: 1 }, { fields: { frame: 2 } }]]);
    expect((await readdir(directory)).sort()).toEqual([0, 1, 2, 3, 4, 5].map((n) => `frame0000000${n}.png`));
    expect(renderer.capabilities).toContain('frame_exact');
  });
});
