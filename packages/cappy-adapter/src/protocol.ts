/*
 * The wire types of Cappy's adapter protocol, version 1. Every message is one UTF-8 JSON text frame with a `type`
 * field. Cappy's own page for adapter authors (docs/protocol.md in the Cappy repository) is the reference.
 */

/** The only protocol version this package speaks. */
export const PROTOCOL_VERSION: 1 = 1;

/** Environment variable that carries the WebSocket URL when Cappy launches a game. */
export const ENDPOINT_ENV: 'CAPPY_ENDPOINT' = 'CAPPY_ENDPOINT';

/** Environment variable that carries the per-launch session token the hello must echo. */
export const TOKEN_ENV: 'CAPPY_SESSION_TOKEN' = 'CAPPY_SESSION_TOKEN';

/** Largest message Cappy accepts, in bytes. */
export const MAX_MESSAGE_BYTES: number = 4 * 1024 * 1024;

/** Largest decoded replay payload that may travel inline; anything bigger goes by file. */
export const MAX_INLINE_REPLAY_BYTES: number = 1024 * 1024;

/** Longest failure message Cappy accepts. */
export const MAX_FAILURE_MESSAGE_LENGTH: 2000 = 2000;

/** Longest failure code Cappy accepts. */
export const MAX_FAILURE_CODE_LENGTH: 128 = 128;

/**
 * Codes that Cappy sends in `reject` and `error` messages, and codes an adapter reports in `failed`. A failure code is
 * any string of 1 to 128 characters, so an adapter may add its own (for example a launcher error).
 */
export const ERROR_CODES = {
  /** reject: the token in the hello was wrong. */
  PROTOCOL_UNAUTHENTICATED: 'PROTOCOL_UNAUTHENTICATED',
  /** reject: no protocol version both sides support. */
  PROTOCOL_VERSION_INCOMPATIBLE: 'PROTOCOL_VERSION_INCOMPATIBLE',
  /** reject or error: the message was not valid JSON or broke its schema. */
  PROTOCOL_INVALID_MESSAGE: 'PROTOCOL_INVALID_MESSAGE',
  /** error: a message that does not fit the operation's state. Also what this client reports for a stray `start`. */
  PROTOCOL_OUT_OF_STATE: 'PROTOCOL_OUT_OF_STATE',
  /** reject: the project requires a capability the hello did not list. */
  CAPABILITY_MISSING: 'CAPABILITY_MISSING',
  /** reject, or failed when a second operation arrives while one is active. */
  OPERATION_BUSY: 'OPERATION_BUSY',
  /** failed: no scenario with that id in the registry. */
  SCENARIO_NOT_FOUND: 'SCENARIO_NOT_FOUND',
  /** failed: the parameters do not suit the scenario. */
  INVALID_PARAMETERS: 'INVALID_PARAMETERS',
  /** failed: the replay is not one this adapter can play. */
  REPLAY_UNSUPPORTED: 'REPLAY_UNSUPPORTED',
  /** failed: the replay payload does not match its SHA-256 or byte count. */
  REPLAY_CORRUPT: 'REPLAY_CORRUPT',
  /** failed: the presentation names a camera the game does not have. */
  UNKNOWN_CAMERA: 'UNKNOWN_CAMERA',
  /** failed: the presentation asks for something the build cannot show, such as another time scale. */
  UNSUPPORTED_PRESENTATION: 'UNSUPPORTED_PRESENTATION',
  /** failed: the adapter does not do this kind of operation (for example freeform recording). */
  UNSUPPORTED_OPERATION: 'UNSUPPORTED_OPERATION',
  /** failed: a handler threw and gave no code of its own. */
  OPERATION_FAILED: 'OPERATION_FAILED',
} as const;

export type ErrorCode = (typeof ERROR_CODES)[keyof typeof ERROR_CODES];

export type ParameterType = 'string' | 'number' | 'integer' | 'boolean';
export type ParameterValue = string | number | boolean;

export type ScenarioParameterSpec = {
  readonly type: ParameterType;
  readonly description?: string;
  readonly required?: boolean;
  readonly default?: ParameterValue;
  readonly enum?: readonly (string | number)[];
  readonly minimum?: number;
  readonly maximum?: number;
};

/** One entry of the scenario registry an adapter sends after the welcome. */
export type ScenarioDefinition = {
  /** Stable lowercase id: letters a to z, digits, `_`, `.` and `-`, starting with a letter or digit. */
  readonly id: string;
  readonly name: string;
  /** Keyed by parameter name (letters, digits and `_`, not starting with a digit). */
  readonly parameters?: Readonly<Record<string, ScenarioParameterSpec>>;
  /** Lowercase snake_case capability names the scenario needs. */
  readonly requiredCapabilities?: readonly string[];
  readonly metadata?: Readonly<Record<string, unknown>>;
};

export type InlineReplay = {
  readonly kind: 'inline';
  readonly encoding: 'base64';
  readonly data: string;
  readonly sha256: string;
  readonly format?: string;
};

export type FileReplay = {
  readonly kind: 'file';
  /** Untrusted on Cappy's side: an adapter-supplied path never grants deletion authority. */
  readonly path: string;
  readonly sha256: string;
  readonly bytes: number;
  readonly format?: string;
};

/** How a replay payload travels between Cappy and an adapter. Its contents belong to the adapter. */
export type ReplayHandoff = InlineReplay | FileReplay;

/** The preset's presentation. Cappy defines `timeScale` (0.1 to 4) and `camera`; every other key is the adapter's own. */
export type Presentation = Readonly<Record<string, unknown>>;

export type Identity = {
  readonly name: string;
  readonly version: string;
};

// Adapter to Cappy

export type HelloMessage = {
  readonly type: 'hello';
  readonly protocol: { readonly min: number; readonly max: number };
  readonly token: string;
  readonly adapter: Identity;
  readonly game: { readonly id: string; readonly name?: string };
  readonly build?: string;
  readonly capabilities: readonly string[];
};

export type ScenariosMessage = { readonly type: 'scenarios'; readonly scenarios: readonly ScenarioDefinition[] };
export type ReadyMessage = { readonly type: 'ready'; readonly op: string };
export type StartedMessage = { readonly type: 'started'; readonly op: string };
export type EventMessage = {
  readonly type: 'event';
  readonly op: string;
  readonly t: number;
  readonly event: string;
  readonly durationMs?: number;
  readonly payload?: unknown;
};
export type CompletedMessage = {
  readonly type: 'completed';
  readonly op: string;
  readonly result?: Readonly<Record<string, unknown>>;
  readonly replay?: ReplayHandoff;
};
export type FailedMessage = { readonly type: 'failed'; readonly op: string; readonly code: string; readonly message: string };
export type PongMessage = { readonly type: 'pong'; readonly nonce: string };

export type AdapterMessage =
  HelloMessage | ScenariosMessage | ReadyMessage | StartedMessage | EventMessage | CompletedMessage | FailedMessage | PongMessage;

// Cappy to adapter

export type WelcomeMessage = { readonly type: 'welcome'; readonly protocol: number; readonly controller: Identity };
export type RejectMessage = { readonly type: 'reject'; readonly code: string; readonly message: string };
export type ListScenariosMessage = { readonly type: 'list_scenarios' };
export type PrepareScenarioMessage = {
  readonly type: 'prepare_scenario';
  readonly op: string;
  readonly scenario: string;
  readonly parameters: Readonly<Record<string, ParameterValue>>;
  readonly presentation?: Presentation;
};
export type RecordStartMessage = { readonly type: 'record_start'; readonly op: string };
export type PrepareReplayMessage = {
  readonly type: 'prepare_replay';
  readonly op: string;
  readonly replay: ReplayHandoff;
  readonly presentation?: Presentation;
};
export type StartMessage = { readonly type: 'start'; readonly op: string };
export type StopMessage = { readonly type: 'stop'; readonly op: string };
export type CancelMessage = { readonly type: 'cancel'; readonly op: string };
export type PingMessage = { readonly type: 'ping'; readonly nonce: string };
export type ErrorMessage = { readonly type: 'error'; readonly code: string; readonly message: string; readonly op?: string };

/** The messages that answer the hello. */
export type HandshakeMessage = WelcomeMessage | RejectMessage;

/** The messages that ask the adapter to do something once the handshake is over. */
export type RequestMessage =
  ListScenariosMessage | PrepareScenarioMessage | RecordStartMessage | PrepareReplayMessage | StartMessage | StopMessage | CancelMessage;

export type ControllerMessage = HandshakeMessage | RequestMessage | PingMessage | ErrorMessage;

/** What Cappy tells the adapter once the handshake succeeds. */
export type Welcome = {
  readonly protocol: number;
  readonly controller: Identity;
};

/** The fields Cappy accepts on a scenario and on a parameter spec. It refuses the whole scenario list for any other. */
const SCENARIO_FIELDS = {
  id: true,
  name: true,
  parameters: true,
  requiredCapabilities: true,
  metadata: true,
} as const satisfies Readonly<Record<keyof ScenarioDefinition, true>>;
const PARAMETER_FIELDS = {
  type: true,
  description: true,
  required: true,
  default: true,
  enum: true,
  minimum: true,
  maximum: true,
} as const satisfies Readonly<Record<keyof ScenarioParameterSpec, true>>;
const PARAMETER_TYPES = {
  string: true,
  number: true,
  integer: true,
  boolean: true,
} as const satisfies Readonly<Record<ParameterType, true>>;

function checkParameterFields(scenarioId: string, name: string, spec: unknown): void {
  if (
    typeof spec !== 'object' ||
    spec === null ||
    Array.isArray(spec) ||
    !Object.hasOwn(spec, 'type') ||
    !('type' in spec) ||
    typeof spec.type !== 'string' ||
    !Object.hasOwn(PARAMETER_TYPES, spec.type)
  ) {
    throw new TypeError(`scenario "${scenarioId}" parameter "${name}" needs a type of string, number, integer or boolean`);
  }
  for (const field of Object.keys(spec)) {
    if (!Object.hasOwn(PARAMETER_FIELDS, field)) {
      throw new TypeError(`scenario "${scenarioId}" parameter "${name}" has a field Cappy does not accept: "${field}"`);
    }
  }
}

const CAPABILITY_NAME: RegExp = /^[a-z][a-z0-9_]{0,63}$/;
const SCENARIO_ID: RegExp = /^[a-z0-9][a-z0-9_.-]{0,127}$/;
const PARAMETER_NAME: RegExp = /^[A-Za-z_][A-Za-z0-9_]*$/;

/** The pattern Cappy requires of operation ids. */
export const OPERATION_ID_PATTERN: RegExp = /^[A-Za-z0-9_-]{1,64}$/;

/** The pattern Cappy requires of event names. */
export const EVENT_NAME_PATTERN: RegExp = /^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/;

/**
 * Checks a hello's capabilities and a scenario registry against the patterns Cappy enforces, so a bad registry fails
 * when the adapter is built instead of as a protocol violation in the middle of a capture. Throws a `TypeError`
 * naming the first problem.
 */
export function assertValidRegistry(capabilities: readonly string[], scenarios: readonly ScenarioDefinition[]): void {
  for (const name of capabilities) {
    if (!CAPABILITY_NAME.test(name)) {
      throw new TypeError(`capability "${name}" must be lowercase snake_case, starting with a letter`);
    }
  }
  let seen: Set<string> = new Set<string>();
  for (const scenario of scenarios) {
    if (!SCENARIO_ID.test(scenario.id)) {
      throw new TypeError(`scenario id "${scenario.id}" must be lowercase letters, digits, "_", "." or "-"`);
    }
    if (seen.has(scenario.id)) throw new TypeError(`scenario id "${scenario.id}" is listed twice`);
    seen.add(scenario.id);
    if (scenario.name === '') throw new TypeError(`scenario "${scenario.id}" needs a name`);
    for (const field of Object.keys(scenario)) {
      if (!Object.hasOwn(SCENARIO_FIELDS, field)) {
        throw new TypeError(`scenario "${scenario.id}" has a field Cappy does not accept: "${field}" (put extra values in metadata)`);
      }
    }
    for (const [name, spec] of Object.entries(scenario.parameters ?? {})) {
      if (!PARAMETER_NAME.test(name)) {
        throw new TypeError(`scenario "${scenario.id}" parameter "${name}" must be a plain identifier`);
      }
      checkParameterFields(scenario.id, name, spec);
    }
    for (const name of scenario.requiredCapabilities ?? []) {
      if (!CAPABILITY_NAME.test(name)) {
        throw new TypeError(`scenario "${scenario.id}" capability "${name}" must be lowercase snake_case`);
      }
    }
  }
}
