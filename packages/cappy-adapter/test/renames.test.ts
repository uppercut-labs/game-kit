import { spawn } from 'node:child_process';
import { describe, expect, it, vi } from 'vitest';
import * as kit from '../src/index.js';
import { ENDPOINT_ENV, ProcessSupervisor, runAdapter, TOKEN_ENV } from '../src/index.js';

vi.mock('node:child_process', async (load): Promise<typeof import('node:child_process')> => {
  const actual: typeof import('node:child_process') = await load<typeof import('node:child_process')>();
  return { ...actual, spawn: vi.fn(actual.spawn) as unknown as typeof actual.spawn };
});

describe('the names changed in 2.0', (): void => {
  it('exports the two patterns under their new names only', (): void => {
    expect(kit.EVENT_NAME_PATTERN.test('GOAL')).toBe(true);
    expect(kit.OPERATION_ID_PATTERN.test('op-1')).toBe(true);
    expect(kit).not.toHaveProperty('EVENT_NAME');
    expect(kit).not.toHaveProperty('OPERATION_ID');
  });

  it.each([
    [undefined, true],
    [false, false],
  ] as const)('passes shouldHideWindow %s to the child process', async (option: boolean | undefined, hidden: boolean): Promise<void> => {
    const supervisor: ProcessSupervisor = new ProcessSupervisor();
    await supervisor.run(process.execPath, ['-e', ''], option === undefined ? {} : { shouldHideWindow: option });
    expect(vi.mocked(spawn).mock.lastCall?.[2]).toMatchObject({ windowsHide: hidden });
  });

  it('refuses the old option names, so a JavaScript adapter does not run on a default it did not ask for', async (): Promise<void> => {
    const supervisor: ProcessSupervisor = new ProcessSupervisor();
    const oldProcessOptions: object = { windowsHide: false };
    const calls: number = vi.mocked(spawn).mock.calls.length;
    expect((): unknown => supervisor.start(process.execPath, ['-e', ''], oldProcessOptions)).toThrow(/"shouldHideWindow" since/);
    await expect(supervisor.run(process.execPath, ['-e', ''], oldProcessOptions)).rejects.toThrow(/"shouldHideWindow" since/);
    expect(vi.mocked(spawn).mock.calls.length).toBe(calls);

    const oldRunOptions: object = { handleSignals: false };
    await expect(
      runAdapter({ adapter: { name: 'sample-adapter', version: '1.0.0' }, game: { id: 'sample-game' }, handler: {}, env: {}, ...oldRunOptions }),
    ).rejects.toThrow(/"shouldHandleSignals" since/);
  });

  it.each([
    [undefined, 1],
    [false, 0],
  ] as const)('listens for signals according to shouldHandleSignals %s', async (option: boolean | undefined, added: number): Promise<void> => {
    const before: number = process.listenerCount('SIGINT');
    let during: number | undefined;
    const exitCode: number = await runAdapter({
      adapter: { name: 'sample-adapter', version: '1.0.0' },
      game: { id: 'sample-game' },
      handler: {},
      env: { [ENDPOINT_ENV]: 'ws://127.0.0.1:1', [TOKEN_ENV]: 'token-0123456789abcdefghij' },
      log: (): void => {
        during ??= process.listenerCount('SIGINT');
      },
      ...(option === undefined ? {} : { shouldHandleSignals: option }),
    });
    expect(exitCode).toBe(1);
    expect(during).toBe(before + added);
    expect(process.listenerCount('SIGINT')).toBe(before);
  });
});
