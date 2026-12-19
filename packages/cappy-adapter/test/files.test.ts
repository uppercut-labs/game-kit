import { createHash } from 'node:crypto';
import { appendFile, mkdir, mkdtemp, rename, rm, truncate, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { fileSha256, followLines, type FollowLinesOptions, type LineFollower } from '../src/index.js';

let folders: string[] = [];
let followers: LineFollower[] = [];
afterEach(async (): Promise<void> => {
  for (const follower of followers.splice(0)) await follower.stop().catch((): void => undefined);
  for (const folder of folders.splice(0)) await rm(folder, { recursive: true, force: true });
});

async function tempFolder(): Promise<string> {
  const folder: string = await mkdtemp(path.join(tmpdir(), 'cappy-adapter-'));
  folders.push(folder);
  return folder;
}

function pause(ms: number): Promise<void> {
  return new Promise((resolve: () => void): void => { setTimeout(resolve, ms); });
}

/** Polls until `condition` holds, failing after `timeoutMs`. */
async function until(condition: () => boolean, timeoutMs: number = 2000): Promise<void> {
  const deadline: number = Date.now() + timeoutMs;
  while (!condition()) {
    if (Date.now() > deadline) throw new Error('timed out waiting for the condition');
    await pause(5);
  }
}

type CollectedLines = { readonly lines: string[]; readonly follower: LineFollower };

/** Starts a follower that collects its lines, and stops it after the test. */
function collect(file: string, options: FollowLinesOptions = {}): CollectedLines {
  let lines: string[] = [];
  let follower: LineFollower = followLines(file, (line: string): void => void lines.push(line), { intervalMs: 10, ...options });
  followers.push(follower);
  return { lines, follower };
}

describe('fileSha256', (): void => {
  it('hashes a file as lowercase hex, across many stream chunks', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'disc.iso');
    let bytes: Buffer = Buffer.alloc(3 * 1024 * 1024 + 7);
    for (let index: number = 0; index < bytes.length; index += 1) bytes[index] = (index * 31) & 0xff;
    await writeFile(file, bytes);
    expect(await fileSha256(file)).toBe(createHash('sha256').update(bytes).digest('hex'));
  });

  it('hashes an empty file and rejects a missing one', async (): Promise<void> => {
    const folder: string = await tempFolder();
    await writeFile(path.join(folder, 'empty'), '');
    expect(await fileSha256(path.join(folder, 'empty'))).toBe('e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855');
    await expect(fileSha256(path.join(folder, 'missing'))).rejects.toMatchObject({ code: 'ENOENT' });
  });
});

describe('followLines', (): void => {
  it('delivers only lines written after the call by default, in order', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, 'old one\nold two\n');
    let { lines }: CollectedLines = collect(file);
    await appendFile(file, 'new one\nnew two\n');
    await appendFile(file, 'new three\n');
    await until((): boolean => lines.length >= 3);
    expect(lines).toEqual(['new one', 'new two', 'new three']);
  });

  it('delivers what the file already holds with from: start', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, 'old one\nold two\n');
    let { lines }: CollectedLines = collect(file, { from: 'start' });
    await until((): boolean => lines.length >= 2);
    await appendFile(file, 'new\n');
    await until((): boolean => lines.length >= 3);
    expect(lines).toEqual(['old one', 'old two', 'new']);
  });

  it('waits for a file that does not exist yet and reads it from its start', async (): Promise<void> => {
    const folder: string = await tempFolder();
    const file: string = path.join(folder, 'card', 'events.txt');
    let { lines }: CollectedLines = collect(file);
    await pause(40);
    await mkdir(path.dirname(file));
    await writeFile(file, 'first\nsecond\n');
    await until((): boolean => lines.length >= 2);
    expect(lines).toEqual(['first', 'second']);
  });

  it('holds a partial last line until its newline arrives', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let { lines }: CollectedLines = collect(file);
    await appendFile(file, 'one\npar');
    await until((): boolean => lines.length >= 1);
    await pause(40);
    expect(lines).toEqual(['one']);
    await appendFile(file, 'tial\n');
    await until((): boolean => lines.length >= 2);
    expect(lines).toEqual(['one', 'partial']);
  });

  it('strips both line endings and keeps a lone carriage return and empty lines', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let { lines }: CollectedLines = collect(file);
    await appendFile(file, 'dos\r\nunix\n\r\na\rb\n');
    await until((): boolean => lines.length >= 4);
    expect(lines).toEqual(['dos', 'unix', '', 'a\rb']);
  });

  it('keeps a CRLF whole when the CR and the LF arrive in different reads', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let { lines }: CollectedLines = collect(file);
    await appendFile(file, 'one\r\ntwo\r');
    await until((): boolean => lines.length >= 1);
    await appendFile(file, '\n');
    await until((): boolean => lines.length >= 2);
    expect(lines).toEqual(['one', 'two']);
  });

  it('keeps a multi-byte character whole when it is split across two reads', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let { lines }: CollectedLines = collect(file);
    const text: Buffer = Buffer.from('é and 🎮\n');
    const split: number = text.indexOf(Buffer.from('🎮')) + 2;
    await appendFile(file, Buffer.concat([Buffer.from('ready\n'), text.subarray(0, 1)]));
    await until((): boolean => lines.length >= 1);
    await appendFile(file, text.subarray(1, split));
    await pause(30);
    await appendFile(file, text.subarray(split));
    await until((): boolean => lines.length >= 2);
    expect(lines).toEqual(['ready', 'é and 🎮']);
  });

  it('starts again from the start when the file is truncated', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, 'a long first line\nsecond\n');
    let { lines }: CollectedLines = collect(file, { from: 'start' });
    await until((): boolean => lines.length >= 2);
    await truncate(file, 0);
    await appendFile(file, 'after\n');
    await until((): boolean => lines.length >= 3);
    expect(lines).toEqual(['a long first line', 'second', 'after']);
  });

  it('reads a replacement of equal size from zero and discards the previous partial line', async (): Promise<void> => {
    const folder: string = await tempFolder();
    const file: string = path.join(folder, 'emu.log');
    const replacement: string = path.join(folder, 'replacement.log');
    await writeFile(file, 'old\npart');
    let { lines, follower }: CollectedLines = collect(file, { from: 'start' });
    await until((): boolean => lines.length === 1);
    await writeFile(replacement, 'new\nend\n');
    await rename(replacement, file);
    await follower.stop();
    expect(lines).toEqual(['old', 'new', 'end']);
  });

  it('resets the decoder and an unfinished line when a truncate is observed', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, Buffer.concat([Buffer.from('long-enough\npartial'), Buffer.from([0xe2])]));
    let { lines, follower }: CollectedLines = collect(file, { from: 'start' });
    await until((): boolean => lines.length === 1);
    await writeFile(file, 'ok\n');
    await follower.stop();
    expect(lines).toEqual(['long-enough', 'ok']);
  });

  it('delivers many lines from many writes exactly once, in order', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let { lines }: CollectedLines = collect(file, { intervalMs: 1 });
    let expected: string[] = [];
    for (let batch: number = 0; batch < 50; batch += 1) {
      let text: string = '';
      for (let index: number = 0; index < 20; index += 1) {
        const line: string = `line ${batch}.${index} ${'x'.repeat(index * 300)}`;
        expected.push(line);
        text += `${line}\n`;
      }
      await appendFile(file, text);
    }
    await until((): boolean => lines.length >= expected.length, 5000);
    expect(lines).toEqual(expected);
  });

  it('reads once more on stop, so lines written just before the writer exited arrive', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let { lines, follower }: CollectedLines = collect(file, { intervalMs: 60_000 });
    await pause(20);
    await appendFile(file, 'last words\nunfinished');
    await follower.stop();
    expect(lines).toEqual(['last words']);
    await appendFile(file, '\nlater\n');
    await pause(30);
    expect(lines).toEqual(['last words']);
  });

  it('can be stopped twice', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    let { follower }: CollectedLines = collect(file);
    await follower.stop();
    await expect(follower.stop()).resolves.toBeUndefined();
  });

  it('stops when its signal aborts', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let controller: AbortController = new AbortController();
    let { lines, follower }: CollectedLines = collect(file, { signal: controller.signal });
    await appendFile(file, 'before\n');
    await until((): boolean => lines.length >= 1);
    controller.abort();
    await follower.stop();
    await appendFile(file, 'after\n');
    await pause(40);
    expect(lines).toEqual(['before']);
  });

  it('does nothing with a signal that has already aborted', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, 'old\n');
    let { lines, follower }: CollectedLines = collect(file, { from: 'start', signal: AbortSignal.abort() });
    await pause(40);
    await follower.stop();
    expect(lines).toEqual([]);
  });

  it('passes an error thrown by onLine to onError and keeps going', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let lines: string[] = [];
    let errors: unknown[] = [];
    let follower: LineFollower = followLines(
      file,
      (line: string): void => {
        if (line === 'bad') throw new Error('cannot parse bad');
        lines.push(line);
      },
      { intervalMs: 10, onError: (error: unknown): void => void errors.push(error) },
    );
    followers.push(follower);
    await appendFile(file, 'good\nbad\nalso good\n');
    await until((): boolean => lines.length >= 2);
    await follower.stop();
    expect(lines).toEqual(['good', 'also good']);
    expect(errors).toHaveLength(1);
    expect(errors[0]).toMatchObject({ message: 'cannot parse bad' });
  });

  it('stops at an error thrown by onLine when there is no onError, and stop rejects with it', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'emu.log');
    await writeFile(file, '');
    let lines: string[] = [];
    const failure: Error = new Error('cannot parse bad');
    let follower: LineFollower = followLines(
      file,
      (line: string): void => {
        if (line === 'bad') throw failure;
        lines.push(line);
      },
      { intervalMs: 10 },
    );
    followers.push(follower);
    await appendFile(file, 'good\nbad\nnever\n');
    await until((): boolean => lines.length >= 1);
    await pause(40);
    await appendFile(file, 'later\n');
    await pause(40);
    await expect(follower.stop()).rejects.toBe(failure);
    expect(lines).toEqual(['good']);
  });

  it('routes a read error to onError, or stops and rejects stop without one', async (): Promise<void> => {
    const folder: string = await tempFolder();
    let errors: unknown[] = [];
    let routed: LineFollower = followLines(folder, (): void => undefined, { from: 'start', intervalMs: 10, onError: (error: unknown): void => void errors.push(error) });
    followers.push(routed);
    await until((): boolean => errors.length >= 1);
    await routed.stop();
    expect(String(errors[0])).toContain('is not a file');

    let unrouted: LineFollower = followLines(folder, (): void => undefined, { from: 'start', intervalMs: 10 });
    followers.push(unrouted);
    await pause(40);
    await expect(unrouted.stop()).rejects.toThrow(/is not a file/);
  });

  it('refuses an interval that is not a positive number', (): void => {
    expect((): LineFollower => followLines('x', (): void => undefined, { intervalMs: 0 })).toThrow(RangeError);
    expect((): LineFollower => followLines('x', (): void => undefined, { intervalMs: Number.NaN })).toThrow(RangeError);
  });
});
