import path from 'node:path';
import {
  type OfflineRenderRequest,
  type OfflineRenderer,
  type OfflineRendererOptions,
  createOfflineRenderer,
} from '@uppercut-labs/cappy-adapter';
import { type FlycastScriptRun, runFlycastScript } from './run.js';

/** What one scenario runs. The movie folder, run folder and timeout come from the renderer. */
export interface FlycastJob extends Omit<FlycastScriptRun, 'runDir' | 'movie' | 'timeoutMs' | 'exitGraceMs'> {
  /** The console's vblank rate. Defaults to 60; use 50 for a PAL game. */
  vblankHz?: number;
}

export interface FlycastRendererOptions extends Omit<OfflineRendererOptions, 'render'> {
  /** Each operation gets `<workDir>/<operation id>/`. */
  workDir: string;
  /** Picks the script, settings and parameters for a scenario. This is where a game's own rules live. */
  job: (request: OfflineRenderRequest) => FlycastJob | Promise<FlycastJob>;
  /** How long Flycast has to close by itself after the script ends. Defaults to 15000. */
  exitGraceMs?: number;
}

/**
 * A Cappy frame-exact renderer backed by Flycast: the scenario's Lua script writes the movie's frames with
 * `driver:movieFrame()` and, with `driver:startAudio()`, its `frame.wav`. What it marks with `driver:event` is sent to
 * Cappy as adapter events on their movie frames. Spread the result into `runAdapter`.
 */
export function createFlycastRenderer(options: FlycastRendererOptions): OfflineRenderer {
  const { workDir, job, exitGraceMs, ...renderer } = options;
  const timeoutMs = renderer.timeoutMs ?? 300_000;
  const offline: OfflineRenderer = createOfflineRenderer({
    ...renderer,
    timeoutMs,
    render: async (request: OfflineRenderRequest) => {
      const { vblankHz, ...run } = await job(request);
      const result = await runFlycastScript(
        {
          ...run,
          runDir: path.join(workDir, request.scenario.op),
          movie: { directory: request.movie.directory, frameRate: request.movie.frameRate, ...(vblankHz === undefined ? {} : { vblankHz }) },
          timeoutMs,
          ...(exitGraceMs === undefined ? {} : { exitGraceMs }),
        },
        { signal: request.signal, supervisor: offline.supervisor },
      );
      return {
        ...(result.audioPath === undefined ? {} : { audioPath: result.audioPath }),
        events: result.events.map(({ name, movieFrame, payload }) => ({ name, frame: movieFrame ?? 0, ...(payload === undefined ? {} : { payload }) })),
        result: { outDir: result.outDir, shots: result.shots, vblanks: result.vblanks, exitForced: result.exitForced },
      };
    },
  });
  return offline;
}
