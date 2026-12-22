import { assertNever } from './assert-never.js';
import type { ExtensionFields, OperationContext, OperationResult } from './client.js';
import { armDeadline, cancelledError, checkDelay, timeoutError } from './deadline.js';
import { CappyAdapterError } from './errors.js';
import { followLines } from './files.js';
import type { FollowLinesOptions, LineFollower } from './files.js';
import { ERROR_CODES } from './protocol.js';

export type LogMatch = {
  readonly line: string;
  /** Capturing groups, starting with the first parenthesized group. */
  readonly captures: readonly (string | undefined)[];
  readonly groups: Readonly<Record<string, string | undefined>>;
};

export type LogStartedMarker = {
  readonly kind: 'start';
  readonly pattern: RegExp;
  readonly fields?: (match: LogMatch) => ExtensionFields;
};

export type LogEvent = {
  readonly name: string;
  /** Presented time relative to the start marker, not the follower's wall clock. */
  readonly timeMs: number;
  readonly payload?: unknown;
  readonly durationMs?: number;
  readonly fields?: ExtensionFields;
};

export type LogEventMarker = {
  readonly kind: 'event';
  readonly pattern: RegExp;
  /** Returning undefined discards an event, for example one with an out-of-order tick. */
  readonly event: (match: LogMatch, start: LogMatch) => LogEvent | undefined;
};

export type LogCompletedMarker = {
  readonly kind: 'complete';
  readonly pattern: RegExp;
  readonly output?: (match: LogMatch, start: LogMatch) => OperationResult | undefined;
};

export type LogFailedMarker = {
  readonly kind: 'failure';
  readonly pattern: RegExp;
  readonly code?: string;
  readonly message: (match: LogMatch) => string;
};

export type LogMarker = LogStartedMarker | LogEventMarker | LogCompletedMarker | LogFailedMarker;

export type FollowOperationLogOptions = {
  readonly path: string;
  /** Apply matching markers in order, allowing an end line to report an event before completion. */
  readonly markers: readonly LogMarker[];
  readonly startTimeoutMs: number;
  /** Entire wait from opening the follower. Defaults to 300 000 ms. */
  readonly timeoutMs?: number;
  readonly from?: FollowLinesOptions['from'];
  readonly intervalMs?: number;
  /** On successful writer exit, drain and check for an end marker instead of waiting the whole deadline. */
  readonly writerDone?: Promise<void>;
};

type Waiting = { readonly kind: 'waiting' };
type Running = { readonly kind: 'running'; readonly startedAt: LogMatch };
type Completed = { readonly kind: 'completed'; readonly output: OperationResult | undefined };
type Failed = { readonly kind: 'failed'; readonly error: unknown };
type Terminal = Completed | Failed;
type State = Waiting | Running | Terminal;

function matches(pattern: RegExp, line: string): LogMatch | undefined {
  pattern.lastIndex = 0;
  const match: RegExpExecArray | null = pattern.exec(line);
  return match === null ? undefined : { line, captures: match.slice(1), groups: { ...match.groups } };
}

function working(state: State): state is Waiting | Running {
  return state.kind === 'running' || state.kind === 'waiting';
}

/**
 * Use as Operation.start. A completed marker reports completion; failures reject with the code to report.
 * This owns the file follower and its timers, not the log writer. Pass the same operation signal to ProcessSupervisor.
 */
export async function followOperationLog(context: OperationContext, options: FollowOperationLogOptions): Promise<void> {
  const wholeMs: number = options.timeoutMs ?? 300_000;
  checkDelay(options.startTimeoutMs, 'startTimeoutMs');
  checkDelay(wholeMs, 'timeoutMs');
  if (options.intervalMs !== undefined) checkDelay(options.intervalMs, 'intervalMs');
  if (
    !options.markers.some((rule: LogMarker): boolean => rule.kind === 'start') ||
    !options.markers.some((rule: LogMarker): boolean => rule.kind === 'complete')
  ) {
    throw new TypeError('a log operation requires a start marker and a complete marker');
  }

  return new Promise<void>((resolve: () => void, reject: (error: unknown) => void): void => {
    let state: State = { kind: 'waiting' };
    const rules: readonly LogMarker[] = options.markers.map((marker: LogMarker): LogMarker => ({
      ...marker,
      pattern: new RegExp(marker.pattern.source, marker.pattern.flags),
    }));
    let follower: LineFollower | undefined;
    let disarmStart: () => void = (): void => undefined;
    let disarmWhole: () => void = (): void => undefined;

    async function finalize(terminal: Terminal): Promise<void> {
      await follower?.stop();
      switch (terminal.kind) {
        case 'completed':
          context.completed(terminal.output?.result, terminal.output?.replay, terminal.output?.fields);
          return;
        case 'failed':
          throw terminal.error;
        default:
          return assertNever(terminal);
      }
    }

    function end(terminal: Terminal): void {
      if (!working(state)) return;
      state = terminal;
      disarmStart();
      disarmWhole();
      context.signal.removeEventListener('abort', abort);
      finalize(terminal).then(resolve, reject);
    }

    function fail(error: unknown): void {
      end({ kind: 'failed', error });
    }

    function abort(): void {
      fail(cancelledError());
    }

    function acceptLine(line: string): void {
      for (const marker of rules) {
        if (!working(state)) return;
        const match: LogMatch | undefined = matches(marker.pattern, line);
        if (match === undefined) continue;
        switch (marker.kind) {
          case 'start':
            if (state.kind === 'waiting' && context.started(marker.fields?.(match))) {
              state = { kind: 'running', startedAt: match };
              disarmStart();
            }
            break;
          case 'event': {
            if (state.kind !== 'running') break;
            const event: LogEvent | undefined = marker.event(match, state.startedAt);
            if (event !== undefined) {
              context.event(event.name, event.timeMs, event.payload, {
                ...(event.durationMs === undefined ? {} : { durationMs: event.durationMs }),
                ...(event.fields === undefined ? {} : { fields: event.fields }),
              });
            }
            break;
          }
          case 'complete':
            if (state.kind === 'running') end({ kind: 'completed', output: marker.output?.(match, state.startedAt) });
            break;
          case 'failure':
            fail(new CappyAdapterError(marker.code ?? ERROR_CODES.OPERATION_FAILED, marker.message(match)));
            break;
          default:
            return assertNever(marker);
        }
      }
    }

    async function writerExited(): Promise<void> {
      await follower?.stop();
      if (!working(state)) return;
      fail(new CappyAdapterError(ERROR_CODES.OPERATION_FAILED, 'the writer exited before the log operation completed'));
    }

    // Subscribe once; an abandoned writer rejection must not become an unhandled rejection.
    if (options.writerDone !== undefined) options.writerDone.then(writerExited).catch(fail);
    if (context.signal.aborted) {
      abort();
      return;
    }
    follower = followLines(options.path, acceptLine, {
      from: options.from ?? 'end',
      ...(options.intervalMs === undefined ? {} : { intervalMs: options.intervalMs }),
      onError: fail,
    });
    context.signal.addEventListener('abort', abort, { once: true });
    disarmStart = armDeadline(options.startTimeoutMs, (): void =>
      fail(timeoutError(options.startTimeoutMs, 'waiting for the start marker')),
    );
    disarmWhole = armDeadline(wholeMs, (): void => fail(timeoutError(wholeMs, 'log operation')));
  });
}
