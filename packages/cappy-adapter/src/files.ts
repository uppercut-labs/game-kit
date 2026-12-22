import { createHash, type Hash } from 'node:crypto';
import { createReadStream, statSync, type Stats } from 'node:fs';
import { open, stat, type FileHandle } from 'node:fs/promises';
import { assertNever } from './assert-never.js';
import { detach } from './detach.js';
import { isMissingFile } from './file-errors.js';

/** The lowercase SHA-256 of the file, streamed so a large disc image need not fit in memory. */
export async function fileSha256(path: string): Promise<string> {
  let hash: Hash = createHash('sha256');
  const stream: AsyncIterable<unknown> = createReadStream(path);
  for await (const chunk of stream) {
    if (!Buffer.isBuffer(chunk)) throw new TypeError('Expected a binary file stream');
    hash.update(chunk);
  }
  return hash.digest('hex');
}

export type FollowLinesOptions = {
  /** 'end' (default) skips existing bytes; 'start' reads the entire file. */
  readonly from?: 'end' | 'start';
  /** Poll interval in milliseconds, 50 by default. */
  readonly intervalMs?: number;
  /** Aborting stops the follower, just like stop(). */
  readonly signal?: AbortSignal;
  /** Without this hook, the first error stops the follower and stop() rejects with it. */
  readonly onError?: (error: unknown) => void;
};

export interface LineFollower {
  /** Drain one final snapshot and stop. Repeated calls share the same result. */
  stop(): Promise<void>;
}

type TailAtFirstRead = { readonly kind: 'tail-at-first-read' };
type FilePosition = {
  readonly kind: 'position';
  readonly device: number;
  readonly inode: number;
  offset: number;
  partial: string;
  decoder: TextDecoder;
};
type WaitingForFile = { readonly kind: 'waiting-for-file' };
type Cursor = TailAtFirstRead | WaitingForFile | FilePosition;

type Following = { readonly kind: 'following' };
type Stopped = { readonly kind: 'stopped' };
type Failed = { readonly kind: 'failed'; readonly error: unknown };
type FollowerState = Following | Stopped | Failed;
const CHUNK_BYTES: number = 64 * 1024;

function position(stats: Stats, offset: number): FilePosition {
  return { kind: 'position', device: stats.dev, inode: stats.ino, offset, partial: '', decoder: new TextDecoder() };
}

function initialCursor(path: string, from: 'end' | 'start'): Cursor {
  if (from === 'start') return { kind: 'waiting-for-file' };
  try {
    const stats: Stats | undefined = statSync(path, { throwIfNoEntry: false });
    return stats === undefined ? { kind: 'waiting-for-file' } : position(stats, stats.size);
  } catch {
    // An unreadable file may become readable. Its current bytes still predate the follower.
    return { kind: 'tail-at-first-read' };
  }
}

function resumeCursor(cursor: Cursor, stats: Stats): FilePosition {
  switch (cursor.kind) {
    case 'waiting-for-file':
      return position(stats, 0);
    case 'tail-at-first-read':
      return position(stats, stats.size);
    case 'position':
      if (cursor.device !== stats.dev || cursor.inode !== stats.ino || stats.size < cursor.offset) {
        return position(stats, 0); // The previous partial line and UTF-8 sequence belonged to the old file.
      }
      return cursor;
    default:
      return assertNever(cursor);
  }
}

/**
 * Deliver complete LF or CRLF lines in order. A later-created, truncated or replaced file starts at zero.
 * Polling observes snapshots: a truncate-and-regrow between polls on the same file can be indistinguishable from an append.
 */
export function followLines(path: string, onLine: (line: string) => void, options: FollowLinesOptions = {}): LineFollower {
  const intervalMs: number = options.intervalMs ?? 50;
  if (!Number.isFinite(intervalMs) || intervalMs <= 0) {
    throw new RangeError(`intervalMs must be a positive number, got ${String(intervalMs)}`);
  }
  const { signal, onError }: FollowLinesOptions = options;
  let cursor: Cursor = initialCursor(path, options.from ?? 'end');
  let state: FollowerState = signal?.aborted ? { kind: 'stopped' } : { kind: 'following' };
  let timer: ReturnType<typeof setTimeout> | undefined;
  let inFlight: Promise<void> | undefined;
  let stopping: Promise<void> | undefined;

  function report(error: unknown): void {
    if (onError === undefined) {
      if (state.kind !== 'failed') state = { kind: 'failed', error };
      signal?.removeEventListener('abort', onAbort);
    } else {
      try {
        onError(error);
      } catch {
        // An error observer may not break delivery to the primary consumer.
      }
    }
  }

  function deliver(current: FilePosition, text: string): void {
    let start: number = 0;
    for (let end: number = text.indexOf('\n'); end !== -1; end = text.indexOf('\n', start)) {
      const line: string = current.partial + text.slice(start, end);
      current.partial = '';
      try {
        onLine(line.endsWith('\r') ? line.slice(0, -1) : line);
      } catch (error: unknown) {
        report(error);
        if (state.kind === 'failed') return;
      }
      start = end + 1;
    }
    current.partial += text.slice(start);
  }

  async function readSnapshot(): Promise<void> {
    try {
      const observed: Stats = await stat(path);
      if (!observed.isFile()) throw new Error(`${path} is not a file`);
      cursor = resumeCursor(cursor, observed);
      if (cursor.offset === observed.size) return;

      let file: FileHandle = await open(path, 'r');
      try {
        // A writer may replace the path between stat() and open(). Read the object we actually opened.
        const opened: Stats = await file.stat();
        if (!opened.isFile()) throw new Error(`${path} is not a file`);
        let current: FilePosition = resumeCursor(cursor, opened);
        cursor = current;
        let buffer: Buffer = Buffer.alloc(CHUNK_BYTES);
        while (current.offset < opened.size && state.kind !== 'failed') {
          const remaining: number = opened.size - current.offset;
          const { bytesRead }: { bytesRead: number } = await file.read(buffer, 0, Math.min(CHUNK_BYTES, remaining), current.offset);
          if (bytesRead === 0) break;
          current.offset += bytesRead;
          deliver(current, current.decoder.decode(buffer.subarray(0, bytesRead), { stream: true }));
        }
      } finally {
        await file.close();
      }
    } catch (error: unknown) {
      if (!isMissingFile(error)) throw error;
      cursor = { kind: 'waiting-for-file' };
    }
  }

  async function tick(): Promise<void> {
    timer = undefined;
    if (state.kind !== 'following') return;
    inFlight = readSnapshot().catch(report);
    await inFlight;
    if (state.kind === 'following') timer = setTimeout((): void => detach(tick()), intervalMs);
  }

  function throwIfFailed(): void {
    if (state.kind === 'failed') throw state.error;
  }

  async function finish(): Promise<void> {
    const shouldDrain: boolean = state.kind === 'following';
    if (shouldDrain) state = { kind: 'stopped' };
    if (timer !== undefined) clearTimeout(timer);
    signal?.removeEventListener('abort', onAbort);
    await inFlight;
    if (shouldDrain && state.kind !== 'failed') await readSnapshot().catch(report);
    throwIfFailed();
  }

  function stop(): Promise<void> {
    stopping ??= finish();
    return stopping;
  }

  function onAbort(): void {
    // Event handlers cannot return a result; the caller can still observe the same failure via stop().
    void stop().catch((): void => undefined);
  }

  if (state.kind === 'following') {
    signal?.addEventListener('abort', onAbort, { once: true });
    timer = setTimeout((): void => detach(tick()), 0);
  }
  return { stop };
}
