import { appendFile, mkdtemp, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { CappyAdapter, followOperationLog, type LogMarker, type LogMatch, type Operation, type OperationContext } from '../src/index.js';
import { FakeController } from './fake-controller.js';

let folders: string[] = [];
let controllers: FakeController[] = [];
afterEach(async (): Promise<void> => {
  for (const controller of controllers.splice(0)) await controller.close();
  for (const folder of folders.splice(0)) await rm(folder, { recursive: true, force: true });
});

async function logPath(): Promise<string> {
  const folder: string = await mkdtemp(path.join(tmpdir(), 'cappy-markers-'));
  folders.push(folder);
  return path.join(folder, 'capture.txt');
}

function timeMs(match: LogMatch, start: LogMatch): number {
  return (Number(match.groups['tick']) - Number(start.groups['tick'])) * (1000 / 60);
}

function markers(events: string): readonly LogMarker[] {
  return [
    { kind: 'start', pattern: /^CAPTURE (?<tick>\d+) START$/g },
    {
      kind: 'event',
      pattern: new RegExp(`^CAPTURE (?<tick>\\d+) (?<name>START|END|${events})(?: (?<slot>\\d+))?$`, 'g'),
      event(match, start) {
        const name: string | undefined = match.groups['name'];
        const elapsed: number = timeMs(match, start);
        if (name === undefined || elapsed < 0) return undefined;
        const slot: string | undefined = match.groups['slot'];
        return { name, timeMs: elapsed, payload: slot === undefined ? {} : { slot: Number(slot) } };
      },
    },
    {
      kind: 'complete', pattern: /^CAPTURE (?<tick>\d+) END$/,
      output(match) { return { result: { lastTick: Number(match.groups['tick']) } }; },
    },
    { kind: 'failure', pattern: /^CAPTURE FAIL (.+)$/, code: 'FIXTURE_FAILED', message: (match: LogMatch): string => match.captures[0] ?? 'log failure' },
  ];
}

type Rig = { readonly controller: FakeController; readonly op: string };
async function run(file: string, entries: readonly LogMarker[], startTimeoutMs: number = 800, writerDone?: Promise<void>): Promise<Rig> {
  let controller: FakeController = await FakeController.listen();
  controllers.push(controller);
  let adapter: CappyAdapter = new CappyAdapter({
    endpoint: controller.endpoint,
    token: controller.token,
    adapter: { name: 'fixture', version: '1' },
    game: { id: 'fixture' },
    scenarios: [{ id: 'fixture', name: 'Fixture' }],
    handler: {
      prepareScenario(): Operation {
        return { start(context: OperationContext): Promise<void> {
          return followOperationLog(context, { path: file, markers: entries, startTimeoutMs, timeoutMs: 1800, from: 'start', intervalMs: 5, ...(writerDone === undefined ? {} : { writerDone }) });
        } };
      },
    },
  });
  await adapter.connect();
  const op: string = controller.prepareScenario('fixture');
  await controller.waitFor((message): boolean => message.type === 'ready');
  controller.start(op);
  return { controller, op };
}

describe('log operation', (): void => {
  it('handles start, events, atomic rewrite, and end in wire order', async (): Promise<void> => {
    const file: string = await logPath();
    const { controller, op }: Rig = await run(file, markers('CHECKPOINT'));
    await writeFile(file, 'CAPTURE 2 CHECKPOINT 3\nCAPTURE 10 START\nCAPTURE 16 CHECKPOINT 1\npartial');
    await expect.poll((): number => controller.of('event', op).length).toBe(2);
    const next: string = file + '.next';
    await writeFile(next, 'CAPTURE 22 CHECKPOINT 2\nCAPTURE 28 END\n');
    await rename(next, file);
    await controller.waitFor((message): boolean => message.type === 'completed');
    expect(controller.of('started', op)).toHaveLength(1);
    expect(controller.of('event', op).map(({ event, t, payload }) => [event, t, payload])).toEqual([
      ['START', 0, {}], ['CHECKPOINT', 100, { slot: 1 }], ['CHECKPOINT', 200, { slot: 2 }], ['END', 300, {}],
    ]);
    expect(controller.of('completed', op)).toMatchObject([{ result: { lastTick: 28 } }]);
    expect(controller.violations).toEqual([]);
  });

  it('fails on a declared failure marker before start', async (): Promise<void> => {
    const file: string = await logPath();
    const { controller, op }: Rig = await run(file, markers('CHECKPOINT'));
    await writeFile(file, 'CAPTURE FAIL failed to load fixture\n');
    await controller.waitFor((message): boolean => message.type === 'failed');
    expect(controller.of('failed', op)).toMatchObject([{ code: 'FIXTURE_FAILED', message: 'failed to load fixture' }]);
    expect(controller.of('started', op)).toEqual([]);
  });

  it('times out when the start marker never appears', async (): Promise<void> => {
    const file: string = await logPath();
    const { controller, op }: Rig = await run(file, markers('CHECKPOINT'), 90);
    await writeFile(file, 'CAPTURE 1 CHECKPOINT 3\n');
    await controller.waitFor((message): boolean => message.type === 'failed');
    expect(controller.of('failed', op)).toMatchObject([{ code: 'OPERATION_TIMEOUT' }]);
    expect(controller.of('event', op)).toHaveLength(0);
    expect(controller.of('started', op)).toHaveLength(0);
  });

  it('drains the last bytes on writer exit before checking the terminal marker', async (): Promise<void> => {
    const file: string = await logPath();
    let exited: () => void = (): void => { throw new Error('no writer exit callback'); };
    const writerDone: Promise<void> = new Promise((resolve: () => void): void => { exited = resolve; });
    const { controller, op }: Rig = await run(file, markers('CHECKPOINT'), 800, writerDone);
    await writeFile(file, 'CAPTURE 10 START\n');
    await controller.waitFor((message): boolean => message.type === 'started');
    await appendFile(file, 'CAPTURE 16 END\n');
    exited();
    await controller.waitFor((message): boolean => message.type === 'completed');
    expect(controller.of('completed', op)).toMatchObject([{ result: { lastTick: 16 } }]);
    expect(controller.of('failed', op)).toEqual([]);
  });

  it('fails an early writer exit without a terminal marker', async (): Promise<void> => {
    const file: string = await logPath();
    let exited: () => void = (): void => { throw new Error('no writer exit callback'); };
    const writerDone: Promise<void> = new Promise((resolve: () => void): void => { exited = resolve; });
    const { controller, op }: Rig = await run(file, markers('CHECKPOINT'), 800, writerDone);
    await writeFile(file, 'CAPTURE 10 START\n');
    await controller.waitFor((message): boolean => message.type === 'started');
    exited();
    await controller.waitFor((message): boolean => message.type === 'failed');
    expect(controller.of('failed', op)).toMatchObject([{ code: 'OPERATION_FAILED', message: 'the writer exited before the log operation completed' }]);
  });

  for (const profile of [
    { scenario: 'solo-course', event: 'CHECKPOINT', slot: 1 },
    { scenario: 'four-driver-course', event: 'CHECKPOINT', slot: 4 },
    { scenario: 'free-play', event: 'MENU_OPEN', slot: 1 },
  ] as const) {
    it(`expresses ${profile.scenario} with an independent marker list`, async (): Promise<void> => {
      const file: string = await logPath();
      const { controller, op }: Rig = await run(file, markers(profile.event));
      await appendFile(file, `CAPTURE 20 START\nCAPTURE 26 ${profile.event} ${profile.slot}\nCAPTURE 32 END\n`);
      await controller.waitFor((message): boolean => message.type === 'completed');
      expect(controller.of('event', op)).toMatchObject([
        { event: 'START', t: 0 }, { event: profile.event, t: 100, payload: { slot: profile.slot } }, { event: 'END', t: 200 },
      ]);
    });
  }
});
