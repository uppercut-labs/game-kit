import { execFile } from 'node:child_process';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';

export type TreeTarget = {
  readonly pid: number;
  readonly platform: NodeJS.Platform;
  readonly rootExited: () => boolean;
};

interface TreeTools {
  posix(pid: number, signal: NodeJS.Signals | 0): boolean;
  windows(pid: number, force: boolean): Promise<boolean>;
  pause(ms: number): Promise<void>;
}

export class ProcessTreeError extends Error {
  readonly code: 'PROCESS_CLEANUP_FAILED' = 'PROCESS_CLEANUP_FAILED';

  constructor(cause: unknown) {
    super('could not stop the supervised process tree', { cause });
    this.name = 'ProcessTreeError';
  }
}

function posix(pid: number, signal: NodeJS.Signals | 0): boolean {
  try {
    return process.kill(-pid, signal);
  } catch (error: unknown) {
    if (typeof error === 'object' && error !== null && 'code' in error && error.code === 'ESRCH') return false;
    throw error;
  }
}

/** Standard Windows tree termination with an argument vector, not a shell or image-name match. */
export function windowsTreeArgs(pid: number, force: boolean): readonly string[] {
  return ['/PID', String(pid), '/T', ...(force ? ['/F'] : [])];
}

function windows(pid: number, force: boolean): Promise<boolean> {
  const root: string = process.env['SystemRoot'] ?? 'C:\\Windows';
  const executable: string = path.win32.join(root, 'System32', 'taskkill.exe');
  return new Promise<boolean>((resolve: (worked: boolean) => void, reject: (error: Error) => void): void => {
    execFile(executable, windowsTreeArgs(pid, force), { windowsHide: true, timeout: 2_000 }, (error: Error | null): void => {
      if (error === null) resolve(true);
      else if ('code' in error && typeof error.code === 'number') resolve(false);
      else reject(error);
    });
  });
}

function pause(ms: number): Promise<void> {
  return sleep(ms);
}

async function stopWindows(target: TreeTarget, signal: NodeJS.Signals, graceMs: number, tools: TreeTools): Promise<void> {
  if (target.rootExited()) return;
  if (signal !== 'SIGKILL') {
    const signalled: boolean = await tools.windows(target.pid, false);
    if (target.rootExited()) return;
    if (signalled) {
      const deadline: number = performance.now() + graceMs;
      while (!target.rootExited()) {
        const remaining: number = deadline - performance.now();
        if (remaining <= 0) break;
        await tools.pause(Math.min(remaining, 20));
      }
    }
  }
  if (!target.rootExited() && !(await tools.windows(target.pid, true)) && !target.rootExited()) {
    throw new Error('Windows did not stop the process tree');
  }
}

async function stopPosix(target: TreeTarget, signal: NodeJS.Signals, graceMs: number, tools: TreeTools): Promise<void> {
  if (!tools.posix(target.pid, signal) || signal === 'SIGKILL') return;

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
  tools: TreeTools = { posix, windows, pause },
): Promise<void> {
  if (!Number.isSafeInteger(target.pid) || target.pid < 2 || target.pid === process.pid) return;
  try {
    if (target.platform === 'win32') await stopWindows(target, signal, graceMs, tools);
    else await stopPosix(target, signal, graceMs, tools);
  } catch (cause: unknown) {
    throw new ProcessTreeError(cause);
  }
}
