import { constants } from 'node:fs';
import { copyFile, stat } from 'node:fs/promises';
import path from 'node:path';
import type { AdapterHandler, Operation, OperationContext, OperationResult, ScenarioRequest } from './client.js';
import { armDeadline, cancelledError, checkDelay, timeoutError } from './deadline.js';
import { CappyAdapterError, failureMessage } from './errors.js';
import { frameTimeMs, inspectMovieFrames, MOVIE_AUDIO_NAME, movieFramePath, readMovieLaunch } from './movie.js';
import type { MovieFrameInventory, MovieLaunch } from './movie.js';
import { ProcessSupervisor } from './process.js';
import type { ProcessOptions } from './process.js';
import { ERROR_CODES } from './protocol.js';
import type { ScenarioDefinition } from './protocol.js';

type RenderProcessOptions = Omit<ProcessOptions, 'signal' | 'timeoutMs' | 'graceMs'>;

export type OfflineRenderRequest = {
  readonly scenario: ScenarioRequest;
  readonly movie: MovieLaunch;
  readonly signal: AbortSignal;
  readonly framePath: (frame: number) => string;
  /** Runs a subprocess inside this operation's deadline and cancellation scope. */
  readonly run: (command: string, args?: readonly string[], options?: RenderProcessOptions) => Promise<string>;
};

export type OfflineRenderEvent = {
  readonly name: string;
  /** The zero-based rendered frame that first shows the event. */
  readonly frame: number;
  readonly payload?: unknown;
};

export type OfflineRenderOutput = {
  /** Optional WAV to put beside the frames as frame.wav. May already be in that location. */
  readonly audioPath?: string;
  /** Sent in this order once the frames are checked, before the operation completes. */
  readonly events?: readonly OfflineRenderEvent[];
  /** Deletes the renderer's own files. Runs after the audio is copied, and not at all when the render failed. */
  readonly cleanUp?: () => void | Promise<void>;
  readonly result?: Readonly<Record<string, unknown>>;
};

export type OfflineRendererOptions = {
  readonly scenarios: readonly ScenarioDefinition[];
  readonly render: (request: OfflineRenderRequest) => OfflineRenderOutput | void | Promise<OfflineRenderOutput | void>;
  readonly timeoutMs?: number;
  readonly graceMs?: number;
  readonly argv?: readonly string[];
  readonly env?: NodeJS.ProcessEnv;
};

export type OfflineRenderer = {
  readonly scenarios: readonly ScenarioDefinition[];
  readonly capabilities: readonly string[];
  readonly handler: AdapterHandler;
  readonly supervisor: ProcessSupervisor;
};

async function requireMovie(options: OfflineRendererOptions): Promise<MovieLaunch> {
  const launch: MovieLaunch | undefined = readMovieLaunch(options.argv, options.env);
  if (launch === undefined) throw new CappyAdapterError('MOVIE_DIR_INVALID', 'the offline renderer needs --movie-dir or --movie-file');
  try {
    if (!(await stat(launch.directory)).isDirectory()) throw new Error('output is not a directory');
  } catch (error: unknown) {
    throw new CappyAdapterError('MOVIE_DIR_INVALID', `cannot use movie directory: ${failureMessage(error)}`);
  }
  return launch;
}

function requireRenderedFrames(events: readonly OfflineRenderEvent[], frames: number): void {
  for (const event of events) {
    if (Number.isInteger(event.frame) && event.frame >= 0 && event.frame < frames) continue;
    throw new CappyAdapterError(
      ERROR_CODES.OPERATION_FAILED,
      `event "${event.name}" is on frame ${event.frame}, but the renderer wrote frames 0 to ${frames - 1}`,
    );
  }
}

async function placeAudio(source: string, directory: string): Promise<void> {
  const destination: string = path.join(directory, MOVIE_AUDIO_NAME);
  try {
    if (!(await stat(source)).isFile()) throw new TypeError('audio output is not a file');
    if (path.resolve(source) !== path.resolve(destination)) await copyFile(source, destination, constants.COPYFILE_EXCL);
  } catch (error: unknown) {
    throw new CappyAdapterError('MOVIE_ENCODE_FAILED', `cannot place the movie's WAV track: ${failureMessage(error)}`);
  }
}

async function runRender(
  renderer: OfflineRendererOptions,
  request: ScenarioRequest,
  movie: MovieLaunch,
  context: OperationContext,
  supervisor: ProcessSupervisor,
  timeoutMs: number,
  graceMs: number,
): Promise<OperationResult> {
  let deadline: AbortController = new AbortController();
  const signal: AbortSignal = AbortSignal.any([context.signal, deadline.signal]);
  let timedOut: boolean = false;
  let rejectAbort: (error: CappyAdapterError) => void = (): void => undefined;
  const aborted: Promise<never> = new Promise<never>((_: (value: never) => void, reject: (error: CappyAdapterError) => void): void => {
    rejectAbort = reject;
  });

  function abortError(): CappyAdapterError {
    return timedOut ? timeoutError(timeoutMs, 'offline render') : cancelledError();
  }

  function onAbort(): void {
    rejectAbort(abortError());
  }

  async function render(): Promise<OperationResult> {
    const before: MovieFrameInventory = await inspectMovieFrames(movie.directory);
    if (before.count !== 0) {
      throw new CappyAdapterError('MOVIE_FRAMES_INVALID', 'the movie directory already has numbered frames');
    }
    if (signal.aborted) throw abortError();
    context.started({ frame: 0 });
    const outcome: OfflineRenderOutput | void = await renderer.render({
      scenario: request,
      movie,
      signal,
      framePath: (frame: number): string => movieFramePath(movie.directory, frame),
      run: (command: string, args?: readonly string[], options?: RenderProcessOptions): Promise<string> => {
        const running: Promise<string> = signal.aborted
          ? Promise.reject(abortError())
          : supervisor.run(command, args, { ...options, signal, graceMs });
        // Cleanup may interrupt work called and then abandoned by the renderer.
        running.catch((): void => undefined);
        return running;
      },
    });
    if (signal.aborted) throw abortError();
    if (supervisor.size !== 0) throw new CappyAdapterError('OPERATION_FAILED', 'render returned before its subprocesses exited');
    const frames: MovieFrameInventory = await inspectMovieFrames(movie.directory);
    if (frames.count === 0) throw new CappyAdapterError('MOVIE_FRAMES_MISSING', 'the offline renderer wrote no numbered frames');
    if (!frames.contiguous) throw new CappyAdapterError('MOVIE_FRAMES_INVALID', 'numbered frames must start at zero and contain no gaps');
    const events: readonly OfflineRenderEvent[] = outcome?.events ?? [];
    requireRenderedFrames(events, frames.count);
    if (outcome?.audioPath !== undefined) await placeAudio(outcome.audioPath, movie.directory);
    await outcome?.cleanUp?.();
    if (signal.aborted) throw abortError();
    for (const { name, frame, payload } of events) {
      context.event(name, frameTimeMs(frame, movie.frameRate), payload, { fields: { frame } });
    }
    return { result: { ...outcome?.result, frames: frames.count }, fields: { frame: frames.count } };
  }

  if (signal.aborted) throw abortError();
  const disarm: () => void = armDeadline(timeoutMs, (): void => {
    timedOut = true;
    deadline.abort();
  });
  signal.addEventListener('abort', onAbort, { once: true });
  try {
    return await Promise.race([render(), aborted]);
  } catch (error: unknown) {
    if (signal.aborted) throw abortError();
    throw error;
  } finally {
    disarm();
    signal.removeEventListener('abort', onAbort);
    deadline.abort();
    await supervisor.stopAll();
  }
}

/** Returns the scenarios, capability, handler and owned supervisor to spread into runAdapter. */
export function createOfflineRenderer(options: OfflineRendererOptions): OfflineRenderer {
  const timeoutMs: number = options.timeoutMs ?? 300_000;
  const graceMs: number = options.graceMs ?? 250;
  checkDelay(timeoutMs, 'timeoutMs');
  checkDelay(graceMs, 'graceMs', true);
  let supervisor: ProcessSupervisor = new ProcessSupervisor();
  return {
    scenarios: options.scenarios,
    capabilities: ['scenarios', 'frame_exact'],
    supervisor,
    handler: {
      async prepareScenario(request: ScenarioRequest): Promise<Operation> {
        const movie: MovieLaunch = await requireMovie(options);
        return {
          start(context: OperationContext): Promise<OperationResult> {
            return runRender(options, request, movie, context, supervisor, timeoutMs, graceMs);
          },
        };
      },
    },
  };
}
