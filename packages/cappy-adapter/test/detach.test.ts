import { describe, expect, it, vi } from 'vitest';
import { detach } from '../src/detach.js';

describe('detached work', (): void => {
  it('throws a failure where the process sees it instead of dropping it', async (): Promise<void> => {
    const failure: Error = new Error('a defect in a detached task');
    const tick = vi.spyOn(process, 'nextTick').mockImplementation((): void => undefined);
    try {
      detach(Promise.reject(failure));
      await Promise.resolve();
      await Promise.resolve();
      expect(tick).toHaveBeenCalledTimes(1);
      const rethrow: (() => void) | undefined = tick.mock.calls[0]?.[0] as (() => void) | undefined;
      expect((): void => rethrow?.()).toThrow(failure);
    } finally {
      tick.mockRestore();
    }
  });
});
