import {
  MAX_INLINE_REPLAY_BYTES,
  MAX_MESSAGE_BYTES,
  OPERATION_ID_PATTERN,
  type ControllerMessage,
  type Identity,
  type ParameterValue,
  type ReplayHandoff,
} from './protocol.js';

type Fields = Readonly<Record<string, unknown>>;
type ParsedPacket = { readonly kind: 'parsed'; readonly message: ControllerMessage };
type InvalidPacket = { readonly kind: 'invalid'; readonly reason: string; readonly op?: string };
type ControllerPacket = ParsedPacket | InvalidPacket;

const SHA256: RegExp = /^[a-f0-9]{64}$/;
const BASE64: RegExp = /^[A-Za-z0-9+/]*={0,2}$/;
const MAX_BASE64_LENGTH: number = Math.ceil(MAX_INLINE_REPLAY_BYTES / 3) * 4;

function isObject(value: unknown): value is Fields {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function hasOnly(fields: Fields, names: readonly string[]): boolean {
  return Object.keys(fields).every((key: string): boolean => names.includes(key));
}

function isOp(value: unknown): value is string {
  return typeof value === 'string' && OPERATION_ID_PATTERN.test(value);
}

function isParameters(value: unknown): value is Readonly<Record<string, ParameterValue>> {
  return (
    isObject(value) &&
    Object.values(value).every(
      (item: unknown): boolean =>
        typeof item === 'string' || typeof item === 'boolean' || (typeof item === 'number' && Number.isFinite(item)),
    )
  );
}

function isIdentity(value: unknown): value is Identity {
  return (
    isObject(value) &&
    hasOnly(value, ['name', 'version']) &&
    typeof value['name'] === 'string' &&
    value['name'] !== '' &&
    typeof value['version'] === 'string' &&
    value['version'] !== ''
  );
}

function isReplay(value: unknown): value is ReplayHandoff {
  if (!isObject(value) || typeof value['sha256'] !== 'string' || !SHA256.test(value['sha256'])) return false;

  const format: unknown = value['format'];
  if (format !== undefined && (typeof format !== 'string' || format.length < 1 || format.length > 128)) return false;

  switch (value['kind']) {
    case 'inline': {
      const data: unknown = value['data'];
      return (
        hasOnly(value, ['kind', 'encoding', 'data', 'sha256', 'format']) &&
        value['encoding'] === 'base64' &&
        typeof data === 'string' &&
        data.length <= MAX_BASE64_LENGTH &&
        BASE64.test(data)
      );
    }
    case 'file': {
      const bytes: unknown = value['bytes'];
      const path: unknown = value['path'];
      return (
        hasOnly(value, ['kind', 'path', 'sha256', 'bytes', 'format']) &&
        typeof path === 'string' &&
        path.length >= 1 &&
        path.length <= 4096 &&
        typeof bytes === 'number' &&
        Number.isSafeInteger(bytes) &&
        bytes >= 0
      );
    }
    default:
      return false;
  }
}

function invalid(reason: string, op: string | undefined = undefined): InvalidPacket {
  return { kind: 'invalid', reason, ...(op === undefined ? {} : { op }) };
}

function parsed(message: ControllerMessage): ParsedPacket {
  return { kind: 'parsed', message };
}

/** Decode only UTF-8 JSON text frames. The controller's protocol v1 schemas define these exact wire fields. */
export function parseControllerPacket(data: unknown): ControllerPacket {
  if (typeof data !== 'string') return invalid('binary frames are not part of the protocol');
  if (Buffer.byteLength(data, 'utf8') > MAX_MESSAGE_BYTES) return invalid('message exceeds the protocol byte limit');

  let raw: unknown;
  try {
    raw = JSON.parse(data);
  } catch {
    return invalid('message is not valid JSON');
  }
  if (!isObject(raw)) return invalid('message is not an object');

  const type: unknown = raw['type'];
  const op: string | undefined = isOp(raw['op']) ? raw['op'] : undefined;
  switch (type) {
    case 'welcome': {
      const protocol: unknown = raw['protocol'];
      const controller: unknown = raw['controller'];
      if (
        !hasOnly(raw, ['type', 'protocol', 'controller']) ||
        typeof protocol !== 'number' ||
        !Number.isInteger(protocol) ||
        protocol < 1 ||
        protocol > 1000 ||
        !isIdentity(controller)
      ) {
        return invalid('invalid welcome');
      }
      return parsed({ type, protocol, controller });
    }
    case 'reject':
    case 'error': {
      const code: unknown = raw['code'];
      const message: unknown = raw['message'];
      if (typeof code !== 'string' || typeof message !== 'string') return invalid('invalid diagnostic', op);
      if (type === 'reject') {
        return hasOnly(raw, ['type', 'code', 'message']) ? parsed({ type, code, message }) : invalid('invalid reject');
      }
      if (!hasOnly(raw, ['type', 'code', 'message', 'op']) || (raw['op'] !== undefined && op === undefined)) {
        return invalid('invalid error');
      }
      return parsed({ type, code, message, ...(op === undefined ? {} : { op }) });
    }
    case 'list_scenarios':
      return hasOnly(raw, ['type']) ? parsed({ type }) : invalid('invalid scenario list request', op);
    case 'prepare_scenario': {
      const scenario: unknown = raw['scenario'];
      const parameters: unknown = raw['parameters'];
      const presentation: unknown = raw['presentation'];
      if (
        op === undefined ||
        !hasOnly(raw, ['type', 'op', 'scenario', 'parameters', 'presentation']) ||
        typeof scenario !== 'string' ||
        scenario === '' ||
        !isParameters(parameters) ||
        (presentation !== undefined && !isObject(presentation))
      ) {
        return invalid('invalid prepare_scenario', op);
      }
      return parsed({ type, op, scenario, parameters, ...(presentation === undefined ? {} : { presentation }) });
    }
    case 'prepare_replay': {
      const replay: unknown = raw['replay'];
      const presentation: unknown = raw['presentation'];
      if (
        op === undefined ||
        !hasOnly(raw, ['type', 'op', 'replay', 'presentation']) ||
        !isReplay(replay) ||
        (presentation !== undefined && !isObject(presentation))
      ) {
        return invalid('invalid prepare_replay', op);
      }
      return parsed({ type, op, replay, ...(presentation === undefined ? {} : { presentation }) });
    }
    case 'record_start':
    case 'start':
    case 'stop':
    case 'cancel':
      return op === undefined || !hasOnly(raw, ['type', 'op']) ? invalid('invalid operation message', op) : parsed({ type, op });
    case 'ping': {
      const nonce: unknown = raw['nonce'];
      return !hasOnly(raw, ['type', 'nonce']) || typeof nonce !== 'string' || nonce.length > 64
        ? invalid('invalid ping', op)
        : parsed({ type, nonce });
    }
    default:
      return invalid('unknown controller message type', op);
  }
}
