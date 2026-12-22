import { CappyAdapterError } from './errors.js';

const MAX_TIMER_MS: number = 2_147_483_647;

export function checkDelay(ms: number, name: string, allowsZero: boolean = false): void {
  if (!Number.isSafeInteger(ms) || ms < (allowsZero ? 0 : 1) || ms > MAX_TIMER_MS) {
    throw new RangeError(`${name} must be an integer from ${allowsZero ? 0 : 1} to ${MAX_TIMER_MS} milliseconds`);
  }
}

export function timeoutError(ms: number, waitingFor: string): CappyAdapterError {
  return new CappyAdapterError('OPERATION_TIMEOUT', `${waitingFor} exceeded its ${ms} ms deadline`);
}

export function cancelledError(): CappyAdapterError {
  return new CappyAdapterError('OPERATION_CANCELLED', 'the operation was cancelled');
}

export function armDeadline(ms: number | undefined, expire: () => void): () => void {
  if (ms === undefined) return (): void => undefined;
  const timer: ReturnType<typeof setTimeout> = setTimeout(expire, ms);
  return (): void => clearTimeout(timer);
}
