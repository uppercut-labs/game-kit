# @uppercut-labs/cappy-adapter

A typed client for [Cappy](https://github.com/uppercut-labs/cappy)'s game adapter protocol, version 1. Cappy launches your game or capture tool, and an adapter inside it connects back over a loopback WebSocket to say which scenarios it can run and to report what happens. This package does the protocol part: the hello and welcome, the heartbeat, the scenario registry, and the operation state Cappy checks (one operation at a time, `started` before `completed`, nothing after the end). You write the handler that runs the game.

It also holds the helpers adapters end up repeating: a child-process runner that keeps the tail of its output, a shutdown that stops what the adapter started when Cappy hangs up, a build hash from a file, a follower for a log or events file, and the folder contract of the frame-exact movie recorder.

```sh
npm install @uppercut-labs/cappy-adapter
```

## What runs where

TypeScript compiled to ESM JavaScript, with no runtime dependencies. It needs Node 22 or later, which has a `WebSocket` global; on another runtime pass a class with the same shape (the `ws` package's `WebSocket` works) as `options.WebSocket`. The command examples work in PowerShell, Bash and zsh. The supervisor owns the POSIX process group or Windows child tree of each launch. A launcher that starts an independent service outside that tree must manage the service itself.

## Example

```ts
import { CappyAdapterError, ProcessSupervisor, optionValue, runAdapter } from '@uppercut-labs/cappy-adapter';

const supervisor = new ProcessSupervisor();
const framesFolder = optionValue(process.argv.slice(2), '--frames-dir');

process.exit(
  await runAdapter({
    adapter: { name: 'sample-renderer', version: '1.0.0' },
    game: { id: 'sample-game', name: 'Sample Game' },
    capabilities: ['scenarios'],
    scenarios: [
      {
        id: 'render_clip',
        name: 'Render a clip',
        parameters: { length: { type: 'integer', default: 60, minimum: 1, maximum: 600 } },
        requiredCapabilities: ['scenarios'],
      },
    ],
    supervisor,
    handler: {
      prepareScenario({ op, parameters }) {
        if (framesFolder === undefined) throw new CappyAdapterError('FRAMES_FOLDER_REQUIRED', 'launch with --frames-dir');
        return {
          async start(context) {
            context.started();
            await supervisor.run('node', ['render.js', '--out', framesFolder, '--frames', String(parameters.length)]);
            context.event('RENDER_DONE', 0, { frames: parameters.length });
            return { result: { op, frames: parameters.length } };
          },
          dispose: () => supervisor.killAll(),
        };
      },
    },
  }),
);
```

`runAdapter` reads `CAPPY_ENDPOINT` and `CAPPY_SESSION_TOKEN`, connects, waits until Cappy closes the connection, stops every process the supervisor started and returns an exit code: 0 after a normal end, 1 when Cappy refuses the adapter or the connection fails, 2 when the process was not launched through Cappy.

## The handler

| Handler method | Cappy request | What it returns |
| --- | --- | --- |
| `prepareScenario({ op, scenario, parameters, presentation })` | `prepare_scenario` | an `Operation`; the client then sends `ready`. Without it the client fails with `UNSUPPORTED_OPERATION` |
| `startRecording({ op }, context)` | `record_start` | an `Operation` (or nothing); call `context.started()` yourself. Needs the `freeform_recording` capability |
| `prepareReplay({ op, bytes, handoff, presentation })` | `prepare_replay` | an `Operation`; the payload is already read and its SHA-256 checked. Without it the client fails with `REPLAY_UNSUPPORTED` |

An `Operation` has three optional methods:

| Method | When it runs |
| --- | --- |
| `start(context)` | Cappy sent `start`. Return `{ result?, replay? }` to complete the operation, or return nothing and call `context.completed()` later |
| `stop(context)` | Cappy sent `stop` (a freeform recording or a replay). Return `{ result?, replay? }` to complete. Ignored when absent |
| `dispose(reason)` | Once, however the operation ends: `completed`, `failed`, `cancelled` or `disconnected` |

The `context` has `op`, a `signal` (an `AbortSignal` that aborts when the operation ends), and `started()`, `event(name, t, payload?, { durationMs? })`, `completed(result?, replay?)` and `failed(code, message)`. Each returns `false` and does nothing once the operation has ended, so a late event from a process you are killing never reaches Cappy. `t` is operation-relative presented time in milliseconds, never wall-clock time. `completed` sends `started` first when you did not, because Cappy never accepts a `completed` before it.

A handler that throws fails the operation. A `CappyAdapterError` (or any error with a string `code`) chooses the code Cappy sees; otherwise the code is `PREPARE_FAILED`, `OPERATION_FAILED`, `STOP_FAILED`, `RECORD_FAILED` or, for a replay, `REPLAY_UNSUPPORTED`. Messages are cut to the 2000 characters Cappy accepts.

The client answers Cappy's pings at once, even while a handler is busy, because Cappy drops an adapter that is silent for six seconds. It fails a second operation with `OPERATION_BUSY`, an unknown scenario with `SCENARIO_NOT_FOUND`, and a `start` that matches nothing with `PROTOCOL_OUT_OF_STATE`. `cancel` is silent: the operation is disposed as `cancelled`.

## Processes with a deadline

Pass the operation's signal to the process supervisor. `timeoutMs` starts at spawn; `graceMs` is the time before forced shutdown (250 ms by default). Timeouts and cancellations reject with `OPERATION_TIMEOUT` and `OPERATION_CANCELLED` after cleanup. A program that cannot be started rejects with `OPERATION_FAILED` and a message that names it; the system error, with its code such as `ENOENT`, is the error's `cause`. Calling `stopAll()` waits for the owned tree and the bounded output drain; `killAll()` remains the fire-and-forget API. `runAdapter` waits on this cleanup before returning.

On Windows the supervisor stops a tree with `taskkill`. A console process refuses the polite request, so it is ended by force. Each `taskkill` start can take a second or more on a busy machine, so allow for that on top of `graceMs`. `ExitInfo.signal` then names the signal you asked for, as it does on macOS and Linux.

A launcher can also end before the game it started: it exits by itself, crashes, or something else ends it. The supervisor then stops what the launcher left running. Windows does not tie those processes to the launcher, so the supervisor looks them up once by their parent's PID and start time, which takes about half a second, or a few seconds on a busy machine. `exit` and `run()` do not wait for that, whatever the exit code. `stopAll()` does, and it reports a lookup or stop that failed, so call it before `process.exit()`; `runAdapter` does.

Cappy closes an adapter as soon as it hears of a failure, and ends it by force two seconds later. With the `supervisor` option of `runAdapter` or `CappyAdapter`, a failure is therefore sent once what ended launchers left running is stopped. If that did not work, the failure's message says so too.

Two things to know on Windows:

- A background service that a command starts and leaves running, such as the server `adb` starts, counts as left running and is stopped. Start such a service outside the supervisor first.
- A process is found through its direct parent. If the launcher started a helper, the helper started the game, and both had already ended, the game is not found.

```ts
await supervisor.run(renderer, args, { signal: context.signal, timeoutMs: 15_000, graceMs: 200, ringChars: 2_000 });
```

## Controller messages

The adapter validates every controller packet against protocol v1 before using it. A bad packet that names an operation gets a `failed` response with `PROTOCOL_INVALID_MESSAGE` for that operation, including a bad request to begin one, so Cappy hears at once instead of waiting for its timeout. A bad packet that names no operation has no legal reply in v1. Every bad packet also triggers `onControllerError` (logged by default with `runAdapter`), and the connection stays open. A validated `error` diagnostic is also non-fatal and does not itself complete an operation or close the connection.

## Build identity

An adapter for an emulated game can send the hash of the ROM, ELF or EBOOT it runs as the `build` in its hello, so a capture records exactly which binary ran. `fileSha256` reads the file as a stream, so a disc image never sits in memory.

```ts
import { fileSha256, runAdapter } from '@uppercut-labs/cappy-adapter';

const build = await fileSha256(romPath);
process.exit(await runAdapter({ adapter, game, build, scenarios, handler }));
```

## Following a log or events file

`followLines(path, onLine, options)` follows a text file that another process appends to and calls `onLine` once for each complete line, in order, without its `\n` or `\r\n`. An adapter for an emulated game can follow the emulator's log, where the game prints tagged lines, or an events file the guest writes to a memory card folder, and turn each line into a timeline event. It polls the file's size and keeps a byte offset, because file watchers are unreliable on those folders.

```ts
import { followLines } from '@uppercut-labs/cappy-adapter';

const follower = followLines(logPath, (line) => {
  const match = /^\[EVENT\] (\S+) (\d+)$/.exec(line);
  if (match) context.event(match[1], Number(match[2]));
}, { signal: context.signal });

// After the emulator exits:
await follower.stop();
```

| Option | What it does |
| --- | --- |
| `from` | `'end'` (the default) delivers only lines written after the call; `'start'` also delivers what the file already holds |
| `intervalMs` | How often to look at the file. Defaults to 50 |
| `signal` | Aborting stops the follower |
| `onError` | Receives an error thrown by `onLine` or by a read, and the follower keeps going. Without it, the first error stops the follower and `stop()` rejects with it |

A file that does not exist yet is waited for; with `from: 'end'` a file that appears later is read from its start, since everything in it is new. A last line with no line ending is held until its line ending arrives, a character split across two reads is kept whole, and a file observed to shrink or replaced by another file is read again from its start. A truncate and regrow between polls on the same file can look like an append. Reads never overlap. `stop()` reads once more, so lines written just before the writer exited still arrive, and is safe to call twice.

## Running an operation from log markers

`followOperationLog` turns start, event, completion and failure markers into protocol messages. Define regular expressions per scenario and project captured groups onto the event's presented time and payload. Markers run in list order; events before start and duplicate starts are ignored. Supply `writerDone` to drain on writer exit, and pass the operation signal to its supervised process as well.

```ts
import { followOperationLog, type LogEvent, type LogMatch, type OperationContext } from '@uppercut-labs/cappy-adapter';

return {
  start(context: OperationContext): Promise<void> {
    return followOperationLog(context, {
      path: eventsPath,
      startTimeoutMs: 2_000,
      timeoutMs: 20_000,
      markers: [
        { kind: 'start', pattern: /^RUN (\d+) START$/ },
        {
          kind: 'event', pattern: /^RUN (\d+) HIT (\d+)$/,
          event: (match: LogMatch, start: LogMatch): LogEvent => ({
            name: 'HIT',
            timeMs: (Number(match.captures[0]) - Number(start.captures[0])) * (1000 / 60),
            payload: { player: Number(match.captures[1]) },
          }),
        },
        { kind: 'complete', pattern: /^RUN (\d+) END$/ },
        { kind: 'failure', pattern: /^RUN FAIL (.+)$/, message: (match: LogMatch): string => match.captures[0] ?? 'run failed' },
      ],
    });
  },
};
```

## Frame-exact adapters

Cappy's frame-exact movie recorder launches the adapter with a movie folder (`--movie-dir <dir>`, or `--movie-file <path>` whose folder is used) and sets `CAPPY_FRAME_RATE`. The adapter writes frame n as `frame<n as 8 digits>.png` into that folder, optional audio as `frame.wav` beside the frames, and reports frame numbers as an extra `frame` field: `started` carries the frame that shows the operation's time zero, each `event` the frame that first shows it, and `completed` the first frame after the operation, so the operation's frames run from the `started` frame up to, but not including, the `completed` frame.

```ts
import { countMovieFrames, frameTimeMs, movieFramePath, readMovieLaunch } from '@uppercut-labs/cappy-adapter';

const movie = readMovieLaunch(); // undefined when this is not a movie launch
if (movie !== undefined) {
  context.started({ frame: 0 });
  await renderFrame(movieFramePath(movie.directory, 42)); // .../frame00000042.png
  context.event('GOAL', frameTimeMs(42, movie.frameRate), undefined, { fields: { frame: 42 } });
  // After the last frame is written. Frames 0 to frames - 1 exist, so the first frame after the operation is `frames`.
  const frames = await countMovieFrames(movie.directory);
  context.completed({ frames }, undefined, { frame: frames });
}
```

`readMovieLaunch(argv?, env?)` reads `process.argv.slice(2)` and `process.env` by default. It throws a `CappyAdapterError` coded `FRAME_RATE_INVALID` when a movie option is present but `CAPPY_FRAME_RATE` is missing or is not a whole number from 1 to 240, and one coded `MOVIE_DIR_INVALID` when the option has no value. A non-movie launch has neither option; it returns `undefined`. Parsing a folder argument does not require that the output folder already exists. `movieFrameName(n)` throws a `RangeError` for a frame number that is negative, fractional or longer than 8 digits. `frameTimeMs(k, fps)` is k * 1000 / fps: the presented time of frame k after the start. `countMovieFrames` counts the files named like a frame, and a missing folder holds 0.

## Offline renderer adapters

`createOfflineRenderer({ scenarios, render })` supplies the handler, `frame_exact` capability and process supervisor for `runAdapter`. Your render function gets the validated movie directory and frame rate, zero-based `framePath`, and `run` for supervised commands. Await each command and write a continuous sequence beginning at frame 0. The helper reports the measured frame count, not an estimate from the renderer. A missing movie flag or non-directory output fails while preparing, before the render function runs.

```ts
import path from 'node:path';
import { createOfflineRenderer, runAdapter, type OfflineRenderer, type OfflineRenderOutput, type OfflineRenderRequest } from '@uppercut-labs/cappy-adapter';

let offline: OfflineRenderer = createOfflineRenderer({
  scenarios,
  render: async ({ run, movie }: OfflineRenderRequest): Promise<OfflineRenderOutput> => {
    const pattern: string = path.join(movie.directory, 'frame%08d.png');
    await run('ffmpeg', [
      '-f', 'lavfi', '-i', 'testsrc2=size=96x64:rate=' + String(movie.frameRate),
      '-frames:v', '6', '-start_number', '0', '-threads', '1', pattern,
    ]);
    return { events: [{ name: 'GOAL', frame: 4, payload: { player: 1 } }] };
  },
});
process.exit(await runAdapter({ adapter, game, ...offline }));
```

Everything the render function returns is optional:

| Field | What it does |
| --- | --- |
| `audioPath` | A WAV that the helper copies beside the frames as `frame.wav` after the render function returns, so the file must still exist then |
| `events` | Adapter events as `{ name, frame, payload? }`. They are sent in the order given, after the frames are checked and before `completed`, with the time worked out from the frame rate. An event on a frame that was not rendered fails the operation, and none are sent |
| `cleanUp` | Called after the audio is copied, to delete the renderer's own files. It does not run when the render fails, so the files stay for a look |
| `result` | Data for the operation's result |

## Exports

| Export | What it is |
| --- | --- |
| `CappyAdapter` | The connection. `connect()` resolves with Cappy's welcome and rejects with `CappyRejectedError` (the reject code is `error.code`), or a `CappyAdapterError` for a socket failure or a late welcome. `close()`, and `closed`, a promise that settles once the connection is down and the running operation is disposed |
| `runAdapter(options)` | Reads the launch environment, connects, waits, stops the supervisor's processes, returns an exit code |
| `readLaunchEnvironment(env?)`, `optionValue(argv, name)` | The endpoint and token Cappy sets, and a `--name value` or `--name=value` option such as `--movie-dir` |
| `inlineReplay(bytes, format?)`, `fileReplay(path, format?)`, `readReplayHandoff(handoff)` | Build and read the replay payload handoffs, with the SHA-256 checks. An inline payload is at most 1 MiB |
| `ProcessSupervisor` | `run(command, args, options)` resolves with the output tail on exit code 0 and otherwise rejects with `ProcessExitError`; `start(...)` returns `{ child, output, exit }`; `killAll(signal?)` stops everything still running; `stopAll(signal?)` also waits until it has ended, with what launchers left running |
| `followOperationLog`, `createOfflineRenderer` | Map log markers to an operation; supply a frame-exact render function |
| `OutputRing` | The last N characters a process wrote, with `tail(lines)` |
| `fileSha256(path)` | The SHA-256 of a file as lowercase hex, read as a stream |
| `followLines(path, onLine, options?)` | Follows a file another process appends to and delivers each complete line; returns `{ stop() }` |
| `readMovieLaunch(argv?, env?)`, `MovieLaunch` | The movie folder and frame rate of a frame-exact movie launch, or undefined for any other launch |
| `movieFrameName(n)`, `movieFramePath(dir, n)`, `countMovieFrames(dir)`, `frameTimeMs(n, fps)` | Frame file names, the frames in a folder, and a frame's presented time |
| `FRAME_RATE_ENV`, `MOVIE_AUDIO_NAME` | `CAPPY_FRAME_RATE` and `frame.wav` |
| `ERROR_CODES`, `PROTOCOL_VERSION`, `ENDPOINT_ENV`, `TOKEN_ENV`, limits | The codes Cappy and adapters use, and the protocol's constants |
| `EVENT_NAME_PATTERN`, `OPERATION_ID_PATTERN` | The patterns Cappy requires of event names and operation ids |
| `assertValidRegistry` | The check the constructor runs on capabilities and scenarios |

The message types (`AdapterMessage`, `ControllerMessage`, `ScenarioDefinition`, `ReplayHandoff` and the rest) are exported too.

## Moving from 1.x to 2.0

2.0 changes four names, the types and how a program that cannot be started is reported, and the offline renderer can send events. The wire protocol, exit codes, timings and process stopping are the same as in 1.1.2.

2.0.1 changes process stopping on Windows only: what a launcher left running when it ended first is now stopped too, as described under [Processes with a deadline](#processes-with-a-deadline).

### Renamed

| 1.x | 2.0 |
| --- | --- |
| `import { EVENT_NAME } from '@uppercut-labs/cappy-adapter';` | `import { EVENT_NAME_PATTERN } from '@uppercut-labs/cappy-adapter';` |
| `OPERATION_ID.test(op)` | `OPERATION_ID_PATTERN.test(op)` |
| `supervisor.run(command, args, { windowsHide: false })` | `supervisor.run(command, args, { shouldHideWindow: false })` |
| `runAdapter({ adapter, game, handler, handleSignals: false })` | `runAdapter({ adapter, game, handler, shouldHandleSignals: false })` |

The old names are gone. An old import fails when the module loads, and TypeScript reports an old option name in an object literal. In plain JavaScript, `runAdapter` and the process supervisor throw a `TypeError` that gives the new option name.

### A program that cannot be started

In 1.x, `supervisor.run` rejected with Node's own error, and Cappy received its code, such as `ENOENT`, which the protocol does not define. In 2.0 the error is a `CappyAdapterError` with the code `OPERATION_FAILED` and a message that names the program. The exit information of `supervisor.start` holds the same error, also for the few failures that `start` used to throw. Node's error is the `cause`:

```ts
// 1.x
if (error.code === 'ENOENT') installTheTool();

// 2.0
if (error.cause?.code === 'ENOENT') installTheTool();
```

### Events and clean-up in the offline renderer

A render function can return `events`, placed by frame, and a `cleanUp` function that runs after the audio is copied. In 1.x an adapter had to wrap the helper's handler to send events, and could not delete a WAV's folder before returning. Existing render functions work unchanged.

### Data is read-only

Options, requests, results, scenario definitions, replay handoffs and protocol messages can no longer be written to after they are made. Build each value in one expression, or copy it with the change.

Options built a step at a time:

```ts
// 1.x
const options: ProcessOptions = { ringChars: 2_000 };
options.signal = context.signal;

// 2.0
const options: ProcessOptions = { ringChars: 2_000, signal: context.signal };
```

A result that sometimes carries a replay:

```ts
// 1.x
const outcome: OperationResult = {};
if (recorded !== undefined) outcome.replay = inlineReplay(recorded);

// 2.0
const outcome: OperationResult = recorded === undefined ? {} : { replay: inlineReplay(recorded) };
```

Adding to what a result reports, or changing a scenario definition:

```ts
// 1.x
if (outcome.result !== undefined) outcome.result['frames'] = frames;
scenario.name = 'Boss intro';

// 2.0
const counted: OperationResult = { ...outcome, result: { ...outcome.result, frames } };
const renamed: ScenarioDefinition = { ...scenario, name: 'Boss intro' };
```

The lists inside messages (`HelloMessage.capabilities`, the `scenarios` of the registry message) are read-only too:

```ts
// 1.x
const names: string[] = hello.capabilities;

// 2.0
const names: string[] = [...hello.capabilities];
```

`log` and `onControllerError` are now read-only function properties instead of methods. Give them when the options are made. A callback that declares a narrower parameter type than the option's no longer type checks.

```ts
// 1.x
options.onControllerError = report;

// 2.0
const reporting: CappyAdapterOptions = { ...options, onControllerError: report };
```

Where code really has to fill a value in over several steps, give it a writable type of its own and pass it on when it is ready:

```ts
type Draft<T> = { -readonly [Key in keyof T]: T[Key] };

const draft: Draft<ProcessOptions> = {};
draft.cwd = folder;
```

### Data types are type aliases

The data types that were interfaces (the options, requests, results, scenario, replay, message and launch types) are now type aliases. `extends` and `implements` work as before. Adding members by declaration merging no longer compiles. `AdapterHandler`, `Operation`, `OperationContext`, `LineFollower` and `WebSocketLike` stay interfaces.

```ts
// 1.x
declare module '@uppercut-labs/cappy-adapter' {
  interface ProcessOptions {
    label?: string;
  }
}

// 2.0
type LabelledProcessOptions = ProcessOptions & { readonly label?: string };
```

## Notes

- The constructor checks the capability names and scenario registry against what Cappy enforces: the name patterns, and the fields a scenario and a parameter spec may have. Cappy refuses the whole scenario list for one unknown field, so a bad scenario id or a stray `description` on a scenario fails at start-up and not in the middle of a capture. Extra values belong in a scenario's `metadata`.
- The client sends only the fields that protocol v1 defines, unless a handler asks for more. Cappy up to 1.0.3 refuses a message with an unknown field and fails the operation, so put extra values in an event's `payload`. The `frame` field belongs to Cappy's frame-exact movie recorder, which is not in a published Cappy release yet. For a controller that does define extra fields (such as that `frame`), `started(fields)`, `event(name, t, payload, { fields })`, `completed(result, replay, fields)` and the `fields` of a returned `OperationResult` add them. The protocol's own fields cannot be overridden.
- Per-game scenario lists, launch commands and render steps stay in the game's own adapter. This package knows nothing about any game.
- The tests run a fake controller written from the protocol page and its message schemas. The same client was also run once against Cappy's own controller code to check that they agree.

## Working on it

From the repository root:

```sh
npm install
npm run check
npm run check -w @uppercut-labs/cappy-adapter
```

`npm run check` builds every package, type checks this one's read-only types and runs all the tests. The second command adds this package's format check and lint.

The tests need no display, game or hardware: they start a loopback WebSocket server and short Node child processes.

## License

MIT
