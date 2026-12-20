import { describe, expect, it } from 'vitest';
import { parseControllerPacket } from '../src/controller-packet.js';
import { MAX_MESSAGE_BYTES } from '../src/index.js';

const SHA: string = '0'.repeat(64);

const valid: readonly unknown[] = [
  { type: 'welcome', protocol: 1, controller: { name: 'controller', version: '1' } },
  { type: 'reject', code: 'BUSY', message: 'later' },
  { type: 'list_scenarios' },
  { type: 'prepare_scenario', op: 'o_1', scenario: 'demo', parameters: { name: 'a', speed: 2.5, active: false }, presentation: { camera: 'wide' } },
  { type: 'record_start', op: 'o_1' },
  { type: 'prepare_replay', op: 'o_1', replay: { kind: 'inline', data: 'QQ==', encoding: 'base64', sha256: SHA } },
  { type: 'prepare_replay', op: 'o_1', replay: { kind: 'file', path: 'demo.replay', sha256: SHA, bytes: 1, format: 'demo' } },
  { type: 'start', op: 'o_1' },
  { type: 'stop', op: 'o_1' },
  { type: 'cancel', op: 'o_1' },
  { type: 'ping', nonce: '' },
  { type: 'error', code: 'NOTE', message: '' },
  { type: 'error', code: 'NOTE', message: '', op: 'o_1' },
];

const invalid: readonly unknown[] = [
  null, [],
  { type: 'not_a_message' },
  { type: 'welcome', protocol: 1.5, controller: { name: 'controller', version: '1' } },
  { type: 'welcome', protocol: 1, controller: { name: 'controller', version: '1', extra: true } },
  { type: 'reject', code: false, message: 'bad' },
  { type: 'list_scenarios', other: true },
  { type: 'prepare_scenario', op: 'o', scenario: 'demo' },
  { type: 'prepare_scenario', op: 'o', scenario: 'demo', parameters: { speed: [] } },
  { type: 'prepare_scenario', op: 'o', scenario: 'demo', parameters: {}, presentation: [] },
  { type: 'record_start', op: 'bad op' },
  { type: 'prepare_replay', op: 'o', replay: { kind: 'file', path: 'demo', bytes: -1, sha256: SHA } },
  { type: 'prepare_replay', op: 'o', replay: { kind: 'file', path: '', bytes: 0, sha256: SHA } },
  { type: 'prepare_replay', op: 'o', replay: { kind: 'inline', encoding: 'base64', data: 'ø', sha256: SHA } },
  { type: 'prepare_replay', op: 'o', replay: { kind: 'inline', encoding: 'base64', data: '', sha256: SHA, format: '' } },
  { type: 'start', op: 7 },
  { type: 'stop' },
  { type: 'cancel', op: 'o', force: true },
  { type: 'ping', nonce: 'a'.repeat(65) },
  { type: 'error', code: 'NOTE', message: '', op: null },
];

describe('controller packet validation', (): void => {
  it('accepts each controller wire shape, including both replay variants', (): void => {
    for (const input of valid) expect(parseControllerPacket(JSON.stringify(input))).toEqual({ kind: 'parsed', message: input });
  });

  it('rejects unexpected keys, missing fields and invalid values', (): void => {
    for (const input of invalid) expect(parseControllerPacket(JSON.stringify(input))).toMatchObject({ kind: 'invalid' });
    const overflow: string = '{"type":"prepare_scenario","op":"o","scenario":"demo","parameters":{"speed":1e999}}';
    expect(parseControllerPacket(overflow)).toMatchObject({ kind: 'invalid', op: 'o' });
  });

  it('refuses non-text, invalid JSON and oversized UTF-8 before dispatch', (): void => {
    expect(parseControllerPacket(new Uint8Array([123, 125]))).toMatchObject({ kind: 'invalid', reason: 'binary frames are not part of the protocol' });
    expect(parseControllerPacket('{')).toMatchObject({ kind: 'invalid', reason: 'message is not valid JSON' });
    const tooLong: string = JSON.stringify({ type: 'error', code: 'NOTE', message: 'é'.repeat(MAX_MESSAGE_BYTES / 2) });
    expect(parseControllerPacket(tooLong)).toMatchObject({ kind: 'invalid', reason: 'message exceeds the protocol byte limit' });
  });
});
