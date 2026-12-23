/*
 * Type checked, never run. Each `@ts-expect-error` marks a line that must not compile; the check fails when one of
 * them starts to.
 */
import { fileReplay, inlineReplay, ProcessSupervisor, readLaunchEnvironment, readMovieLaunch } from '../../src/index.js';
import type {
  AdapterHandler,
  AdapterMessage,
  CappyAdapter,
  CappyAdapterOptions,
  ControllerMessage,
  ExitInfo,
  FileReplay,
  InlineReplay,
  LaunchEnvironment,
  MovieLaunch,
  OfflineRenderOutput,
  OperationResult,
  ProcessOptions,
  ReplayRequest,
  RunAdapterOptions,
  ScenarioDefinition,
  ScenarioRequest,
  Welcome,
} from '../../src/index.js';

export async function returnedObjects(adapter: CappyAdapter): Promise<void> {
  const welcome: Welcome = await adapter.connect();
  // @ts-expect-error the welcome is read-only
  welcome.protocol = 2;
  // @ts-expect-error so is the identity inside it
  welcome.controller.name = 'other';

  const launch: LaunchEnvironment = readLaunchEnvironment();
  // @ts-expect-error the launch environment is read-only
  launch.token = 'other';

  const inline: InlineReplay = inlineReplay(new Uint8Array());
  // @ts-expect-error a replay handoff is read-only
  inline.data = '';
  // @ts-expect-error its hash too
  inline.sha256 = '';

  const file: FileReplay = await fileReplay('replay.bin');
  // @ts-expect-error a replay handoff is read-only
  file.path = 'other.bin';

  const exit: ExitInfo = await new ProcessSupervisor().start('node').exit;
  // @ts-expect-error exit information is read-only
  exit.code = 1;

  const movie: MovieLaunch | undefined = readMovieLaunch();
  // @ts-expect-error a movie launch is read-only
  if (movie !== undefined) movie.frameRate = 24;
}

export function handedToTheHandler(scenario: ScenarioRequest, replay: ReplayRequest): void {
  // @ts-expect-error a request is read-only
  scenario.op = 'other';
  // @ts-expect-error a scenario definition is read-only
  scenario.scenario.name = 'other';
  // @ts-expect-error the parameters are read-only
  scenario.parameters['level'] = 2;
  // @ts-expect-error a request is read-only
  replay.handoff = replay.handoff;
}

export function startRecording(request: Parameters<NonNullable<AdapterHandler['startRecording']>>[0]): void {
  // @ts-expect-error a request is read-only
  request.op = 'other';
}

export function onControllerError(error: Parameters<NonNullable<CappyAdapterOptions['onControllerError']>>[0]): void {
  // @ts-expect-error a diagnostic is read-only
  error.code = 'other';
}

export function data(
  definition: ScenarioDefinition,
  result: OperationResult,
  output: OfflineRenderOutput,
  options: CappyAdapterOptions,
  run: RunAdapterOptions,
  process: ProcessOptions,
): void {
  // @ts-expect-error a scenario definition is read-only
  definition.id = 'other';
  const spec = definition.parameters?.['level'];
  // @ts-expect-error a parameter spec is read-only
  if (spec !== undefined) spec.required = true;
  // @ts-expect-error an operation result is read-only
  result.replay = inlineReplay(new Uint8Array());
  // @ts-expect-error so is what it reports
  if (result.result !== undefined) result.result['frames'] = 1;
  // @ts-expect-error a render result is read-only
  if (output.result !== undefined) output.result['frames'] = 1;
  // @ts-expect-error so is the list of its events
  output.events?.push({ name: 'HIT', frame: 0 });
  const event = output.events?.[0];
  // @ts-expect-error and each event
  if (event !== undefined) event.frame = 1;
  // @ts-expect-error options are read-only
  options.build = 'other';
  // @ts-expect-error the game inside them too
  options.game.id = 'other';
  // @ts-expect-error options are read-only
  run.env = {};
  // @ts-expect-error a callback option is read-only
  run.log = (): void => undefined;
  // @ts-expect-error a callback option is read-only
  options.onControllerError = (): void => undefined;
  // @ts-expect-error options are read-only
  process.cwd = 'other';
}

export function messages(sent: AdapterMessage, received: ControllerMessage): void {
  if (sent.type === 'hello') {
    // @ts-expect-error capability names are a read-only list
    sent.capabilities.push('other');
    // @ts-expect-error the protocol range is read-only
    sent.protocol.max = 2;
  }
  if (sent.type === 'scenarios') {
    // @ts-expect-error the registry is a read-only list
    sent.scenarios.pop();
  }
  if (sent.type === 'completed' && sent.result !== undefined) {
    // @ts-expect-error a message is read-only
    sent.result['frames'] = 1;
  }
  if (received.type === 'prepare_scenario') {
    // @ts-expect-error a message is read-only
    received.scenario = 'other';
  }
}
