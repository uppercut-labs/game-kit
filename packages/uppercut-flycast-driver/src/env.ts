import { CappyAdapterError } from '@uppercut-labs/cappy-adapter';

export interface FlycastEnv {
  /** `FLYCAST_BIN`: the Flycast program. */
  executable: string;
  /** `FLYCAST_CONTENT`: the disc or ROM to boot. */
  content: string;
  /** `FLYCAST_WORK_DIR`: where run folders go. */
  workDir: string;
  /** `FLYCAST_BIOS_DIR`, when set. */
  biosDir?: string;
}

/** Reads the paths that belong to one machine from the environment, so no adapter has to hold them. */
export function readFlycastEnv(env: NodeJS.ProcessEnv = process.env): FlycastEnv {
  const need = (name: string): string => {
    const value = env[name];
    if (value === undefined || value === '') throw new CappyAdapterError('FLYCAST_ENV_MISSING', `set ${name}`);
    return value;
  };
  const biosDir = env.FLYCAST_BIOS_DIR;
  return {
    executable: need('FLYCAST_BIN'),
    content: need('FLYCAST_CONTENT'),
    workDir: need('FLYCAST_WORK_DIR'),
    ...(biosDir === undefined || biosDir === '' ? {} : { biosDir }),
  };
}
