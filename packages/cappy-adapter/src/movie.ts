import type { Dirent } from 'node:fs';
import { readdir } from 'node:fs/promises';
import path from 'node:path';
import { optionValue } from './env.js';
import { CappyAdapterError } from './errors.js';
import { isMissingFile } from './file-errors.js';

export const FRAME_RATE_ENV: 'CAPPY_FRAME_RATE' = 'CAPPY_FRAME_RATE';
export const MOVIE_AUDIO_NAME: 'frame.wav' = 'frame.wav';
const MAX_FRAME_RATE: 240 = 240;
const MAX_FRAME: 99_999_999 = 99_999_999;
const FRAME_FILE: RegExp = /^frame\d{8}\.png$/;

/** The output folder and whole frame rate requested by Cappy's movie recorder. */
export type MovieLaunch = {
  readonly directory: string;
  readonly frameRate: number;
};

/** The zero-based frame file name, e.g. frame00000042.png. */
export function movieFrameName(frame: number): string {
  if (!Number.isInteger(frame) || frame < 0 || frame > MAX_FRAME) {
    throw new RangeError(`a movie frame number is a whole number from 0 to ${MAX_FRAME}, got ${String(frame)}`);
  }
  return `frame${String(frame).padStart(8, '0')}.png`;
}

export function movieFramePath(directory: string, frame: number): string {
  return path.join(directory, movieFrameName(frame));
}

export type MovieFrameInventory = {
  readonly count: number;
  readonly contiguous: boolean;
};

export async function inspectMovieFrames(directory: string): Promise<MovieFrameInventory> {
  let entries: readonly Dirent[];
  try {
    entries = await readdir(directory, { withFileTypes: true });
  } catch (error: unknown) {
    if (isMissingFile(error)) return { count: 0, contiguous: true };
    throw error;
  }
  let count: number = 0;
  let maxFrame: number = -1;
  for (const entry of entries) {
    if (!entry.isFile() || !FRAME_FILE.test(entry.name)) continue;
    count += 1;
    maxFrame = Math.max(maxFrame, Number(entry.name.slice(5, 13)));
  }
  // Every name has exactly one representation, so max = count - 1 proves the zero-based range has no gaps.
  return { count, contiguous: maxFrame === count - 1 };
}

/** Count matching regular files, not directories, symlinks or the audio track. A missing directory holds zero. */
export async function countMovieFrames(directory: string): Promise<number> {
  return (await inspectMovieFrames(directory)).count;
}

export function frameTimeMs(frame: number, frameRate: number): number {
  return (frame * 1000) / frameRate;
}

function movieOption(argv: readonly string[], name: '--movie-dir' | '--movie-file'): string | undefined {
  if (!argv.some((arg: string): boolean => arg === name || arg.startsWith(`${name}=`))) return undefined;
  const value: string | undefined = optionValue(argv, name);
  if (value === undefined || value === '') throw new CappyAdapterError('MOVIE_DIR_INVALID', `${name} has no value`);
  return value;
}

function parseFrameRate(raw: string | undefined): number {
  const frameRate: number = raw !== undefined && /^\d{1,3}$/.test(raw) ? Number(raw) : Number.NaN;
  if (frameRate >= 1 && frameRate <= MAX_FRAME_RATE) return frameRate;
  const held: string = raw === undefined ? 'is not set' : `holds "${raw}"`;
  throw new CappyAdapterError(
    'FRAME_RATE_INVALID',
    `${FRAME_RATE_ENV} ${held}; a movie launch needs a whole number from 1 to ${MAX_FRAME_RATE}`,
  );
}

/** Non-movie launches have no movie option. A supplied option without a folder, or a bad frame rate, is an error. */
export function readMovieLaunch(
  argv: readonly string[] = process.argv.slice(2),
  env: NodeJS.ProcessEnv = process.env,
): MovieLaunch | undefined {
  let directory: string | undefined = movieOption(argv, '--movie-dir');
  if (directory === undefined) {
    const file: string | undefined = movieOption(argv, '--movie-file');
    if (file === undefined) return undefined;
    directory = path.dirname(file);
  }
  return { directory, frameRate: parseFrameRate(env[FRAME_RATE_ENV]) };
}
