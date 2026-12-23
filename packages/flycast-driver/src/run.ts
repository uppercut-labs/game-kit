import { existsSync } from 'node:fs';
import { mkdir, open, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { CappyAdapterError, type ExitInfo, MOVIE_AUDIO_NAME, ProcessSupervisor } from '@uppercut-labs/cappy-adapter';
import { type FlycastOptions, flycastOptions, prepareLaunch } from '@uppercut-labs/emulator-session';
import { type LuaValue, luaValue } from './lua-value.js';

/** The Lua driver that ships with this package. */
export const DRIVER_LUA: string = fileURLToPath(new URL('../lua/flycast_driver.lua', import.meta.url));

// Flycast can round an upscaled frame a few pixels short of the requested height.
const HEIGHT_TOLERANCE = 4;
const POLL_MS = 100;
const PNG_SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

export interface FlycastScriptRun {
  /** How to start Flycast. The run folder and the Lua entry script are filled in here. */
  flycast: Omit<FlycastOptions, 'profileDir' | 'luaFile'>;
  /** Your Lua script. It receives the driver and `params` as `...` and must call `driver:attach(tick)`. */
  script: string;
  /** The folder for this run: Flycast's own folder goes in `profile/`, the script's output in `out/`. */
  runDir: string;
  /** Passed to the script. */
  params?: LuaValue;
  /** Where `driver:movieFrame()` writes frames, and at what rate. `vblankHz` defaults to 60. */
  movie?: { directory: string; frameRate: number; vblankHz?: number };
  /** Fail a script that has not finished after this many vblanks. Defaults to 36000 (10 minutes of console time). */
  maxVblanks?: number;
  /** Stop Flycast after this long. Defaults to 300000. */
  timeoutMs?: number;
  /** How long Flycast has to close by itself after the script ends. Defaults to 15000. */
  exitGraceMs?: number;
}

export interface FlycastShot {
  file: string;
  tag: string;
  /** The vblank it was taken on, counted from the start of the script. */
  frame: number;
}

export interface FlycastEvent {
  name: string;
  /** The vblank it was marked on, counted from the start of the script. */
  vblank: number;
  /** The first movie frame that shows it, in a run with a movie. */
  movieFrame?: number;
  payload?: unknown;
}

export interface FlycastRunResult {
  outDir: string;
  /** The stills `driver:screenshot` took, in order. */
  shots: FlycastShot[];
  /** What the script marked with `driver:event`, in order. */
  events: FlycastEvent[];
  vblanks: number;
  movieFrames: number;
  /** The movie's `frame.wav`, when the script recorded one. */
  audioPath?: string;
  /** True when Flycast did not close by itself after the script ended and was stopped. */
  exitForced: boolean;
}

interface DoneFlag {
  vblanks: number;
  shots: number;
  events: number;
  movieFrames: number;
  movieAudio: boolean;
}

export interface RunControls {
  signal?: AbortSignal;
  /** Owns the Flycast process. Defaults to a new one. */
  supervisor?: ProcessSupervisor;
}

function entryScript(job: LuaValue, script: string): string {
  return [
    '-- Written by flycast-driver for one run.',
    `local Driver = dofile(${luaValue(DRIVER_LUA)})`,
    `local job = ${luaValue(job)}`,
    'local driver = Driver.new(job)',
    'local ok, message = xpcall(function()',
    `  assert(loadfile(${luaValue(script)}))(driver, job.params)`,
    '  assert(driver.attached, "the script never called driver:attach")',
    'end, debug.traceback)',
    'if not ok then driver:fail(message) end',
    '',
  ].join('\n');
}

async function pngHeight(file: string): Promise<number> {
  const head = Buffer.alloc(24);
  const handle = await open(file, 'r');
  try {
    const { bytesRead } = await handle.read(head, 0, head.length, 0);
    if (bytesRead < head.length || !head.subarray(0, 8).equals(PNG_SIGNATURE)) return 0;
    return head.readUInt32BE(20);
  } finally {
    await handle.close();
  }
}

async function readShots(outDir: string, expected: number, minHeight: number): Promise<FlycastShot[]> {
  const lines = (await readFile(path.join(outDir, 'frames.jsonl'), 'utf8')).split('\n').filter(Boolean);
  if (lines.length !== expected) {
    throw new CappyAdapterError('FLYCAST_CAPTURE_INCOMPLETE', `the script took ${expected} screenshots and ${lines.length} are listed`);
  }
  const shots: FlycastShot[] = [];
  for (const line of lines) {
    const entry = JSON.parse(line) as { frame: number; file: string; tag: string };
    const file = path.join(outDir, entry.file);
    const height = await pngHeight(file).catch(() => 0);
    if (height < Math.max(minHeight, 1)) {
      throw new CappyAdapterError('FLYCAST_CAPTURE_INCOMPLETE', `${file} is missing, not a PNG, or less than ${minHeight} pixels high`);
    }
    shots.push({ file, tag: entry.tag, frame: entry.frame });
  }
  return shots;
}

async function readEvents(outDir: string, expected: number): Promise<FlycastEvent[]> {
  const text = await readFile(path.join(outDir, 'events.jsonl'), 'utf8').catch(() => '');
  const events = text.split('\n').filter(Boolean).map((line) => JSON.parse(line) as FlycastEvent);
  if (events.length !== expected) {
    throw new CappyAdapterError('FLYCAST_CAPTURE_INCOMPLETE', `the script marked ${expected} events and ${events.length} are listed`);
  }
  return events;
}

/** Waits for the script's flag, then for Flycast to close, and stops it when it does not. */
async function waitForScript(exit: Promise<ExitInfo>, outDir: string, graceMs: number, stop: AbortController): Promise<{ info: ExitInfo; forced: boolean }> {
  let info: ExitInfo | undefined;
  void exit.then((value) => {
    info = value;
  });
  const flagged = (): boolean => existsSync(path.join(outDir, 'done.flag')) || existsSync(path.join(outDir, 'err.flag'));
  const pause = async (ms: number): Promise<void> => {
    const timer = new AbortController();
    await Promise.race([exit, sleep(ms, undefined, { signal: timer.signal }).catch(() => undefined)]);
    timer.abort();
  };
  while (info === undefined && !flagged()) await pause(POLL_MS);
  if (info === undefined) await pause(graceMs);
  const forced = info === undefined;
  if (forced) stop.abort();
  return { info: await exit, forced };
}

/**
 * Runs one Lua script in Flycast and returns what it captured. Flycast is started muted in its own folder, watched for
 * the script's `done.flag` or `err.flag`, and stopped with its process tree if it outlives the script or the timeout.
 *
 * Throws `CappyAdapterError`: `FLYCAST_SCRIPT_FAILED` with the script's error, `FLYCAST_EXITED` when Flycast closed
 * before the script finished, `FLYCAST_CAPTURE_INCOMPLETE`, `OPERATION_TIMEOUT` or `OPERATION_CANCELLED`.
 */
export async function runFlycastScript(run: FlycastScriptRun, controls: RunControls = {}): Promise<FlycastRunResult> {
  const runDir = path.resolve(run.runDir);
  const outDir = path.join(runDir, 'out');
  const script = path.resolve(run.script);
  const height = run.flycast.internalHeight ?? (run.flycast.emulateFramebuffer === true ? 480 : 1920);
  const minHeight = height - HEIGHT_TOLERANCE;
  const vblankHz = run.movie?.vblankHz ?? 60;
  if (run.movie !== undefined && !(run.movie.frameRate > 0 && run.movie.frameRate <= vblankHz)) {
    throw new CappyAdapterError('FRAME_RATE_INVALID', `a movie at ${run.movie.frameRate} fps cannot come from ${vblankHz} vblanks a second`);
  }
  if (!existsSync(script)) throw new CappyAdapterError('FLYCAST_SCRIPT_FAILED', `script not found: ${script}`);

  await mkdir(outDir, { recursive: true });
  for (const name of ['done.flag', 'err.flag', 'frames.jsonl', 'events.jsonl', 'framebuffers.jsonl']) await rm(path.join(outDir, name), { force: true });
  if (run.movie !== undefined) await mkdir(run.movie.directory, { recursive: true });

  const entry = path.join(runDir, 'flycast_driver_entry.lua');
  const job: LuaValue = {
    out_dir: outDir,
    min_height: minHeight,
    max_vblanks: run.maxVblanks ?? 36_000,
    params: run.params,
    ...(run.movie === undefined ? {} : { movie_dir: path.resolve(run.movie.directory), frame_rate: run.movie.frameRate, vblank_hz: vblankHz }),
  };
  await writeFile(entry, entryScript(job, script), 'utf8');

  const plan = await prepareLaunch(
    flycastOptions({ ...run.flycast, internalHeight: height, profileDir: path.join(runDir, 'profile'), luaFile: entry }),
  );

  const stop = new AbortController();
  const signal = controls.signal === undefined ? stop.signal : AbortSignal.any([controls.signal, stop.signal]);
  const supervisor = controls.supervisor ?? new ProcessSupervisor();
  const managed = supervisor.start(plan.executable, plan.argv, {
    ...(plan.cwd === undefined ? {} : { cwd: plan.cwd }),
    env: plan.env as NodeJS.ProcessEnv,
    signal,
    timeoutMs: run.timeoutMs ?? 300_000,
    graceMs: 500,
  });
  const { info, forced } = await waitForScript(managed.exit, outDir, run.exitGraceMs ?? 15_000, stop);
  if (controls.signal?.aborted === true) throw new CappyAdapterError('OPERATION_CANCELLED', 'the Flycast run was cancelled');

  const errFlag = path.join(outDir, 'err.flag');
  if (existsSync(errFlag)) throw new CappyAdapterError('FLYCAST_SCRIPT_FAILED', await readFile(errFlag, 'utf8'));
  const doneFlag = path.join(outDir, 'done.flag');
  if (!existsSync(doneFlag)) {
    if (info.error !== undefined) throw info.error;
    throw new CappyAdapterError(
      'FLYCAST_EXITED',
      `Flycast exited with ${info.code ?? info.signal} before the script finished: ${managed.output.tail(5)}`,
    );
  }
  // Stopping a finished run reports a cancel or a timeout; anything else means the process tree may still be there.
  const code = (info.error as { code?: unknown } | undefined)?.code;
  if (info.error !== undefined && code !== 'OPERATION_CANCELLED' && code !== 'OPERATION_TIMEOUT') throw info.error;

  const done = JSON.parse(await readFile(doneFlag, 'utf8')) as DoneFlag;
  return {
    outDir,
    shots: await readShots(outDir, done.shots, minHeight),
    events: await readEvents(outDir, done.events),
    vblanks: done.vblanks,
    movieFrames: done.movieFrames,
    ...(done.movieAudio && run.movie !== undefined ? { audioPath: path.join(run.movie.directory, MOVIE_AUDIO_NAME) } : {}),
    exitForced: forced,
  };
}
