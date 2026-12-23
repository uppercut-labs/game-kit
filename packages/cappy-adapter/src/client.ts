import { assertNever } from './assert-never.js';
import { parseControllerPacket } from './controller-packet.js';
import { detach } from './detach.js';
import { CappyAdapterError, CappyRejectedError, failureCode, failureMessage } from './errors.js';
import {
  ERROR_CODES,
  EVENT_NAME_PATTERN,
  MAX_FAILURE_CODE_LENGTH,
  MAX_FAILURE_MESSAGE_LENGTH,
  OPERATION_ID_PATTERN,
  PROTOCOL_VERSION,
  assertValidRegistry,
} from './protocol.js';
import type {
  AdapterMessage,
  ControllerMessage,
  HandshakeMessage,
  Identity,
  ParameterValue,
  PrepareReplayMessage,
  PrepareScenarioMessage,
  Presentation,
  RecordStartMessage,
  ReplayHandoff,
  RequestMessage,
  ScenarioDefinition,
  Welcome,
} from './protocol.js';
import type { ProcessSupervisor } from './process.js';
import type { ProcessTreeError } from './process-tree.js';
import { readReplayHandoff } from './replay.js';

/** The part of the WebSocket API this client uses. The `WebSocket` global of Node 22 and the `ws` package both fit. */
export interface WebSocketLike {
  readonly readyState: number;
  send(data: string): void;
  close(): void;
  // The DOM's WebSocket and the ws package type their events differently; only `any` lets both fit this interface.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  addEventListener(type: 'open' | 'close' | 'error' | 'message', listener: (event: any) => void): void;
}

export type WebSocketConstructor = new (url: string) => WebSocketLike;

const OPEN: 1 = 1;

/** Why an operation ended, as passed to `dispose`. */
export type DisposeReason = 'completed' | 'failed' | 'cancelled' | 'disconnected';

/**
 * Extra top-level fields for a `started`, `event` or `completed` message, for a controller that defines fields beyond
 * protocol v1 (for example a frame number for a movie recorder). Cappy as published refuses unknown fields, so leave
 * these out unless your controller documents them. The fields of the protocol itself cannot be overridden.
 */
export type ExtensionFields = Readonly<Record<string, unknown>>;

/** What a finished operation reports in `completed`. */
export type OperationResult = {
  readonly result?: Readonly<Record<string, unknown>>;
  /** The replay payload of a freeform recording. See `inlineReplay` and `fileReplay`. */
  readonly replay?: ReplayHandoff;
  /** Extension fields for the `completed` message. */
  readonly fields?: ExtensionFields;
};

/** What a handler uses to report on the operation it is running. Every method does nothing once the operation has ended. */
export interface OperationContext {
  readonly op: string;
  /** Aborted when the operation is cancelled, fails, completes or the connection drops. */
  readonly signal: AbortSignal;
  /** Tells Cappy the operation is running. Sends once; later calls return false. */
  started(fields?: ExtensionFields): boolean;
  /**
   * Reports an event. `t` is operation-relative presented time in milliseconds (never wall-clock time) and is clamped
   * to zero or more. Throws a `TypeError` for a name Cappy would reject, so the mistake shows up in the handler.
   */
  event(name: string, t: number, payload?: unknown, options?: { durationMs?: number; fields?: ExtensionFields }): boolean;
  /** Ends the operation as completed. Sends `started` first when it was not sent, because Cappy never accepts a `completed` before it. */
  completed(result?: Readonly<Record<string, unknown>>, replay?: ReplayHandoff, fields?: ExtensionFields): boolean;
  /** Ends the operation as failed. */
  failed(code: string, message: string): boolean;
}

/** An operation a handler has prepared, or started. All members are optional. */
export interface Operation {
  /**
   * Runs a prepared scenario or replay once Cappy sends `start`. Call `context.started()` when the capture begins.
   * Return an `OperationResult` to complete the operation; return nothing and call `context.completed` later to
   * complete it from an event of your own. Throw (a `CappyAdapterError` picks the code) to fail it.
   */
  start?(context: OperationContext): Promise<OperationResult | void> | OperationResult | void;
  /** Asks a running recording or replay to finish. Return an `OperationResult` to complete it. Ignored when absent. */
  stop?(context: OperationContext): Promise<OperationResult | void> | OperationResult | void;
  /** Releases what the operation holds (processes, timers, files). Runs once, however the operation ends. */
  dispose?(reason: DisposeReason): Promise<void> | void;
}

export type ScenarioRequest = {
  readonly op: string;
  readonly scenario: ScenarioDefinition;
  readonly parameters: Readonly<Record<string, ParameterValue>>;
  readonly presentation: Presentation | undefined;
};

export type ReplayRequest = {
  readonly op: string;
  /** The payload, with its SHA-256 (and size, for a file) already checked. */
  readonly bytes: Uint8Array;
  readonly handoff: ReplayHandoff;
  readonly presentation: Presentation | undefined;
};

/**
 * What a game supplies. Throw from `prepareScenario` or `prepareReplay` to refuse (a `CappyAdapterError` picks the
 * code, for example `INVALID_PARAMETERS`); the client then sends `failed`.
 */
export interface AdapterHandler {
  /** Without it, `prepare_scenario` fails with `UNSUPPORTED_OPERATION`. */
  prepareScenario?(request: ScenarioRequest): Promise<Operation> | Operation;
  /** Starts a freeform recording. Call `context.started()`. Without it, or without the `freeform_recording` capability, `record_start` fails. */
  startRecording?(request: { readonly op: string }, context: OperationContext): Promise<Operation | void> | Operation | void;
  /** Without it, `prepare_replay` fails with `REPLAY_UNSUPPORTED`. */
  prepareReplay?(request: ReplayRequest): Promise<Operation> | Operation;
}

export type CappyAdapterOptions = {
  /** The `CAPPY_ENDPOINT` URL. */
  readonly endpoint: string;
  /** The `CAPPY_SESSION_TOKEN` value. */
  readonly token: string;
  readonly adapter: Identity;
  readonly game: { readonly id: string; readonly name?: string };
  readonly build?: string;
  /** Capability names for the hello. Defaults to `scenarios`. */
  readonly capabilities?: readonly string[];
  /** The scenario registry, sent after the welcome and again on `list_scenarios`. */
  readonly scenarios?: readonly ScenarioDefinition[];
  readonly handler: AdapterHandler;
  /**
   * Runs the handler's processes. Cappy closes an adapter soon after it hears of a failure, so a failure is sent once
   * what an ended launcher left running is stopped. `runAdapter` also stops the processes when the connection ends.
   */
  readonly supervisor?: ProcessSupervisor;
  /** Defaults to `globalThis.WebSocket`. Pass the `ws` package's class on a Node without the global. */
  readonly WebSocket?: WebSocketConstructor;
  /** How long to wait for the welcome. Defaults to 10 000 ms. */
  readonly handshakeTimeoutMs?: number;
  /** Called for an `error` message from Cappy, which tells the adapter why it failed an operation. */
  readonly onControllerError?: (error: { readonly code: string; readonly message: string; readonly op?: string }) => void;
};

type Phase = 'preparing' | 'ready' | 'running' | 'failing';
/** What `startRecording` returns. */
type HandlerStart = Promise<Operation | void> | Operation | void;
/** What `start` and `stop` return. */
type HandlerOutcome = Promise<OperationResult | void> | OperationResult | void;

class Active {
  readonly abort: AbortController = new AbortController();
  readonly context: OperationContext;
  phase: Phase = 'preparing';
  startedSent: boolean = false;
  operation: Operation | undefined;

  constructor(
    readonly op: string,
    makeContext: (active: Active) => OperationContext,
  ) {
    this.context = makeContext(this);
  }
}

function isOperationResult(value: unknown): value is OperationResult {
  return typeof value === 'object' && value !== null;
}

/**
 * A game adapter's connection to Cappy, protocol version 1. It does the handshake, answers the heartbeat, keeps the
 * scenario registry, and turns Cappy's requests into calls on your handler, keeping the operation state Cappy checks:
 * one operation at a time, `started` before `completed`, nothing after the end.
 */
export class CappyAdapter {
  /** Resolves when the connection has closed and the operation that was running has been disposed. */
  readonly closed: Promise<void>;

  private readonly options: CappyAdapterOptions;
  private readonly scenarios: readonly ScenarioDefinition[];
  private readonly capabilities: readonly string[];
  private socket: WebSocketLike | undefined;
  private welcomed: boolean = false;
  private active: Active | undefined;
  /** The operation that ended last. Nothing more is sent about it. */
  private endedOp: string | undefined;
  private resolveClosed: () => void = (): void => undefined;

  constructor(options: CappyAdapterOptions) {
    this.options = options;
    this.scenarios = options.scenarios ?? [];
    this.capabilities = [...(options.capabilities ?? ['scenarios'])];
    assertValidRegistry(this.capabilities, this.scenarios);
    this.closed = new Promise<void>((resolve: () => void): void => {
      this.resolveClosed = resolve;
    });
  }

  /**
   * Connects, sends the hello and resolves with Cappy's welcome. Rejects with `CappyRejectedError` when Cappy refuses
   * the hello, and with a `CappyAdapterError` when the socket fails or closes first, or the welcome is late.
   */
  connect(): Promise<Welcome> {
    if (this.socket !== undefined) return Promise.reject(new CappyAdapterError('ALREADY_CONNECTED', 'connect was already called'));
    const Socket: WebSocketConstructor | undefined =
      this.options.WebSocket ?? (globalThis as { readonly WebSocket?: WebSocketConstructor }).WebSocket;
    if (typeof Socket !== 'function') {
      return Promise.reject(
        new CappyAdapterError(
          'WEBSOCKET_UNAVAILABLE',
          'no WebSocket class: use Node.js 22 or later, or pass the ws package as options.WebSocket',
        ),
      );
    }
    return new Promise<Welcome>((resolve: (welcome: Welcome) => void, reject: (error: CappyAdapterError) => void): void => {
      let socket: WebSocketLike = new Socket(this.options.endpoint);
      this.socket = socket;
      let settled: boolean = false;
      function settle(action: () => void): void {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        action();
      }
      const timer: ReturnType<typeof setTimeout> = setTimeout((): void => {
        settle((): void => reject(new CappyAdapterError('HANDSHAKE_TIMEOUT', 'Cappy did not answer the hello in time')));
        this.dropSocket();
      }, this.options.handshakeTimeoutMs ?? 10_000);

      socket.addEventListener('open', (): void => this.sendHello());
      socket.addEventListener('message', (event: { data: unknown }): void => {
        this.receive(event.data, (message: HandshakeMessage): void => {
          switch (message.type) {
            case 'welcome':
              settle((): void => resolve({ protocol: message.protocol, controller: message.controller }));
              return;
            case 'reject':
              settle((): void => reject(new CappyRejectedError(message.code, message.message)));
              this.dropSocket();
              return;
            default:
              return assertNever(message);
          }
        });
      });
      socket.addEventListener('error', (event: { error?: unknown; message?: unknown }): void => {
        const detail: string =
          event?.error instanceof Error ? event.error.message : typeof event?.message === 'string' ? event.message : 'socket error';
        settle((): void => reject(new CappyAdapterError('CONNECTION_FAILED', `could not connect to Cappy: ${detail}`)));
      });
      socket.addEventListener('close', (): void => {
        settle((): void => reject(new CappyAdapterError('CONNECTION_CLOSED', 'the connection closed before the welcome')));
        detach(this.onClose());
      });
    });
  }

  /** Closes the connection. The running operation is disposed as disconnected. */
  close(): void {
    this.dropSocket();
  }

  private dropSocket(): void {
    try {
      this.socket?.close();
    } catch {
      // Already closed.
    }
  }

  private send(message: AdapterMessage): void {
    if (this.socket?.readyState === OPEN) this.socket.send(JSON.stringify(message));
  }

  private sendHello(): void {
    this.send({
      type: 'hello',
      protocol: { min: PROTOCOL_VERSION, max: PROTOCOL_VERSION },
      token: this.options.token,
      adapter: this.options.adapter,
      game: this.options.game,
      ...(this.options.build === undefined ? {} : { build: this.options.build }),
      capabilities: [...this.capabilities],
    });
  }

  private sendScenarios(): void {
    this.send({
      type: 'scenarios',
      scenarios: this.scenarios.map((scenario: ScenarioDefinition): ScenarioDefinition => ({ ...scenario })),
    });
  }

  private fail(op: string, code: string, message: string): void {
    this.send({ type: 'failed', op, code, message });
  }

  private async onClose(): Promise<void> {
    const active: Active | undefined = this.active;
    if (active !== undefined) await this.finish(active, 'disconnected');
    this.resolveClosed();
  }

  // Messages from Cappy

  private receive(data: unknown, onHandshake: (message: HandshakeMessage) => void): void {
    const packet: ReturnType<typeof parseControllerPacket> = parseControllerPacket(data);
    if (packet.kind === 'invalid') {
      const current: Active | undefined = this.active;
      const code: string = ERROR_CODES.PROTOCOL_INVALID_MESSAGE;
      // In v1 the adapter can reply only for an operation it can identify: `failed` ends the one the packet names, even
      // when the packet is the request that would have begun it. Without an op there is no legal reply. Cappy rejects an
      // adapter "error" message, and one sent during an operation fails that operation.
      if (current !== undefined && current.op === packet.op) detach(this.failActive(current, code, packet.reason));
      else if (this.welcomed && packet.op !== undefined && packet.op !== this.endedOp) this.fail(packet.op, code, packet.reason);
      this.reportControllerIssue(code, packet.reason, packet.op);
      return;
    }

    const message: ControllerMessage = packet.message;
    switch (message.type) {
      case 'welcome':
        if (!this.welcomed) {
          if (message.protocol !== PROTOCOL_VERSION) {
            onHandshake({ type: 'reject', code: ERROR_CODES.PROTOCOL_VERSION_INCOMPATIBLE, message: 'unsupported welcome protocol' });
            return;
          }
          this.welcomed = true;
          this.sendScenarios();
          onHandshake(message);
        }
        return;
      case 'reject':
        if (!this.welcomed) onHandshake(message);
        else this.reportControllerIssue(ERROR_CODES.PROTOCOL_OUT_OF_STATE, 'reject after the welcome');
        return;
      case 'ping':
        this.send({ type: 'pong', nonce: message.nonce });
        return;
      case 'error':
        this.reportControllerIssue(message.code, message.message, message.op);
        return;
      case 'list_scenarios':
      case 'prepare_scenario':
      case 'record_start':
      case 'prepare_replay':
      case 'start':
      case 'stop':
      case 'cancel':
        if (this.welcomed) this.dispatch(message);
        return;
      default:
        return assertNever(message);
    }
  }

  private reportControllerIssue(code: string, message: string, op?: string): void {
    try {
      this.options.onControllerError?.({ code, message, ...(op === undefined ? {} : { op }) });
    } catch {
      // Diagnostics are not allowed to close the adapter or interrupt the operation.
    }
  }

  private dispatch(message: RequestMessage): void {
    switch (message.type) {
      case 'list_scenarios':
        this.sendScenarios();
        return;
      case 'prepare_scenario':
        this.prepareScenario(message);
        return;
      case 'record_start':
        this.recordStart(message);
        return;
      case 'prepare_replay':
        this.prepareReplay(message);
        return;
      case 'start':
        this.startOperation(message.op);
        return;
      case 'stop':
        this.stopOperation(message.op);
        return;
      case 'cancel':
        if (this.active?.op === message.op) detach(this.finish(this.active, 'cancelled'));
        return;
      default:
        return assertNever(message);
    }
  }

  private begin(op: string): Active | undefined {
    if (typeof op !== 'string' || !OPERATION_ID_PATTERN.test(op)) return undefined;
    if (this.active !== undefined) {
      this.fail(op, ERROR_CODES.OPERATION_BUSY, 'another operation is active');
      return undefined;
    }
    this.active = new Active(op, (active: Active): OperationContext => this.contextFor(active));
    return this.active;
  }

  private prepareScenario(message: PrepareScenarioMessage): void {
    if (this.active !== undefined) {
      this.fail(message.op, ERROR_CODES.OPERATION_BUSY, 'another operation is active');
      return;
    }
    const scenario: ScenarioDefinition | undefined = this.scenarios.find(
      (candidate: ScenarioDefinition): boolean => candidate.id === message.scenario,
    );
    if (scenario === undefined) {
      this.fail(message.op, ERROR_CODES.SCENARIO_NOT_FOUND, `unknown scenario "${message.scenario}"`);
      return;
    }
    const handler: AdapterHandler = this.options.handler;
    if (handler.prepareScenario === undefined) {
      this.fail(message.op, ERROR_CODES.UNSUPPORTED_OPERATION, 'this adapter does not run scenarios');
      return;
    }
    const active: Active | undefined = this.begin(message.op);
    if (active === undefined) return;
    const prepare: (request: ScenarioRequest) => Promise<Operation> | Operation = handler.prepareScenario.bind(handler);
    detach(
      this.prepare(active, 'PREPARE_FAILED', (): Promise<Operation> | Operation =>
        prepare({ op: message.op, scenario, parameters: message.parameters ?? {}, presentation: message.presentation }),
      ),
    );
  }

  private prepareReplay(message: PrepareReplayMessage): void {
    if (this.active !== undefined) {
      this.fail(message.op, ERROR_CODES.OPERATION_BUSY, 'another operation is active');
      return;
    }
    const handler: AdapterHandler = this.options.handler;
    if (handler.prepareReplay === undefined) {
      this.fail(message.op, ERROR_CODES.REPLAY_UNSUPPORTED, 'this adapter does not play replays');
      return;
    }
    const active: Active | undefined = this.begin(message.op);
    if (active === undefined) return;
    const prepare: (request: ReplayRequest) => Promise<Operation> | Operation = handler.prepareReplay.bind(handler);
    detach(
      this.prepare(active, ERROR_CODES.REPLAY_UNSUPPORTED, async (): Promise<Operation> =>
        prepare({
          op: message.op,
          bytes: await readReplayHandoff(message.replay),
          handoff: message.replay,
          presentation: message.presentation,
        }),
      ),
    );
  }

  private async prepare(active: Active, fallbackCode: string, build: () => Promise<Operation> | Operation): Promise<void> {
    try {
      const operation: Operation = (await build()) ?? {};
      if (this.active !== active) {
        // Cancelled, or the connection dropped, while the handler was preparing.
        await this.dispose(operation, 'cancelled');
        return;
      }
      active.operation = operation;
      active.phase = 'ready';
      this.send({ type: 'ready', op: active.op });
    } catch (error: unknown) {
      await this.failActive(active, failureCode(error, fallbackCode), failureMessage(error));
    }
  }

  private recordStart(message: RecordStartMessage): void {
    if (this.active !== undefined) {
      this.fail(message.op, ERROR_CODES.OPERATION_BUSY, 'another operation is active');
      return;
    }
    const handler: AdapterHandler = this.options.handler;
    if (handler.startRecording === undefined || !this.capabilities.includes('freeform_recording')) {
      this.fail(message.op, ERROR_CODES.UNSUPPORTED_OPERATION, 'this adapter does not support freeform_recording');
      return;
    }
    const active: Active | undefined = this.begin(message.op);
    if (active === undefined) return;
    active.phase = 'running';
    const startRecording: NonNullable<AdapterHandler['startRecording']> = handler.startRecording.bind(handler);
    detach(this.record(active, (): HandlerStart => startRecording({ op: message.op }, active.context)));
  }

  private async record(active: Active, call: () => HandlerStart): Promise<void> {
    try {
      const operation: Operation = (await call()) ?? {};
      if (this.active !== active) await this.dispose(operation, 'cancelled');
      else active.operation = operation;
    } catch (error: unknown) {
      await this.failActive(active, failureCode(error, 'RECORD_FAILED'), failureMessage(error));
    }
  }

  private startOperation(op: string): void {
    const active: Active | undefined = this.active;
    const operation: Operation | undefined = active?.operation;
    if (active === undefined || active.op !== op || active.phase !== 'ready' || operation?.start === undefined) {
      this.fail(op, ERROR_CODES.PROTOCOL_OUT_OF_STATE, 'no prepared operation matches start');
      return;
    }
    active.phase = 'running';
    detach(this.run(active, (): HandlerOutcome => operation.start?.(active.context), 'OPERATION_FAILED'));
  }

  private stopOperation(op: string): void {
    const active: Active | undefined = this.active;
    const operation: Operation | undefined = active?.operation;
    if (active === undefined || active.op !== op || active.phase !== 'running' || operation?.stop === undefined) return;
    detach(this.run(active, (): HandlerOutcome => operation.stop?.(active.context), 'STOP_FAILED'));
  }

  private async run(active: Active, call: () => HandlerOutcome, fallbackCode: string): Promise<void> {
    try {
      const outcome: OperationResult | void = await call();
      if (isOperationResult(outcome)) active.context.completed(outcome.result, outcome.replay, outcome.fields);
    } catch (error: unknown) {
      await this.failActive(active, failureCode(error, fallbackCode), failureMessage(error));
    }
  }

  private async failActive(active: Active, code: string, message: string): Promise<void> {
    if (!this.isLive(active)) return;
    let text: string = message;
    const cleanup: Promise<ProcessTreeError | undefined> | undefined = this.options.supervisor?.pendingCleanup;
    if (cleanup !== undefined) {
      active.phase = 'failing';
      const failed: ProcessTreeError | undefined = await cleanup;
      // Cancelled, or the connection dropped, in the meantime.
      if (this.active !== active) return;
      if (failed !== undefined) text = `${message} (${failed.message})`;
    }
    this.fail(
      active.op,
      code.length === 0 || code.length > MAX_FAILURE_CODE_LENGTH ? 'OPERATION_FAILED' : code,
      text.slice(0, MAX_FAILURE_MESSAGE_LENGTH),
    );
    await this.finish(active, 'failed');
  }

  /** Whether the operation can still send something. */
  private isLive(active: Active): boolean {
    return this.active === active && active.phase !== 'failing';
  }

  // Operation state

  private contextFor(active: Active): OperationContext {
    const live: () => boolean = (): boolean => this.isLive(active);
    return {
      op: active.op,
      signal: active.abort.signal,
      started: (fields?: ExtensionFields): boolean => {
        if (!live() || active.startedSent) return false;
        active.startedSent = true;
        this.send({ ...fields, type: 'started', op: active.op });
        return true;
      },
      event: (
        name: string,
        t: number,
        payload?: unknown,
        options?: { readonly durationMs?: number; readonly fields?: ExtensionFields },
      ): boolean => {
        if (!EVENT_NAME_PATTERN.test(name)) throw new TypeError(`event name "${name}" is not one Cappy accepts`);
        if (typeof t !== 'number' || !Number.isFinite(t)) throw new TypeError(`event time must be a finite number, got ${String(t)}`);
        if (!live()) return false;
        this.send({
          ...options?.fields,
          type: 'event',
          op: active.op,
          t: Math.max(0, t),
          event: name,
          ...(options?.durationMs === undefined ? {} : { durationMs: Math.max(0, options.durationMs) }),
          ...(payload === undefined ? {} : { payload }),
        });
        return true;
      },
      completed: (result?: Readonly<Record<string, unknown>>, replay?: ReplayHandoff, fields?: ExtensionFields): boolean => {
        if (!live()) return false;
        if (!active.startedSent) {
          active.startedSent = true;
          this.send({ type: 'started', op: active.op });
        }
        this.send({
          ...fields,
          type: 'completed',
          op: active.op,
          ...(result === undefined ? {} : { result }),
          ...(replay === undefined ? {} : { replay }),
        });
        detach(this.finish(active, 'completed'));
        return true;
      },
      failed: (code: string, message: string): boolean => {
        if (!live()) return false;
        detach(this.failActive(active, code, message));
        return true;
      },
    };
  }

  private async finish(active: Active, reason: DisposeReason): Promise<void> {
    if (this.active === active) this.active = undefined;
    this.endedOp = active.op;
    if (!active.abort.signal.aborted) active.abort.abort();
    const operation: Operation | undefined = active.operation;
    active.operation = undefined;
    if (operation !== undefined) await this.dispose(operation, reason);
  }

  private async dispose(operation: Operation, reason: DisposeReason): Promise<void> {
    try {
      await operation.dispose?.(reason);
    } catch {
      // A failing cleanup cannot change how the operation ended.
    }
  }
}
