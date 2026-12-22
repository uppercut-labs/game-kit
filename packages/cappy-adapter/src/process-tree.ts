import { execFile } from 'node:child_process';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

export type TreeTarget = {
  readonly pid: number;
  readonly platform: NodeJS.Platform;
  readonly rootExited: () => boolean;
  /** Called before a Windows tree is ended by force, which Windows reports as exit code 1 and no signal. */
  readonly onForce?: () => void;
};

interface TreeTools {
  posix(pid: number, signal: NodeJS.Signals | 0): boolean;
  windows(pid: number, force: boolean): Promise<boolean>;
  /** Ends one Windows process at once, without its children. */
  windowsRoot(pid: number): void;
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

function windows(pid: number, force: boolean): Promise<boolean> {
  const root: string = process.env['SystemRoot'] ?? 'C:\\Windows';
  const executable: string = path.win32.join(root, 'System32', 'taskkill.exe');
  return new Promise<boolean>((resolve: (worked: boolean) => void, reject: (error: Error) => void): void => {
    execFile(
      executable,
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

function pause(ms: number): Promise<void> {
  return sleep(ms);
}

async function waitForRoot(target: TreeTarget, ms: number, tools: TreeTools): Promise<boolean> {
  const deadline: number = performance.now() + ms;
  while (!target.rootExited()) {
    const remaining: number = deadline - performance.now();
    if (remaining <= 0) return false;
    await tools.pause(Math.min(remaining, 20));
  }
  return true;
}

async function stopWindows(target: TreeTarget, signal: NodeJS.Signals, graceMs: number, tools: TreeTools): Promise<void> {
  if (target.rootExited()) return;
  if (signal !== 'SIGKILL') {
    // A console process refuses the polite request, and the request itself can fail. Either way the forced stop follows.
    const asked: boolean = await tools.windows(target.pid, false).catch((): boolean => false);
    if (target.rootExited() || (asked && (await waitForRoot(target, graceMs, tools)))) return;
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
  tools: TreeTools = { posix, windows, windowsRoot, pause },
): Promise<void> {
  if (!Number.isSafeInteger(target.pid) || target.pid < 2 || target.pid === process.pid) return;
  try {
    if (target.platform === 'win32') await stopWindows(target, signal, graceMs, tools);
    else await stopPosix(target, signal, graceMs, tools);
  } catch (cause: unknown) {
    throw new ProcessTreeError(cause);
  }
}
