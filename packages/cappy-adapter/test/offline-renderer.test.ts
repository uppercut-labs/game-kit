import { access, mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { createOfflineRenderer, FRAME_RATE_ENV, MOVIE_AUDIO_NAME, runAdapter, type OfflineRenderer, type OfflineRenderOutput, type OfflineRenderRequest } from '../src/index.js';
import { FakeController } from './fake-controller.js';

let folders: string[] = [];
let controllers: FakeController[] = [];
afterEach(async (): Promise<void> => {
  for (const controller of controllers.splice(0)) await controller.close();
  for (const directory of folders.splice(0)) await rm(directory, { recursive: true, force: true });
});

async function folder(): Promise<string> {
  const directory: string = await mkdtemp(path.join(tmpdir(), 'cappy-renderer-'));
  folders.push(directory);
  return directory;
}

type Rig = { readonly control: FakeController; readonly op: string; readonly session: Promise<number> };

async function prepare(renderer: OfflineRenderer): Promise<Rig> {
  let control: FakeController = await FakeController.listen({ extensionFields: ['frame'] });
  controllers.push(control);
  const session: Promise<number> = runAdapter({
    ...renderer,
    env: { CAPPY_ENDPOINT: control.endpoint, CAPPY_SESSION_TOKEN: control.token },
    adapter: { name: 'test-renderer', version: '1' },
    game: { id: 'test' },
    shouldHandleSignals: false,
  });
  await control.waitFor((message): boolean => message.type === 'scenarios');
  return { control, session, op: control.prepareScenario('clip') };
}
const scenarios = [{ id: 'clip', name: 'Clip' }] as const;

describe('offline renderer', (): void => {
  it('refuses a missing folder flag during prepare, before calling render', async (): Promise<void> => {
    const { control, op, session }: Rig = await prepare(createOfflineRenderer({
      scenarios, argv: [], env: {}, render(): never { throw new Error('must not render'); },
    }));
    await control.waitFor((message): boolean => message.type === 'failed');
    expect(control.of('failed', op)).toMatchObject([{ code: 'MOVIE_DIR_INVALID' }]);
    expect(control.of('ready', op)).toEqual([]);
    control.hangUp();
    expect(await session).toBe(0);
  });

  it('refuses a missing directory, a non-directory and a bad rate with the correct codes', async (): Promise<void> => {
    const directory: string = await folder();
    const plainFile: string = path.join(directory, 'plain.txt');
    await writeFile(plainFile, 'file');
    const cases: readonly { readonly path: string; readonly rate: string; readonly code: string }[] = [
      { path: path.join(directory, 'missing'), rate: '30', code: 'MOVIE_DIR_INVALID' },
      { path: plainFile, rate: '30', code: 'MOVIE_DIR_INVALID' },
      { path: directory, rate: '0', code: 'FRAME_RATE_INVALID' },
    ];
    for (const row of cases) {
      const { control, op, session }: Rig = await prepare(createOfflineRenderer({
        scenarios, argv: ['--movie-dir', row.path], env: { [FRAME_RATE_ENV]: row.rate }, render(): never { throw new Error('must not render'); },
      }));
      await control.waitFor((message): boolean => message.type === 'failed');
      expect(control.of('failed', op)).toMatchObject([{ code: row.code }]);
      control.hangUp();
      await session;
    }
  });

  it('runs the renderer, copies audio, and sends the exclusive end frame', { timeout: 60_000 }, async (): Promise<void> => {
    const directory: string = await folder();
    const source: string = path.join(directory, 'source.wav');
    await writeFile(source, 'WAV fixture');
    const { control, op, session }: Rig = await prepare(createOfflineRenderer({
      scenarios, argv: ['--movie-file', path.join(directory, 'frame.png')], env: { [FRAME_RATE_ENV]: '30' },
      async render(request: OfflineRenderRequest) {
        expect(request.movie.frameRate).toBe(30);
        const targets: readonly string[] = [0, 1].map((frame: number): string => request.framePath(frame));
        await request.run(process.execPath, ['-e', "for (const file of process.argv.slice(1)) require('fs').writeFileSync(file,'frame');", ...targets]);
        return { audioPath: source, result: { label: request.scenario.scenario.id } };
      },
    }));
    await control.waitFor((message): boolean => message.type === 'ready');
    control.start(op);
    await control.waitFor((message): boolean => message.type === 'completed', 45_000);
    expect(control.of('started', op)).toMatchObject([{ frame: 0 }]);
    expect(control.of('completed', op)).toMatchObject([{ frame: 2, result: { frames: 2, label: 'clip' } }]);
    expect(await readFile(path.join(directory, MOVIE_AUDIO_NAME), 'utf8')).toBe('WAV fixture');
    expect(control.violations).toEqual([]);
    control.hangUp();
    expect(await session).toBe(0);
  });

  /** Renders `frames` frames at 30 fps, returns `output` and waits for the operation to end. */
  async function renderOnce(frames: number, output: (directory: string) => OfflineRenderOutput): Promise<Rig> {
    const directory: string = await folder();
    const rig: Rig = await prepare(createOfflineRenderer({
      scenarios, argv: ['--movie-dir', directory], env: { [FRAME_RATE_ENV]: '30' },
      async render(request: OfflineRenderRequest): Promise<OfflineRenderOutput> {
        for (let frame: number = 0; frame < frames; frame += 1) await writeFile(request.framePath(frame), 'frame');
        return output(directory);
      },
    }));
    await rig.control.waitFor((message): boolean => message.type === 'ready');
    rig.control.start(rig.op);
    await rig.control.waitFor((message): boolean => message.type === 'completed' || message.type === 'failed');
    rig.control.hangUp();
    await rig.session;
    return rig;
  }

  it('sends the events between started and completed, timed by their frames', async (): Promise<void> => {
    const { control, op }: Rig = await renderOnce(4, (): OfflineRenderOutput => ({
      events: [{ name: 'INFO', frame: 0, payload: { layer: 'all' } }, { name: 'HIT', frame: 3 }],
    }));
    const sent = control.messages.filter((message): boolean => 'op' in message && message.op === op);
    expect(sent.map((message): string => message.type)).toEqual(['ready', 'started', 'event', 'event', 'completed']);
    expect(control.of('event', op)).toEqual([
      { type: 'event', op, event: 'INFO', t: 0, frame: 0, payload: { layer: 'all' } },
      { type: 'event', op, event: 'HIT', t: 100, frame: 3 },
    ]);
    expect(control.violations).toEqual([]);
  });

  it('refuses an event on a frame that was not rendered, and sends none', async (): Promise<void> => {
    for (const frame of [2, -1, 0.5]) {
      const { control, op }: Rig = await renderOnce(2, (): OfflineRenderOutput => ({ events: [{ name: 'INFO', frame: 0 }, { name: 'HIT', frame }] }));
      expect(control.of('failed', op)).toMatchObject([
        { code: 'OPERATION_FAILED', message: `event "HIT" is on frame ${frame}, but the renderer wrote frames 0 to 1` },
      ]);
      expect(control.of('event', op)).toEqual([]);
      expect(control.of('completed', op)).toEqual([]);
    }
  });

  it('cleans up after copying the audio', async (): Promise<void> => {
    const pass: string = await folder();
    const source: string = path.join(pass, 'pass.wav');
    await writeFile(source, 'WAV fixture');
    let copied: string = '';
    const { control, op }: Rig = await renderOnce(1, (directory: string): OfflineRenderOutput => ({
      audioPath: source,
      cleanUp: async (): Promise<void> => {
        copied = await readFile(path.join(directory, MOVIE_AUDIO_NAME), 'utf8');
        await rm(pass, { recursive: true });
      },
    }));
    expect(control.of('completed', op)).toHaveLength(1);
    expect(copied).toBe('WAV fixture');
    await expect(access(pass)).rejects.toMatchObject({ code: 'ENOENT' });
  });

  it('does not clean up after a failed render', async (): Promise<void> => {
    let cleaned: boolean = false;
    const { control, op }: Rig = await renderOnce(0, (): OfflineRenderOutput => ({ cleanUp: (): void => { cleaned = true; } }));
    expect(control.of('failed', op)).toMatchObject([{ code: 'MOVIE_FRAMES_MISSING' }]);
    expect(cleaned).toBe(false);
  });

  it('names a program that cannot be started, with a protocol code', async (): Promise<void> => {
    const directory: string = await folder();
    const { control, op, session }: Rig = await prepare(createOfflineRenderer({
      scenarios, argv: ['--movie-dir', directory], env: { [FRAME_RATE_ENV]: '30' },
      async render(request: OfflineRenderRequest): Promise<void> { await request.run('definitely-not-a-renderer'); },
    }));
    await control.waitFor((message): boolean => message.type === 'ready');
    control.start(op);
    await control.waitFor((message): boolean => message.type === 'failed');
    expect(control.of('failed', op)).toMatchObject([
      { code: 'OPERATION_FAILED', message: expect.stringMatching(/^cannot start definitely-not-a-renderer: /) },
    ]);
    control.hangUp();
    await session;
  });

  it('rejects empty, stale, and non-contiguous numbered frames', async (): Promise<void> => {
    for (const mode of ['empty', 'stale', 'gap'] as const) {
      const directory: string = await folder();
      await mkdir(path.join(directory, 'frame00000002.png')); // A directory does not count.
      if (mode === 'stale') await writeFile(path.join(directory, 'frame00000000.png'), 'stale');
      const { control, op, session }: Rig = await prepare(createOfflineRenderer({
        scenarios, argv: ['--movie-dir', directory], env: { [FRAME_RATE_ENV]: '30' },
        async render(request: OfflineRenderRequest): Promise<void> {
          if (mode === 'gap') {
            await writeFile(request.framePath(0), 'frame');
            await writeFile(request.framePath(3), 'frame');
          }
        },
      }));
      await control.waitFor((message): boolean => message.type === 'ready');
      control.start(op);
      await control.waitFor((message): boolean => message.type === 'failed');
      expect(control.of('failed', op)).toMatchObject([{ code: mode === 'empty' ? 'MOVIE_FRAMES_MISSING' : 'MOVIE_FRAMES_INVALID' }]);
      expect(control.of('completed', op)).toEqual([]);
      control.hangUp();
      await session;
    }
  });

  it('stops the running renderer when the operation deadline passes', { timeout: 60_000 }, async (): Promise<void> => {
    const directory: string = await folder();
    let factory: OfflineRenderer = createOfflineRenderer({
      scenarios, argv: ['--movie-dir', directory], env: { [FRAME_RATE_ENV]: '30' }, timeoutMs: 100, graceMs: 10,
      async render(request: OfflineRenderRequest): Promise<void> {
        await request.run(process.execPath, ['-e', 'setInterval(() => {}, 1000);']);
      },
    });
    const { control, op, session }: Rig = await prepare(factory);
    await control.waitFor((message): boolean => message.type === 'ready');
    control.start(op);
    await control.waitFor((message): boolean => message.type === 'failed', 45_000); // Stopping a tree on Windows can take seconds.
    expect(control.of('failed', op)).toMatchObject([{ code: 'OPERATION_TIMEOUT' }]);
    expect(factory.supervisor.size).toBe(0);
    control.hangUp();
    await session;
  });
});
