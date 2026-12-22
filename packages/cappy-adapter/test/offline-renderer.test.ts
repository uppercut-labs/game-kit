import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { createOfflineRenderer, FRAME_RATE_ENV, MOVIE_AUDIO_NAME, runAdapter, type OfflineRenderer, type OfflineRenderRequest } from '../src/index.js';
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
