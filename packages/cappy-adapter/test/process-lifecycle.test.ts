import { readFile } from 'node:fs/promises';
import { setTimeout as pause } from 'node:timers/promises';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ENDPOINT_ENV, ProcessSupervisor, TOKEN_ENV, runAdapter, type ManagedProcess, type Operation, type OperationContext } from '../src/index.js';
import * as processTree from '../src/process-tree.js';
import { FakeController } from './fake-controller.js';

let supervisors: ProcessSupervisor[] = [];
let controllers: FakeController[] = [];

afterEach(async (): Promise<void> => {
  for (const supervisor of supervisors.splice(0)) await supervisor.stopAll('SIGKILL');
  for (const controller of controllers.splice(0)) await controller.close();
  vi.restoreAllMocks();
});

function supervise(): ProcessSupervisor {
  let supervisor: ProcessSupervisor = new ProcessSupervisor();
  supervisors.push(supervisor);
  return supervisor;
}

async function connectController(): Promise<FakeController> {
  let fixture: FakeController = await FakeController.listen();
  controllers.push(fixture);
  return fixture;
}

function treeScript(stubborn: boolean): string {
  const grandchild: string = `process.on("SIGTERM", () => {${stubborn ? '' : 'process.exit(0);'}}); process.send("ready"); setInterval(() => {}, 1000);`;
  return `const {spawn}=require("node:child_process");
    const helper=spawn(process.execPath,["-e",${JSON.stringify(grandchild)}],{stdio:["ignore","ignore","ignore","ipc"]});
    helper.on("message", ()=> console.log("TREE",process.pid,helper.pid));
    process.on("SIGTERM",()=>{});
    ${stubborn ? '' : 'helper.once("exit",()=>process.exit(0));'}
    setInterval(()=>{},1000);`;
}

type TreePids = { readonly parent: number; readonly descendant: number };

async function observeTree(managed: ManagedProcess): Promise<TreePids> {
  const end: number = performance.now() + 2500;
  while (performance.now() < end) {
    const match: RegExpMatchArray | null = managed.output.toString().match(/TREE (\d+) (\d+)/);
    if (match !== null) return { parent: Number(match[1]), descendant: Number(match[2]) };
    await pause(5);
  }
  throw new Error('disposable child tree did not start');
}

async function stillRunning(pid: number): Promise<boolean> {
  try {
    const info: string = await readFile(`/proc/${pid}/stat`, 'utf8');
    // Linux can leave an already-killed orphan as a zombie while its system reaper catches up.
    return !/\) [ZX] /.test(info);
  } catch (error: unknown) {
    if (typeof error === 'object' && error !== null && 'code' in error && error.code === 'ENOENT') return false;
    throw error;
  }
}

async function expectTreeStopped(pids: TreePids): Promise<void> {
  await expect.poll(async (): Promise<boolean[]> => Promise.all([stillRunning(pids.parent), stillRunning(pids.descendant)])).toEqual([false, false]);
}

function simulateWindows(): string[][] {
  let calls: string[][] = [];
  const actual: typeof processTree.stopOwnedTree = processTree.stopOwnedTree;
  vi.spyOn(processTree, 'stopOwnedTree').mockImplementation(async (target, signal, graceMs): Promise<void> => {
    await actual({ ...target, platform: 'win32' }, signal, graceMs, {
      posix(): never { throw new Error('Windows must not signal a negative pid'); },
      windows: async (pid: number, force: boolean): Promise<boolean> => {
        calls.push([...processTree.windowsTreeArgs(pid, force)]);
        // Only the disposable owned test group from this launch receives a Unix signal.
        try { return process.kill(-pid, force ? 'SIGKILL' : 'SIGTERM'); }
        catch (error: unknown) {
          if (typeof error === 'object' && error !== null && 'code' in error && error.code === 'ESRCH') return false;
          throw error;
        }
      },
      pause: async (ms: number): Promise<void> => pause(ms),
    });
  });
  return calls;
}

describe.runIf(process.platform === 'linux')('supervised tree lifetime', (): void => {
  for (const backend of ['linux', 'windows-semantics'] as const) {
    it(`reports an operation timeout only after stopping the ${backend} tree`, async (): Promise<void> => {
      let calls: string[][] = backend === 'windows-semantics' ? simulateWindows() : [];
      let supervisor: ProcessSupervisor = supervise();
      let controller: FakeController = await connectController();
      let spawned: ManagedProcess | undefined;
      const session: Promise<number> = runAdapter({
        env: { [ENDPOINT_ENV]: controller.endpoint, [TOKEN_ENV]: controller.token },
        adapter: { name: 'test-adapter', version: '1' },
        game: { id: 'test-game' },
        supervisor,
        handleSignals: false,
        scenarios: [{ id: 'demo', name: 'Demo' }],
        handler: {
          prepareScenario(): Operation {
            return {
              async start(context: OperationContext): Promise<void> {
                context.started();
                let task: ManagedProcess = supervisor.start(process.execPath, ['-e', treeScript(true)], {
                  signal: context.signal, timeoutMs: 950, graceMs: 50,
                });
                spawned = task;
                const result = await task.exit;
                if (result.error !== undefined) throw result.error;
              },
            };
          },
        },
      });
      await controller.waitFor((message): boolean => message.type === 'scenarios');
      const op: string = controller.prepareScenario('demo');
      await controller.waitFor((message): boolean => message.type === 'ready');
      controller.start(op);
      await controller.waitFor((message): boolean => message.type === 'started');
      if (spawned === undefined) throw new Error('no child spawned');
      const pids: TreePids = await observeTree(spawned);
      const failed = await controller.waitFor((message): boolean => message.type === 'failed');
      expect(failed).toMatchObject({ type: 'failed', op, code: 'OPERATION_TIMEOUT' });
      expect(supervisor.size).toBe(0);
      await expectTreeStopped(pids);
      if (backend === 'windows-semantics') expect(calls).toEqual([
        ['/PID', String(pids.parent), '/T'], ['/PID', String(pids.parent), '/T', '/F'],
      ]);
      controller.hangUp();
      expect(await session).toBe(0);
    });

    it(`aborts with graceful shutdown on ${backend}, including the descendant`, async (): Promise<void> => {
      let calls: string[][] = backend === 'windows-semantics' ? simulateWindows() : [];
      let supervisor: ProcessSupervisor = supervise();
      let cancellation: AbortController = new AbortController();
      let running: ManagedProcess = supervisor.start(process.execPath, ['-e', treeScript(false)], {
        signal: cancellation.signal, timeoutMs: 4_000, graceMs: 400,
      });
      const pids: TreePids = await observeTree(running);
      const started: number = performance.now();
      cancellation.abort();
      expect(await running.exit).toMatchObject({ error: { code: 'OPERATION_CANCELLED' } });
      await expectTreeStopped(pids);
      expect(performance.now() - started).toBeLessThan(440);
      if (backend === 'windows-semantics') expect(calls).toEqual([['/PID', String(pids.parent), '/T']]);
    });

    it(`awaits forced cleanup before adapter exit on ${backend}`, async (): Promise<void> => {
      if (backend === 'windows-semantics') simulateWindows();
      let supervisor: ProcessSupervisor = supervise();
      let running: ManagedProcess = supervisor.start(process.execPath, ['-e', treeScript(true)], { graceMs: 45 });
      const pids: TreePids = await observeTree(running);
      let controller: FakeController = await connectController();
      const session: Promise<number> = runAdapter({
        env: { [ENDPOINT_ENV]: controller.endpoint, [TOKEN_ENV]: controller.token },
        adapter: { name: 'test-adapter', version: '1' }, game: { id: 'test-game' }, handler: {}, supervisor, handleSignals: false,
      });
      await controller.waitFor((message): boolean => message.type === 'scenarios');
      controller.hangUp();
      expect(await session).toBe(0);
      expect(supervisor.size).toBe(0);
      expect(await running.exit).toMatchObject({ signal: 'SIGKILL' });
      await expectTreeStopped(pids);
    });
  }
});

describe('supervisor boundaries', (): void => {
  it('does not spawn with a previously aborted signal or invalid timing', async (): Promise<void> => {
    let supervisor: ProcessSupervisor = supervise();
    let result: ManagedProcess = supervisor.start('not-launched', [], { signal: AbortSignal.abort() });
    expect(result.child.pid).toBeUndefined();
    expect(await result.exit).toMatchObject({ error: { code: 'OPERATION_CANCELLED' } });
    expect((): ManagedProcess => supervisor.start('not-launched', [], { timeoutMs: Infinity })).toThrow(RangeError);
    expect((): ManagedProcess => supervisor.start('not-launched', [], { graceMs: -1 })).toThrow(RangeError);
  });

  it('retains only the configured tail after streaming more than 4 MiB', async (): Promise<void> => {
    let supervisor: ProcessSupervisor = supervise();
    const length: number = 31;
    const output: string = await supervisor.run(process.execPath, ['-e', "process.stdout.write('a'.repeat(4*1024*1024)+'END!')"], { ringChars: length });
    expect(output).toBe('a'.repeat(length - 4) + 'END!');
    expect(supervisor.size).toBe(0);
  });
});
