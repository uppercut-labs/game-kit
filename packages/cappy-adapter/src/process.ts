import { ChildProcess, spawn } from 'node:child_process';
import path from 'node:path';
import { armDeadline, cancelledError, checkDelay, timeoutError } from './deadline.js';
import { CappyAdapterError, failureMessage } from './errors.js';
import { ProcessTreeError, stopOwnedTree } from './process-tree.js';
import type { TreeTarget } from './process-tree.js';
import { ERROR_CODES } from './protocol.js';
import { refuseRenamedOption } from './renamed-option.js';
import { OutputRing } from './ring.js';

export type ProcessOptions = {
  readonly cwd?: string;
  readonly env?: NodeJS.ProcessEnv;
  /** How many trailing characters of output to keep. Defaults to 4000. */
  readonly ringChars?: number;
  /** `both` keeps stdout and stderr in one ring; `stderr` ignores stdout. Defaults to `both`. */
  readonly capture?: 'both' | 'stderr';
  /** Hide the console window on Windows. Defaults to true. */
  readonly shouldHideWindow?: boolean;
  /** Maximum time to drain the output after process exit. Defaults to 250 ms. */
  readonly drainMs?: number;
  /** Optional whole-operation deadline. Elapsed milliseconds from spawn, not an idle timeout. */
  readonly timeoutMs?: number;
  /** Aborts the process and its descendants. A signal already aborted never spawns a child. */
  readonly signal?: AbortSignal;
  /** Time allowed for graceful shutdown before forcing the owned tree. Defaults to 250 ms. */
  readonly graceMs?: number;
};

export type ExitInfo = {
  readonly code: number | null;
  readonly signal: NodeJS.Signals | null;
  /** Start, cleanup, deadline or cancellation failure. */
  readonly error?: Error;
};

export type ManagedProcess = {
  readonly child: ChildProcess;
  readonly output: OutputRing;
  /**
   * Settles after the process and its supervised cleanup finish. Never rejects. On Windows, a process that ended without
   * the supervisor settles at once, and what it left running is found and stopped afterwards. `stopAll` waits for that.
   */
  readonly exit: Promise<ExitInfo>;
};

export class ProcessExitError extends Error {
  readonly command: string;
  readonly args: readonly string[];
  readonly code: number | null;
  readonly signal: NodeJS.Signals | null;
  readonly output: string;

  constructor(command: string, args: readonly string[], info: ExitInfo, output: OutputRing) {
    const name: string = `${path.basename(command)} ${args[0] ?? ''}`.trim();
    const tail: string = output.tail(3).join(' | ');
    const how: string = info.signal === null ? `exited ${String(info.code)}` : `was stopped by ${info.signal}`;
    super(tail === '' ? `${name} ${how}` : `${name} ${how}: ${tail}`);
    this.name = 'ProcessExitError';
    this.command = command;
    this.args = args;
    this.code = info.code;
    this.signal = info.signal;
    this.output = output.toString();
  }
}

type RunningProcess = {
  readonly managed: ManagedProcess;
  readonly stop: (signal: NodeJS.Signals) => void;
};
type ProcessSettlement = {
  readonly finished: Promise<ExitInfo>;
  readonly resolve: (info: ExitInfo) => void;
};

function settlement(): ProcessSettlement {
  let settle: (info: ExitInfo) => void = (): void => undefined;
  const finished: Promise<ExitInfo> = new Promise((resolve: (info: ExitInfo) => void): void => {
    settle = resolve;
  });
  return { finished, resolve: settle };
}

function attachDrain(child: ChildProcess, drainMs: number): () => Promise<void> {
  let closed: boolean = false;
  let wake: (() => void) | undefined;
  child.once('close', (): void => {
    closed = true;
    wake?.();
  });
  return (): Promise<void> => {
    if (closed) return Promise.resolve();
    return new Promise((resolve: () => void): void => {
      const timer: ReturnType<typeof setTimeout> = setTimeout((): void => {
        // A process outside the managed tree must not hold this pipe open.
        child.stdout?.destroy();
        child.stderr?.destroy();
        wake = undefined;
        resolve();
      }, drainMs);
      wake = (): void => {
        clearTimeout(timer);
        wake = undefined;
        resolve();
      };
    });
  };
}

/** The operating system's code, such as ENOENT, means nothing to Cappy, so it stays on the cause. */
function startError(command: string, cause: unknown): CappyAdapterError {
  return new CappyAdapterError(ERROR_CODES.OPERATION_FAILED, `cannot start ${command}: ${failureMessage(cause)}`, { cause });
}

/** Node throws some start failures from spawn and reports the others with an error event. Only system errors have a syscall. */
function isSystemError(error: unknown): boolean {
  return error instanceof Error && 'syscall' in error;
}

/** Runs, tracks and shuts down child trees with bounded output. Commands use an argument vector, not a shell. */
export class ProcessSupervisor {
  private readonly running: Map<ManagedProcess, RunningProcess> = new Map();
  /** The cleanups that go on after their process was reported, with the first failure for `stopAll` to report. */
  private lateCleanup: Promise<ProcessTreeError | undefined> | undefined;

  get size(): number {
    return this.running.size;
  }

  /**
   * Set while `stopAll` has a cleanup to answer for. Resolves with its failure, which `stopAll` still reports.
   * @internal
   */
  get pendingCleanup(): Promise<ProcessTreeError | undefined> | undefined {
    return this.lateCleanup;
  }

  start(command: string, args: readonly string[] = [], options: ProcessOptions = {}): ManagedProcess {
    refuseRenamedOption(options, 'windowsHide', 'shouldHideWindow');
    const deadlineMs: number | undefined = options.timeoutMs;
    const graceMs: number = options.graceMs ?? 250;
    if (deadlineMs !== undefined) checkDelay(deadlineMs, 'timeoutMs');
    checkDelay(graceMs, 'graceMs', true);
    let output: OutputRing = new OutputRing(options.ringChars);
    const signal: AbortSignal | undefined = options.signal;
    if (signal?.aborted === true) {
      return {
        child: new ChildProcess(),
        output,
        exit: Promise.resolve({ code: null, signal: null, error: cancelledError() }),
      };
    }

    const platform: NodeJS.Platform = process.platform;
    const startedAt: number = Date.now();
    let child: ChildProcess;
    try {
      child = spawn(command, [...args], {
        cwd: options.cwd,
        env: options.env,
        detached: platform !== 'win32', // An isolated POSIX process group for descendant shutdown.
        stdio: ['ignore', options.capture === 'stderr' ? 'ignore' : 'pipe', 'pipe'],
        windowsHide: options.shouldHideWindow ?? true,
      });
    } catch (error: unknown) {
      if (!isSystemError(error)) throw error;
      return { child: new ChildProcess(), output, exit: Promise.resolve({ code: null, signal: null, error: startError(command, error) }) };
    }
    child.stdout?.on('data', (chunk: Buffer): void => output.push(chunk));
    child.stderr?.on('data', (chunk: Buffer): void => output.push(chunk));

    const waitForDrain: () => Promise<void> = attachDrain(child, options.drainMs ?? 250);
    const raw: ProcessSettlement = settlement();
    let exitedAt: number | undefined;
    let stopping: Promise<void> | undefined;
    let forcedBy: NodeJS.Signals | undefined;
    let interrupted: CappyAdapterError | undefined;
    let cleanupFailed: ProcessTreeError | undefined;
    const pid: number | undefined = child.pid;

    function requestStop(initial: NodeJS.Signals, issue?: CappyAdapterError): void {
      if (stopping !== undefined || pid === undefined) return;
      interrupted = issue;
      const onForce: () => void = (): void => {
        forcedBy = initial;
      };
      const target: TreeTarget = { pid, platform, startedAt, exitedAt: (): number | undefined => exitedAt, onForce };
      stopping = stopOwnedTree(target, initial, graceMs).catch((error: unknown): void => {
        cleanupFailed = error instanceof ProcessTreeError ? error : new ProcessTreeError(error);
        // Surface a cleanup refusal even if the OS declined to deliver a signal.
        raw.resolve({ code: null, signal: null });
      });
    }

    function abort(): void {
      if (exitedAt === undefined) requestStop('SIGTERM', cancelledError());
    }

    const disarm: () => void = armDeadline(deadlineMs, (): void => {
      if (exitedAt === undefined && deadlineMs !== undefined) requestStop('SIGTERM', timeoutError(deadlineMs, 'process'));
    });
    signal?.addEventListener('abort', abort, { once: true });

    child.once('error', (error: Error): void => {
      if (pid === undefined) exitedAt = Date.now();
      raw.resolve({ code: null, signal: null, error: pid === undefined ? startError(command, error) : error });
    });
    child.once('exit', (code: number | null, stoppedBy: NodeJS.Signals | null): void => {
      exitedAt = Date.now();
      disarm();
      // Windows has no signals. Say which stop ended the process, as Node does for its own kill().
      raw.resolve(forcedBy !== undefined && code === 1 ? { code: null, signal: forcedBy } : { code, signal: stoppedBy });
    });

    const exit: Promise<ExitInfo> = raw.finished.then(async (info: ExitInfo): Promise<ExitInfo> => {
      disarm();
      signal?.removeEventListener('abort', abort);
      const hasEndedByItself: boolean = stopping === undefined && exitedAt !== undefined;
      // Descendants can still be running after the direct child finished.
      requestStop('SIGTERM');
      if (platform === 'win32' && hasEndedByItself) {
        // Finding them can take seconds on a busy machine, so the result does not wait. `stopAll` does.
        this.lateCleanup = Promise.all([this.lateCleanup, stopping]).then(
          ([failed]: readonly [ProcessTreeError | undefined, void]): ProcessTreeError | undefined => failed ?? cleanupFailed,
        );
        await waitForDrain();
        return info;
      }
      await stopping;
      await waitForDrain();
      const error: Error | undefined = cleanupFailed ?? interrupted ?? info.error;
      return error === undefined ? info : { ...info, error };
    });
    let managed: ManagedProcess = {
      child,
      output,
      exit: exit.finally((): void => {
        this.running.delete(managed);
      }),
    };
    this.running.set(managed, { managed, stop: requestStop });
    return managed;
  }

  async run(command: string, args: readonly string[] = [], options: ProcessOptions = {}): Promise<string> {
    let managed: ManagedProcess = this.start(command, args, options);
    const info: ExitInfo = await managed.exit;
    if (info.error !== undefined) throw info.error;
    if (info.code !== 0) throw new ProcessExitError(command, args, info, managed.output);
    return managed.output.toString();
  }

  /** Request graceful shutdown for every process currently owned. The existing void API remains available. */
  killAll(signal: NodeJS.Signals = 'SIGTERM'): void {
    for (const record of this.running.values()) record.stop(signal);
  }

  /** Wait for shutdown, including forced cleanup and a bounded output drain. */
  async stopAll(signal: NodeJS.Signals = 'SIGTERM'): Promise<void> {
    while (this.running.size > 0) {
      const records: readonly RunningProcess[] = Array.from(this.running.values());
      for (const record of records) record.stop(signal);
      const exits: readonly ExitInfo[] = await Promise.all(records.map((record: RunningProcess): Promise<ExitInfo> => record.managed.exit));
      const cleanup: ExitInfo | undefined = exits.find((info: ExitInfo): boolean => info.error instanceof ProcessTreeError);
      if (cleanup?.error !== undefined) throw cleanup.error;
    }
    const lateCleanup: Promise<ProcessTreeError | undefined> | undefined = this.lateCleanup;
    const failed: ProcessTreeError | undefined = await lateCleanup;
    if (this.lateCleanup === lateCleanup) this.lateCleanup = undefined;
    if (failed !== undefined) throw failed;
  }
}
