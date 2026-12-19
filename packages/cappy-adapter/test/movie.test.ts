import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import {
  CappyAdapterError,
  countMovieFrames,
  FRAME_RATE_ENV,
  frameTimeMs,
  MOVIE_AUDIO_NAME,
  type MovieLaunch,
  movieFrameName,
  movieFramePath,
  readMovieLaunch,
} from '../src/index.js';

let folders: string[] = [];
afterEach(async (): Promise<void> => {
  for (const folder of folders.splice(0)) await rm(folder, { recursive: true, force: true });
});

async function tempFolder(): Promise<string> {
  const folder: string = await mkdtemp(path.join(tmpdir(), 'cappy-adapter-'));
  folders.push(folder);
  return folder;
}

function thrown(action: () => unknown): CappyAdapterError {
  try {
    action();
  } catch (error: unknown) {
    if (error instanceof CappyAdapterError) return error;
    throw error;
  }
  throw new Error('expected a throw');
}

describe('movie frame names', (): void => {
  it('numbers frames with eight digits', (): void => {
    expect(movieFrameName(0)).toBe('frame00000000.png');
    expect(movieFrameName(42)).toBe('frame00000042.png');
    expect(movieFrameName(99_999_999)).toBe('frame99999999.png');
    expect(movieFramePath(path.join('out', 'movie'), 7)).toBe(path.join('out', 'movie', 'frame00000007.png'));
  });

  it('refuses a negative, fractional, non-finite or nine-digit frame number', (): void => {
    for (const frame of [-1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, 100_000_000]) {
      expect((): string => movieFrameName(frame)).toThrow(RangeError);
      expect((): string => movieFramePath('out', frame)).toThrow(RangeError);
    }
  });

  it('names the audio track and the frame rate variable', (): void => {
    expect(MOVIE_AUDIO_NAME).toBe('frame.wav');
    expect(FRAME_RATE_ENV).toBe('CAPPY_FRAME_RATE');
  });
});

describe('countMovieFrames', (): void => {
  it('counts only files named like a movie frame', async (): Promise<void> => {
    const folder: string = await tempFolder();
    for (const frame of [0, 1, 2]) await writeFile(movieFramePath(folder, frame), '');
    for (const name of [MOVIE_AUDIO_NAME, 'frame0001.png', 'frame00000003.jpg', 'frame000000004.png', 'xframe00000005.png', 'notes.txt']) {
      await writeFile(path.join(folder, name), '');
    }
    await mkdir(path.join(folder, 'frame00000006.png'));
    expect(await countMovieFrames(folder)).toBe(3);
  });

  it('does not disguise a plain file as a missing directory', async (): Promise<void> => {
    const file: string = path.join(await tempFolder(), 'not-a-directory');
    await writeFile(file, '');
    await expect(countMovieFrames(file)).rejects.toMatchObject({ code: 'ENOTDIR' });
  });

  it('counts an empty or missing folder as 0', async (): Promise<void> => {
    const folder: string = await tempFolder();
    expect(await countMovieFrames(folder)).toBe(0);
    expect(await countMovieFrames(path.join(folder, 'missing'))).toBe(0);
  });
});

describe('frameTimeMs', (): void => {
  it('gives frame k the time k * 1000 / fps', (): void => {
    expect(frameTimeMs(0, 60)).toBe(0);
    expect(frameTimeMs(60, 60)).toBe(1000);
    expect(frameTimeMs(1, 50)).toBe(20);
    expect(frameTimeMs(3, 30)).toBe(100);
  });
});

describe('readMovieLaunch', (): void => {
  const env: NodeJS.ProcessEnv = { [FRAME_RATE_ENV]: '60' };

  it('is undefined when the launch has no movie option', (): void => {
    expect(readMovieLaunch([], env)).toBeUndefined();
    expect(readMovieLaunch(['--frames-dir', 'out'], env)).toBeUndefined();
    expect(readMovieLaunch(['--frames-dir', 'out'], {})).toBeUndefined();
  });

  it('reads --movie-dir in both spellings with the frame rate', (): void => {
    expect(readMovieLaunch(['--movie-dir', '/tmp/movie'], env)).toEqual({ directory: '/tmp/movie', frameRate: 60 });
    expect(readMovieLaunch(['x', '--movie-dir=/tmp/movie'], { [FRAME_RATE_ENV]: '1' })).toEqual({ directory: '/tmp/movie', frameRate: 1 });
    expect(readMovieLaunch(['--movie-dir', 'out'], { [FRAME_RATE_ENV]: '240' })).toEqual({ directory: 'out', frameRate: 240 });
  });

  it('takes the folder of --movie-file', (): void => {
    const file: string = path.join('captures', 'movie', 'frame.png');
    expect(readMovieLaunch(['--movie-file', file], env)).toEqual({ directory: path.join('captures', 'movie'), frameRate: 60 });
    expect(readMovieLaunch([`--movie-file=${file}`], env)).toEqual({ directory: path.join('captures', 'movie'), frameRate: 60 });
  });

  it('prefers --movie-dir when both options are given', (): void => {
    expect(readMovieLaunch(['--movie-file', path.join('a', 'b.png'), '--movie-dir', 'c'], env)).toEqual({ directory: 'c', frameRate: 60 });
  });

  it('refuses a movie option with no value', (): void => {
    for (const argv of [['--movie-dir'], ['--movie-dir', '--other'], ['--movie-dir='], ['--movie-file']]) {
      expect(thrown((): MovieLaunch | undefined => readMovieLaunch(argv, env)).code).toBe('MOVIE_DIR_INVALID');
    }
  });

  it('refuses a missing frame rate and says so', (): void => {
    const error: CappyAdapterError = thrown((): MovieLaunch | undefined => readMovieLaunch(['--movie-dir', 'out'], {}));
    expect(error).toBeInstanceOf(CappyAdapterError);
    expect(error.code).toBe('FRAME_RATE_INVALID');
    expect(error.message).toContain(`${FRAME_RATE_ENV} is not set`);
  });

  it('refuses a frame rate that is not a whole number from 1 to 240 and says what the variable held', (): void => {
    for (const value of ['', '0', '241', '1000', '-5', '29.97', '60.0', ' 60', '60fps', 'abc']) {
      const error: CappyAdapterError = thrown((): MovieLaunch | undefined => readMovieLaunch(['--movie-dir', 'out'], { [FRAME_RATE_ENV]: value }));
      expect(error.code).toBe('FRAME_RATE_INVALID');
      expect(error.message).toContain(`holds "${value}"`);
    }
  });

  it('reads the process arguments and environment by default', (): void => {
    const savedArgs: string[] = process.argv;
    const savedRate: string | undefined = process.env[FRAME_RATE_ENV];
    try {
      process.argv = [process.execPath, 'adapter.js', '--movie-dir', 'from-argv'];
      process.env[FRAME_RATE_ENV] = '30';
      expect(readMovieLaunch()).toEqual({ directory: 'from-argv', frameRate: 30 });
    } finally {
      process.argv = savedArgs;
      if (savedRate === undefined) delete process.env[FRAME_RATE_ENV];
      else process.env[FRAME_RATE_ENV] = savedRate;
    }
  });
});
