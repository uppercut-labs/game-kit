import { readFile } from 'node:fs/promises';
import { setTimeout as pause } from 'node:timers/promises';
import { afterEach, describe, expect, it, onTestFailed, vi } from 'vitest';
import { ENDPOINT_ENV, ProcessExitError, ProcessSupervisor, TOKEN_ENV, runAdapter, type DisposeReason, type ManagedProcess, type Operation, type OperationContext } from '../src/index.js';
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
  const end: number = performance.now() + START_MS;
  while (performance.now() < end) {
    const match: RegExpMatchArray | null = managed.output.toString().match(/TREE (\d+) (\d+)/);
    if (match !== null) return { parent: Number(match[1]), descendant: Number(match[2]) };
    await pause(5);
  }
  throw new Error('disposable child tree did not start');
}

const onWindows: boolean = process.platform === 'win32';
/** Generous on purpose: starting a process, or taskkill, can take seconds on a busy machine. */
const START_MS: number = 15_000;
const STOP_MS: number = 45_000;

async function stillRunning(pid: number): Promise<boolean> {
  if (process.platform !== 'linux') {
    try { return process.kill(pid, 0); }
    catch (error: unknown) {
      if (typeof error === 'object' && error !== null && 'code' in error && error.code === 'ESRCH') return false;
      throw error;
    }
  }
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
      windowsRoot(): never { throw new Error('the tree stop was enough'); },
      windowsRuns(): never { throw new Error('nothing was left to look at'); },
      windowsChildren: async (): Promise<readonly processTree.WindowsChild[]> => [],
      pause: async (ms: number): Promise<void> => pause(ms),
    });
  });
  return calls;
}

describe('supervised tree lifetime', { timeout: STOP_MS * 2 + 5_000 }, (): void => {
  // The model of Windows needs POSIX groups, so on Windows only the real thing runs.
  for (const backend of onWindows ? (['native'] as const) : (['native', 'windows-semantics'] as const)) {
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
        shouldHandleSignals: false,
        scenarios: [{ id: 'demo', name: 'Demo' }],
        handler: {
          prepareScenario(): Operation {
            return {
              async start(context: OperationContext): Promise<void> {
                context.started();
                let task: ManagedProcess = supervisor.start(process.execPath, ['-e', treeScript(true)], {
                  signal: context.signal, timeoutMs: 5_000, graceMs: 50,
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
      const failed = await controller.waitFor((message): boolean => message.type === 'failed', STOP_MS);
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
        signal: cancellation.signal, timeoutMs: 20_000, graceMs: 400,
      });
      const pids: TreePids = await observeTree(running);
      const started: number = performance.now();
      cancellation.abort();
      expect(await running.exit).toMatchObject({ error: { code: 'OPERATION_CANCELLED' } });
      await expectTreeStopped(pids);
      if (!onWindows) expect(performance.now() - started).toBeLessThan(440);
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
        adapter: { name: 'test-adapter', version: '1' }, game: { id: 'test-game' }, handler: {}, supervisor, shouldHandleSignals: false,
      });
      await controller.waitFor((message): boolean => message.type === 'scenarios');
      controller.hangUp();
      expect(await session).toBe(0);
      expect(supervisor.size).toBe(0);
      expect(await running.exit).toMatchObject({ signal: onWindows ? 'SIGTERM' : 'SIGKILL' });
      await expectTreeStopped(pids);
    });
  }
});

describe.runIf(onWindows)('a Windows launcher that ended before its children', { timeout: STOP_MS * 2 + 5_000 }, (): void => {
  /** PowerShell, unlike Node, does not tie what it starts to itself. */
  function launch(supervisor: ProcessSupervisor, afterwards: string): ManagedProcess {
    const child: string = `Start-Process '${process.execPath}' -ArgumentList '-e','"setInterval(()=>{},1000)"' -WindowStyle Hidden -PassThru`;
    return supervisor.start('powershell.exe', ['-NoProfile', '-Command', `$c = ${child}; "TREE $PID $($c.Id)"; ${afterwards}`], { ringChars: 200 });
  }

  /** Holds the next cleanup until `finish` is called. */
  function holdCleanup(): { readonly finish: (failure?: Error) => void } {
    let finish: (failure?: Error) => void = (): void => undefined;
    const held: Promise<void> = new Promise<void>((resolve: () => void, reject: (error: Error) => void): void => {
      finish = (failure?: Error): void => { if (failure === undefined) resolve(); else reject(failure); };
    });
    vi.spyOn(processTree, 'stopOwnedTree').mockImplementationOnce((): Promise<void> => held);
    return { finish };
  }

  it.each([0, 3])('is reported with exit code %i while stopAll waits for its cleanup', async (code: number): Promise<void> => {
    const { finish } = holdCleanup();
    let supervisor: ProcessSupervisor = supervise();
    expect(await supervisor.start(process.execPath, ['-e', `process.exit(${code})`]).exit).toEqual({ code, signal: null });
    let hasStopped: boolean = false;
    const stopped: Promise<void> = supervisor.stopAll().then((): void => { hasStopped = true; });
    await pause(50);
    expect(hasStopped).toBe(false);
    finish();
    await stopped;
  });

  type Rig = { readonly controller: FakeController; readonly session: Promise<number>; readonly op: string; readonly reasons: readonly DisposeReason[] };

  /** Starts an operation whose command fails while its cleanup is held. */
  async function failUnderCappy(fail: (context: OperationContext, error: unknown) => void): Promise<Rig> {
    let supervisor: ProcessSupervisor = supervise();
    let controller: FakeController = await connectController();
    let reasons: DisposeReason[] = [];
    let reported: () => void = (): void => undefined;
    const commandFailed: Promise<void> = new Promise<void>((resolve: () => void): void => { reported = resolve; });
    const session: Promise<number> = runAdapter({
      env: { [ENDPOINT_ENV]: controller.endpoint, [TOKEN_ENV]: controller.token },
      adapter: { name: 'test-adapter', version: '1' }, game: { id: 'test-game' }, supervisor, shouldHandleSignals: false,
      scenarios: [{ id: 'demo', name: 'Demo' }],
      handler: {
        prepareScenario: (): Operation => ({
          async start(context: OperationContext): Promise<void> {
            context.started();
            const error: unknown = await supervisor.run(process.execPath, ['-e', 'process.exit(3)']).catch((caught: unknown): unknown => caught);
            reported();
            fail(context, error);
          },
          dispose: (reason: DisposeReason): void => void reasons.push(reason),
        }),
      },
    });
    await controller.waitFor((message): boolean => message.type === 'scenarios');
    const op: string = controller.prepareScenario('demo');
    await controller.waitFor((message): boolean => message.type === 'ready');
    controller.start(op);
    await commandFailed;
    await pause(50);
    return { controller, session, op, reasons };
  }

  it.each([
    ['throws', (_context: OperationContext, error: unknown): never => { throw error; }],
    ['calls failed', (context: OperationContext): void => {
      expect(context.failed('GAME_ENDED', 'the game exited 3')).toBe(true);
      expect(context.event('LATE', 0)).toBe(false);
      expect(context.completed()).toBe(false);
    }],
  ])('has its failure sent to Cappy after its cleanup, with what went wrong there, when the handler %s', async (_how: string, fail: (context: OperationContext, error: unknown) => void): Promise<void> => {
    const { finish } = holdCleanup();
    const { controller, session, op }: Rig = await failUnderCappy(fail);
    expect(controller.of('failed', op)).toEqual([]);
    finish(new processTree.ProcessTreeError('refused'));
    const failed = await controller.waitFor((message): boolean => message.type === 'failed');
    expect(failed).toMatchObject({ op, message: expect.stringMatching(/exited 3.* \(could not stop the supervised process tree\)$/) });
    expect(controller.violations).toEqual([]);
    controller.hangUp();
    expect(await session).toBe(1);
  });

  it('has nothing sent about it when Cappy cancels during its cleanup', async (): Promise<void> => {
    const { finish } = holdCleanup();
    const { controller, session, op, reasons }: Rig = await failUnderCappy((_context: OperationContext, error: unknown): never => { throw error; });
    controller.cancel(op);
    await vi.waitFor((): void => expect(reasons).toEqual(['cancelled']), 10_000);
    finish();
    await pause(50);
    expect(controller.of('failed', op)).toEqual([]);
    controller.hangUp();
    expect(await session).toBe(0);
  });

  it('has its children stopped by stopAll, when something else ended it', async (): Promise<void> => {
    let supervisor: ProcessSupervisor = supervise();
    let running: ManagedProcess = launch(supervisor, 'Start-Sleep 600');
    const pids: TreePids = await observeTree(running);
    onTestFailed((): void => { process.kill(pids.descendant, 'SIGKILL'); });
    expect(await stillRunning(pids.descendant)).toBe(true);
    process.kill(pids.parent, 'SIGKILL');
    expect(await running.exit).toEqual({ code: 1, signal: null });
    await supervisor.stopAll();
    await expectTreeStopped(pids);
  });

  it('has its children stopped by stopAll, when it ended by itself', async (): Promise<void> => {
    let supervisor: ProcessSupervisor = supervise();
    let running: ManagedProcess = launch(supervisor, 'exit 0');
    expect(await running.exit).toEqual({ code: 0, signal: null });
    const pids: TreePids = await observeTree(running);
    onTestFailed((): void => { process.kill(pids.descendant, 'SIGKILL'); });
    await supervisor.stopAll();
    await expectTreeStopped(pids);
  });

  it('has a failed cleanup reported by stopAll, once, when it ended by itself', async (): Promise<void> => {
    vi.spyOn(processTree, 'stopOwnedTree').mockImplementationOnce(async (): Promise<never> => {
      await pause(500);
      throw new processTree.ProcessTreeError('refused');
    });
    let supervisor: ProcessSupervisor = supervise();
    await expect(supervisor.run(process.execPath, ['-e', 'process.exit(3)'])).rejects.toThrow(ProcessExitError);
    await supervisor.run(process.execPath, ['-e', '0']);
    await expect(supervisor.stopAll()).rejects.toThrow(processTree.ProcessTreeError);
    await expect(supervisor.stopAll()).resolves.toBeUndefined();
  });

  it('has its children listed with the time they started', async (): Promise<void> => {
    const before: number = Date.now();
    let running: ManagedProcess = supervise().start(process.execPath, ['-e', 'setInterval(() => {}, 1000)']);
    const after: number = Date.now();
    const child: processTree.WindowsChild | undefined = (await processTree.windowsChildren(process.pid)).find(({ pid }): boolean => pid === running.child.pid);
    expect(child?.startedAt).toBeGreaterThanOrEqual(before - 50);
    expect(child?.startedAt).toBeLessThanOrEqual(after + 50);
  });
});

describe('stopping a Windows tree', (): void => {
  type Step = boolean | 'throws';
  type Ending = 'polite' | 'force' | 'force, late' | 'never';
  type Left = { readonly pid: number; readonly startedAt: number; readonly ends: Ending };
  type Outcome = { readonly calls: string[]; readonly forced: number; readonly error: unknown };
  const ROOT: number = 4321;
  const STARTED_AT: number = Date.now() - 60_000;

  /** `ends` says which request ends the root, or 'before' when it was gone already. `left` are its children by then. */
  async function stop(polite: Step, force: Step, ends: Ending | 'before', left: readonly Left[] | 'throws' = []): Promise<Outcome> {
    let calls: string[] = [];
    let forced: number = 0;
    let exitedAt: number | undefined = ends === 'before' ? Date.now() : undefined;
    let ended: Set<number> = new Set();
    const answer = (step: Step): boolean => {
      if (step === 'throws') throw new Error('taskkill timed out');
      return step;
    };
    const error: unknown = await processTree.stopOwnedTree(
      { pid: ROOT, platform: 'win32', startedAt: STARTED_AT, exitedAt: (): number | undefined => exitedAt, onForce: (): void => { forced += 1; } }, 'SIGTERM', 20,
      {
        posix(): never { throw new Error('Windows must not signal a negative pid'); },
        async windows(pid: number, isForced: boolean): Promise<boolean> {
          const request: string = isForced ? 'force' : 'polite';
          if (pid !== ROOT) {
            calls.push(`${request} ${pid}`);
            if (left !== 'throws' && left.find((child: Left): boolean => child.pid === pid)?.ends === request) ended.add(pid);
            return true;
          }
          calls.push(request);
          if (ends === request) exitedAt = Date.now();
          if (isForced && ends === 'force, late') setTimeout((): void => { exitedAt = Date.now(); }, 60);
          return answer(isForced ? force : polite);
        },
        windowsRoot: (): void => { calls.push('root'); },
        windowsRuns: (pid: number): boolean => !ended.has(pid),
        async windowsChildren(pid: number): Promise<readonly processTree.WindowsChild[]> {
          calls.push(`children of ${pid}`);
          if (left === 'throws') throw new Error('PowerShell cannot start');
          return pid === ROOT ? left : [];
        },
        pause: async (ms: number): Promise<void> => pause(ms),
      },
    ).then((): undefined => undefined, (caught: unknown): unknown => caught);
    return { calls, forced, error };
  }

  it('asks once, and then looks for what the tree left behind', async (): Promise<void> => {
    expect(await stop(true, true, 'polite')).toEqual({ calls: ['polite', 'children of 4321'], forced: 0, error: undefined });
  });

  it.each([['refused', false], ['not answered in time', 'throws']] as const)('forces the tree when the polite request is %s, with nothing left to look for', async (_name: string, polite: Step): Promise<void> => {
    expect(await stop(polite, true, 'force')).toEqual({ calls: ['polite', 'force'], forced: 1, error: undefined });
  });

  it('accepts an exit that is reported after a forced stop that said it failed', async (): Promise<void> => {
    expect(await stop(false, false, 'force, late')).toMatchObject({ error: undefined });
  });

  it('ends the root and reports a tree it could not stop', async (): Promise<void> => {
    expect(await stop('throws', 'throws', 'never')).toMatchObject({ calls: ['polite', 'force', 'root'], error: { code: 'PROCESS_CLEANUP_FAILED' } });
  });

  it('gives what an ended root left behind the grace period, then forces it', async (): Promise<void> => {
    const left: readonly Left[] = [{ pid: 5000, startedAt: STARTED_AT + 1_000, ends: 'force' }];
    expect(await stop(true, true, 'before', left)).toEqual({
      calls: ['children of 4321', 'polite 5000', 'force 5000'], forced: 0, error: undefined,
    });
  });

  it('looks behind a child that closed politely too', async (): Promise<void> => {
    const left: readonly Left[] = [{ pid: 5000, startedAt: STARTED_AT + 1_000, ends: 'polite' }];
    expect(await stop(true, true, 'before', left)).toMatchObject({ calls: ['children of 4321', 'polite 5000', 'children of 5000'], error: undefined });
  });

  it('leaves the children of other processes that had the same PID alone', async (): Promise<void> => {
    const left: readonly Left[] = [
      { pid: 5000, startedAt: STARTED_AT - 1_000, ends: 'never' },
      { pid: 5004, startedAt: Date.now() + 60_000, ends: 'never' },
    ];
    expect(await stop(true, true, 'before', left)).toEqual({ calls: ['children of 4321'], forced: 0, error: undefined });
  });

  it('reports a failed cleanup when it cannot look', async (): Promise<void> => {
    expect(await stop(true, true, 'before', 'throws')).toMatchObject({ error: { code: 'PROCESS_CLEANUP_FAILED' } });
  });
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

describe('a POSIX group that has ended but is not reaped yet', (): void => {
  const target: processTree.TreeTarget = { pid: 4242, platform: 'darwin', startedAt: 0, exitedAt: (): number => 1 };
  const refusal = (code: string): Error => Object.assign(new Error(`kill ${code}`), { code });

  // macOS answers EPERM, not ESRCH, until the last member is reaped.
  for (const signal of ['SIGTERM', 'SIGKILL'] as const) {
    it(`counts as stopped by ${signal} once it is reaped`, async (): Promise<void> => {
      let refusals: number = 3;
      vi.spyOn(process, 'kill').mockImplementation((): never => { throw refusal(refusals-- > 0 ? 'EPERM' : 'ESRCH'); });
      await expect(processTree.stopOwnedTree(target, signal, 1_000)).resolves.toBeUndefined();
    });
  }

  it('is a failed cleanup when the refusal outlasts the grace period', async (): Promise<void> => {
    vi.spyOn(process, 'kill').mockImplementation((): never => { throw refusal('EPERM'); });
    await expect(processTree.stopOwnedTree(target, 'SIGTERM', 50)).rejects.toThrow(processTree.ProcessTreeError);
  });
});
