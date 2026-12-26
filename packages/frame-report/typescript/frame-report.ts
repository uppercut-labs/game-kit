// frame-report 1.0.0: one meaning for frame statistics. The rule and the shared cases are in the package's README.
// Copy this file whole. It imports nothing, so it runs in a browser, a worker and Node.

export type FrameReport = {
  readonly schema: "frame-report/1";
  readonly frames: number;
  /** Null when nobody asked the display. Then nothing can be called late. */
  readonly refreshHz: number | null;
  readonly p50Ms: number;
  readonly p95Ms: number;
  readonly p99Ms: number;
  readonly maxMs: number;
  readonly averageFps: number;
  readonly low1Fps: number;
  readonly lateFrames: number | null;
};

/**
 * Sums up the times between frames, in milliseconds and in any order. Throws a RangeError when there is nothing to
 * sum up or a value cannot be a time.
 */
export function reportFrames(intervalsMs: readonly number[], refreshHz: number | null): FrameReport {
  if (intervalsMs.length === 0) throw new RangeError("no frames were measured");
  if (!intervalsMs.every((ms: number): boolean => Number.isFinite(ms) && ms >= 0)) {
    throw new RangeError("an interval is not a time of 0 ms or more");
  }
  if (refreshHz !== null && !(Number.isFinite(refreshHz) && refreshHz > 0)) {
    throw new RangeError("the refresh rate must be above 0, or null when it is not known");
  }
  const sorted: readonly number[] = [...intervalsMs].sort((left: number, right: number): number => left - right);
  const frames: number = sorted.length;
  const maxMs: number = valueAt(sorted, 100);
  if (maxMs === 0) throw new RangeError("no time passed between the frames");
  const slowest: readonly number[] = sorted.slice(-Math.max(1, Math.floor(frames / 100)));
  return {
    schema: "frame-report/1",
    frames,
    refreshHz,
    p50Ms: valueAt(sorted, 50),
    p95Ms: valueAt(sorted, 95),
    p99Ms: valueAt(sorted, 99),
    maxMs,
    averageFps: framesPerSecond(sorted),
    low1Fps: framesPerSecond(slowest),
    lateFrames: refreshHz === null ? null : countLate(sorted, refreshHz),
  };
}

/** The nearest-rank percentile: the smallest value that at least this share of them do not exceed. */
function valueAt(sorted: readonly number[], percent: number): number {
  return sorted[Math.ceil((percent * sorted.length) / 100) - 1] ?? Number.NaN;
}

function framesPerSecond(intervalsMs: readonly number[]): number {
  return (1000 * intervalsMs.length) / intervalsMs.reduce((sum: number, ms: number): number => sum + ms, 0);
}

function countLate(intervalsMs: readonly number[], refreshHz: number): number {
  // Over one and a half periods of 1000 / refreshHz, written so that no division is rounded first.
  return intervalsMs.filter((ms: number): boolean => ms * refreshHz > 1500).length;
}
