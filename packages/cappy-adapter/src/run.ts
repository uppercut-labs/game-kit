import { CappyAdapter } from './client.js';
import type { CappyAdapterOptions } from './client.js';
import { readLaunchEnvironment } from './env.js';
import type { LaunchEnvironment } from './env.js';
import { failureMessage } from './errors.js';
import type { ProcessSupervisor } from './process.js';
import { refuseRenamedOption } from './renamed-option.js';

export type RunAdapterOptions = Omit<CappyAdapterOptions, 'endpoint' | 'token'> & {
  /** Where to read `CAPPY_ENDPOINT` and `CAPPY_SESSION_TOKEN`. Defaults to `process.env`. */
  readonly env?: NodeJS.ProcessEnv;
  /** Processes to stop when the connection ends. */
  readonly supervisor?: ProcessSupervisor;
  /** Where diagnostics go. Defaults to a line on stderr. */
  readonly log?: (line: string) => void;
  /** Stop on SIGINT and SIGTERM. Defaults to true. */
  readonly shouldHandleSignals?: boolean;
};

/**
 * Runs an adapter as a game process: reads the launch environment, connects, waits until Cappy closes the connection
 * (or a signal arrives), then stops every process the supervisor started. Resolves with an exit code to hand to
 * `process.exit`: 0 after a normal close, 1 when Cappy refuses or the connection fails, 2 when the process was not
 * launched through Cappy.
 */
export async function runAdapter(options: RunAdapterOptions): Promise<number> {
  refuseRenamedOption(options, 'handleSignals', 'shouldHandleSignals');
  const log: (line: string) => void =
    options.log ??
    ((line: string): void => {
      process.stderr.write(`${line}\n`);
    });
  let adapter: CappyAdapter | undefined;
  let exitCode: 0 | 1 | 2 = 0;
  function stop(): void {
    adapter?.close();
  }

  try {
    let launch: LaunchEnvironment | undefined;
    try {
      launch = readLaunchEnvironment(options.env);
    } catch (error: unknown) {
      log(`${options.adapter.name}: ${failureMessage(error)}`);
      exitCode = 2;
    }
    if (launch !== undefined) {
      adapter = new CappyAdapter({
        ...options,
        ...launch,
        onControllerError:
          options.onControllerError ??
          ((error: { readonly code: string; readonly message: string; readonly op?: string }): void =>
            log(`${options.adapter.name}: Cappy reports ${error.code}: ${error.message}`)),
      });
      if (options.shouldHandleSignals !== false) {
        process.once('SIGINT', stop);
        process.once('SIGTERM', stop);
      }
      try {
        await adapter.connect();
        await adapter.closed;
      } catch (error: unknown) {
        log(`${options.adapter.name}: ${failureMessage(error)}`);
        exitCode = 1;
      }
    }
  } finally {
    try {
      stop();
      await options.supervisor?.stopAll();
    } catch (error: unknown) {
      log(`${options.adapter.name}: ${failureMessage(error)}`);
      if (exitCode === 0) exitCode = 1;
    } finally {
      process.removeListener('SIGINT', stop);
      process.removeListener('SIGTERM', stop);
    }
  }
  return exitCode;
}
