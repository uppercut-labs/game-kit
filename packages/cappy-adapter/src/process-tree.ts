import { execFile } from 'node:child_process';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

export type TreeTarget = {
  readonly pid: number;
  readonly platform: NodeJS.Platform;
  /** When the root started, on the clock of `Date.now()`. */
  readonly startedAt: number;
  /** When the root ended, on the same clock, or undefined while it runs. */
  readonly exitedAt: () => number | undefined;
  /** Called before a Windows tree is ended by force, which Windows reports as exit code 1 and no signal. */
  readonly onForce?: () => void;
};

export type WindowsChild = {
  readonly pid: number;
  /** On the clock of `Date.now()`. */
  readonly startedAt: number;
};

interface TreeTools {
  posix(pid: number, signal: NodeJS.Signals | 0): boolean;
  windows(pid: number, force: boolean): Promise<boolean>;
  /** Ends one Windows process at once, without its children. */
  windowsRoot(pid: number): void;
  windowsRuns(pid: number): boolean;
  /** The running processes that name this PID as their parent, also once the parent has ended. */
  windowsChildren(pid: number): Promise<readonly WindowsChild[]>;
  pause(ms: number): Promise<void>;
}

export class ProcessTreeError extends Error {
  readonly code: 'PROCESS_CLEANUP_FAILED' = 'PROCESS_CLEANUP_FAILED';

  constructor(cause: unknown) {
    super('could not stop the supervised process tree', { cause });
    this.name = 'ProcessTreeError';
  }
}

function hasCode(error: unknown, code: string): boolean {
  return typeof error === 'object' && error !== null && 'code' in error && error.code === code;
}

function posix(pid: number, signal: NodeJS.Signals | 0): boolean {
  try {
    return process.kill(-pid, signal);
  } catch (error: unknown) {
    if (hasCode(error, 'ESRCH')) return false;
    // A probe that is refused still found the group.
    if (signal === 0 && hasCode(error, 'EPERM')) return true;
    throw error;
  }
}

/** Standard Windows tree termination with an argument vector, not a shell or image-name match. */
export function windowsTreeArgs(pid: number, force: boolean): readonly string[] {
  return ['/PID', String(pid), '/T', ...(force ? ['/F'] : [])];
}

/** Starting taskkill alone can take seconds on a busy machine. The polite request is only worth a short wait. */
const POLITE_TIMEOUT_MS: number = 5_000;
const FORCED_TIMEOUT_MS: number = 30_000;
/** How long Windows may take to report the root's exit after a forced stop. */
const FORCED_EXIT_MS: number = 2_000;

function systemProgram(...names: readonly string[]): string {
  return path.win32.join(process.env['SystemRoot'] ?? 'C:\\Windows', 'System32', ...names);
}

function windows(pid: number, force: boolean): Promise<boolean> {
  return new Promise<boolean>((resolve: (worked: boolean) => void, reject: (error: Error) => void): void => {
    execFile(
      systemProgram('taskkill.exe'),
      windowsTreeArgs(pid, force),
      { windowsHide: true, timeout: force ? FORCED_TIMEOUT_MS : POLITE_TIMEOUT_MS },
      (error: Error | null): void => {
        if (error === null) resolve(true);
        else if ('code' in error && typeof error.code === 'number') resolve(false);
        else reject(error);
      },
    );
  });
}

function windowsRoot(pid: number): void {
  try {
    process.kill(pid, 'SIGKILL');
  } catch {
    // It ended first, or Windows refuses. The caller reports the failed cleanup either way.
  }
}

function windowsRuns(pid: number): boolean {
  try {
    return process.kill(pid, 0);
  } catch (error: unknown) {
    return !hasCode(error, 'ESRCH');
  }
}

/** A PID, then a local time with its minutes from UTC, as in `4321 20261224024321.872084-360`. */
const WINDOWS_CHILD: RegExp = /^(\d+) (\d{4})(\d\d)(\d\d)(\d\d)(\d\d)(\d\d\.\d{3})\d{3}([+-]\d{3})$/;

function parseWindowsChild(line: string): WindowsChild {
  const [pid, localTime, offset]: readonly string[] = line.replace(WINDOWS_CHILD, '$1 $2-$3-$4T$5:$6:$7Z $8').split(' ');
  const startedAt: number = Date.parse(localTime ?? '') - Number(offset) * 60_000;
  if (Number.isNaN(startedAt)) throw new Error(`Windows described a process as ${JSON.stringify(line)}`);
  return { pid: Number(pid), startedAt };
}

/** Windows has no command that lists processes with their parents, except through PowerShell. */
export function windowsChildren(pid: number): Promise<readonly WindowsChild[]> {
  const query: string = `SELECT ProcessId, CreationDate FROM Win32_Process WHERE ParentProcessId = ${pid}`;
  const script: string = `foreach ($p in ([wmisearcher]'${query}').Get()) { "$($p.ProcessId) $($p.CreationDate)" }`;
  return new Promise<readonly WindowsChild[]>(
    (resolve: (children: readonly WindowsChild[]) => void, reject: (error: Error) => void): void => {
      execFile(
        systemProgram('WindowsPowerShell', 'v1.0', 'powershell.exe'),
        ['-NoProfile', '-NonInteractive', '-Command', script],
        { windowsHide: true, timeout: FORCED_TIMEOUT_MS },
        (error: Error | null, stdout: string): void => {
          if (error !== null) reject(error);
          else resolve(stdout.split(/\r?\n/).filter(Boolean).map(parseWindowsChild));
        },
      );
    },
  );
}

function pause(ms: number): Promise<void> {
  return sleep(ms);
}

async function waitForRoot(target: TreeTarget, ms: number, tools: TreeTools): Promise<boolean> {
  const deadline: number = performance.now() + ms;
  while (target.exitedAt() === undefined) {
    const remaining: number = deadline - performance.now();
    if (remaining <= 0) return false;
    await tools.pause(Math.min(remaining, 20));
  }
  return true;
}

/** Resolves with whether the whole tree was ended. A root that ends first can leave its children behind. */
async function stopWindowsRoot(target: TreeTarget, signal: NodeJS.Signals, graceMs: number, tools: TreeTools): Promise<boolean> {
  if (target.exitedAt() !== undefined) return false;
  if (signal !== 'SIGKILL') {
    // A console process refuses the polite request, and the request itself can fail. Either way the forced stop follows.
    const asked: boolean = await tools.windows(target.pid, false).catch((): boolean => false);
    if (target.exitedAt() !== undefined || (asked && (await waitForRoot(target, graceMs, tools)))) return false;
  }
  target.onForce?.();
  let refusal: unknown;
  const forced: boolean = await tools.windows(target.pid, true).catch((error: unknown): boolean => {
    refusal = error;
    return false;
  });
  // The exit event can trail taskkill, and taskkill also reports failure when a child ended before it got there.
  if (!(await waitForRoot(target, FORCED_EXIT_MS, tools)) && !forced) {
    // Never leave the root running. Its children may survive, so this is still a failed cleanup.
    tools.windowsRoot(target.pid);
    throw new Error('Windows did not stop the process tree', { cause: refusal });
  }
  return forced;
}

/** Windows and Node read the time from clocks that can differ by a tick or two. */
const CLOCK_SLACK_MS: number = 50;

async function stopWindows(target: TreeTarget, signal: NodeJS.Signals, graceMs: number, tools: TreeTools): Promise<void> {
  if (await stopWindowsRoot(target, signal, graceMs, tools)) return;
  // taskkill cannot start from a root that is gone, but its children still name it as their parent. Windows reuses
  // PIDs, so a child that started before or after the root's own lifetime belongs to another process.
  const from: number = target.startedAt - CLOCK_SLACK_MS;
  const to: number = (target.exitedAt() ?? Date.now()) + CLOCK_SLACK_MS;
  const children: readonly WindowsChild[] = await tools.windowsChildren(target.pid);
  await Promise.all(
    children
      .filter(({ startedAt }: WindowsChild): boolean => startedAt >= from && startedAt <= to)
      .map(({ pid, startedAt }: WindowsChild): Promise<void> => {
        let endedAt: number | undefined;
        function exitedAt(): number | undefined {
          if (endedAt === undefined && !tools.windowsRuns(pid)) endedAt = Date.now();
          return endedAt;
        }
        return stopWindows({ pid, platform: target.platform, startedAt, exitedAt }, signal, graceMs, tools);
      }),
  );
}

async function stopPosix(target: TreeTarget, signal: NodeJS.Signals, graceMs: number, tools: TreeTools): Promise<void> {
  try {
    if (!tools.posix(target.pid, signal) || signal === 'SIGKILL') return;
  } catch (error: unknown) {
    // macOS also answers EPERM when every process in the group has ended but is not reaped yet, so wait before
    // calling it a failure. A refusal that lasts is thrown by the SIGKILL below.
    if (!hasCode(error, 'EPERM')) throw error;
  }

  // A group may still contain children after the leader has exited.
  const deadline: number = performance.now() + graceMs;
  for (;;) {
    if (!tools.posix(target.pid, 0)) return;
    const remaining: number = deadline - performance.now();
    if (remaining <= 0) break;
    await tools.pause(Math.min(remaining, 20));
  }
  tools.posix(target.pid, 'SIGKILL');
}

export async function stopOwnedTree(
  target: TreeTarget,
  signal: NodeJS.Signals,
  graceMs: number,
  tools: TreeTools = { posix, windows, windowsRoot, windowsRuns, windowsChildren, pause },
): Promise<void> {
  if (!Number.isSafeInteger(target.pid) || target.pid < 2 || target.pid === process.pid) return;
  try {
    if (target.platform === 'win32') await stopWindows(target, signal, graceMs, tools);
    else await stopPosix(target, signal, graceMs, tools);
  } catch (cause: unknown) {
    throw new ProcessTreeError(cause);
  }
}
