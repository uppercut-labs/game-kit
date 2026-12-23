import { readdirSync } from 'node:fs';
import path from 'node:path';
import { type EmulatorProfile, LaunchError, type SettingValue, applyIni, mergeSettings, renderFlags } from './profile.js';
import type { LaunchOptions, SeedFile } from './session.js';

/** The `pvr.rend` number of each renderer this builder selects. `dx11` is Windows only. */
export const FLYCAST_RENDERERS = { opengl: 0, dx11: 2, vulkan: 4 } as const;
export type FlycastRenderer = keyof typeof FLYCAST_RENDERERS;

/** The internal render heights: 1x, 2x, 3x, 4x and 4.5x of the console's 480 lines. */
export const FLYCAST_HEIGHTS = [480, 960, 1440, 1920, 2160] as const;
export type FlycastHeight = (typeof FLYCAST_HEIGHTS)[number];

/** The `Dreamcast.Cable` numbers. */
export const FLYCAST_CABLES = { vga: 0, rgb: 2, composite: 3 } as const;
export type FlycastCable = (typeof FLYCAST_CABLES)[keyof typeof FLYCAST_CABLES];

export type FlycastPlatform = 'dreamcast' | 'naomi';

export interface FlycastConfigOptions {
  /** Which machine the content is for. Defaults to `dreamcast`. */
  platform?: FlycastPlatform;
  /** Defaults to `vulkan`. */
  renderer?: FlycastRenderer;
  /** `rend.Resolution`, the height of the picture Flycast renders. Defaults to 1920. */
  internalHeight?: FlycastHeight;
  /**
   * `rend.EmulateFramebuffer`: render at the console's own resolution into video RAM. Only for a 480-line run that
   * reads video RAM; refused with a larger `internalHeight`. Defaults to false.
   */
  emulateFramebuffer?: boolean;
  /** Defaults to true. */
  fixUpscaleBleedingEdge?: boolean;
  /** Defaults to 16. */
  anisotropicFiltering?: 1 | 2 | 4 | 8 | 16;
  /** Defaults to true. */
  linearInterpolation?: boolean;
  /** `rend.WideScreen`. Defaults to false. */
  wideScreen?: boolean;
  /** The video cable of a Dreamcast. Defaults to 0 (VGA). Refused for `naomi`, which has no cable setting. */
  cable?: FlycastCable;
  /** Defaults to true. */
  threadedRendering?: boolean;
  /** Publish frames over Spout (Windows) or Syphon (macOS), for a build of Flycast that has video routing. */
  videoRouting?: boolean;
  /** Scale the routed picture to `videoRoutingVRes`. */
  videoRoutingScale?: boolean;
  /** The height of the routed picture when it is scaled. */
  videoRoutingVRes?: number;
  /** The name of a Lua script in Flycast's config folder, run at start. */
  luaFile?: string;
  /** Silent audio backend and zero volume. Defaults to true. */
  audioMuted?: boolean;
  /** Load this savestate slot (0 to 99) when the game starts. */
  loadStateSlot?: number;
  /** Save to this savestate slot when the game is closed. Flycast has one slot setting, so it must match `loadStateSlot`. */
  saveStateSlot?: number;
}

export interface FlycastConfig {
  /** Settings as `section:key`, the form the `flycast` profile passes with `-config`. */
  settings: Record<string, SettingValue>;
  /** The same settings as the text of an `emu.cfg`. */
  ini: string;
  /** The same settings as `-config section:key=value` arguments, for a launch outside a session. */
  args: string[];
}

function fail(message: string): never {
  throw new LaunchError('BAD_CONFIG', message);
}

function checkSlot(slot: number | undefined, name: string): void {
  if (slot !== undefined && !(Number.isInteger(slot) && slot >= 0 && slot <= 99)) fail(`${name} must be a whole number from 0 to 99, got ${slot}`);
}

/** Builds a muted Flycast configuration. Throws `LaunchError` (`BAD_CONFIG`) for a combination that cannot work. */
export function buildFlycastConfig(options: FlycastConfigOptions = {}): FlycastConfig {
  const platform = options.platform ?? 'dreamcast';
  const renderer = options.renderer ?? 'vulkan';
  const height = options.internalHeight ?? 1920;
  const emulateFramebuffer = options.emulateFramebuffer ?? false;
  const muted = options.audioMuted ?? true;
  const { cable, luaFile, loadStateSlot, saveStateSlot, videoRouting, videoRoutingScale, videoRoutingVRes } = options;

  if (platform !== 'dreamcast' && platform !== 'naomi') fail(`unknown platform "${String(platform)}"`);
  if (!Object.hasOwn(FLYCAST_RENDERERS, renderer)) fail(`unknown renderer "${renderer}"; known: ${Object.keys(FLYCAST_RENDERERS).join(', ')}`);
  if (!FLYCAST_HEIGHTS.includes(height)) fail(`internalHeight must be one of ${FLYCAST_HEIGHTS.join(', ')}, got ${String(height)}`);
  if (emulateFramebuffer && height > 480) fail(`emulateFramebuffer draws at 480 lines, so it cannot be used with internalHeight ${height}`);
  if (platform === 'naomi' && cable !== undefined) fail('a NAOMI board has no cable setting');
  if (luaFile !== undefined && /[/\\,"']/.test(luaFile)) fail(`luaFile is a file name without folders, commas or quotes, got ${luaFile}`);
  checkSlot(loadStateSlot, 'loadStateSlot');
  checkSlot(saveStateSlot, 'saveStateSlot');
  if (loadStateSlot !== undefined && saveStateSlot !== undefined && loadStateSlot !== saveStateSlot) {
    fail(`Flycast has one savestate slot setting; loadStateSlot ${loadStateSlot} and saveStateSlot ${saveStateSlot} differ`);
  }

  const yesNo = (value: boolean): string => (value ? 'yes' : 'no');
  const slot = loadStateSlot ?? saveStateSlot;
  const settings: Record<string, SettingValue> = {
    'config:pvr.rend': FLYCAST_RENDERERS[renderer],
    'config:rend.Resolution': height,
    'config:rend.EmulateFramebuffer': yesNo(emulateFramebuffer),
    'config:rend.FixUpscaleBleedingEdge': yesNo(options.fixUpscaleBleedingEdge ?? true),
    'config:rend.AnisotropicFiltering': options.anisotropicFiltering ?? 16,
    'config:rend.LinearInterpolation': yesNo(options.linearInterpolation ?? true),
    'config:rend.WideScreen': yesNo(options.wideScreen ?? false),
    'config:rend.ThreadedRendering': yesNo(options.threadedRendering ?? true),
    'config:rend.vsync': 'no',
    'config:rend.ShowFPS': 'no',
    ...(platform === 'dreamcast' ? { 'config:Dreamcast.Cable': cable ?? FLYCAST_CABLES.vga } : {}),
    ...(videoRouting === undefined ? {} : { 'config:rend.VideoRouting': yesNo(videoRouting) }),
    ...(videoRoutingScale === undefined ? {} : { 'config:rend.VideoRoutingScale': yesNo(videoRoutingScale) }),
    ...(videoRoutingVRes === undefined ? {} : { 'config:rend.VideoRoutingVRes': videoRoutingVRes }),
    ...(luaFile === undefined ? {} : { 'config:LuaFileName': luaFile }),
    'config:Dreamcast.AutoLoadState': yesNo(loadStateSlot !== undefined),
    'config:Dreamcast.AutoSaveState': yesNo(saveStateSlot !== undefined),
    ...(slot === undefined ? {} : { 'config:Dreamcast.SavestateSlot': slot }),
    'audio:backend': muted ? 'null' : 'auto',
    'config:aica.Volume': muted ? 0 : 100,
    'window:fullscreen': 'no',
  };
  const sections = Object.fromEntries(Object.entries(settings).map(([key, value]) => [key.replace(':', '/'), value]));
  return { settings, ini: applyIni('', sections), args: renderFlags(['-config', '{key}={value}'], settings) };
}

export interface FlycastDirs {
  /** Where Flycast reads `emu.cfg` and Lua scripts. */
  config: string;
  /** Where it reads the BIOS and keeps NVRAM, VMU saves and savestates. */
  data: string;
}

/**
 * The folders Flycast uses when it runs inside `profileDir`: beside the program on Windows (so the program has to be
 * copied there), under `HOME` on macOS, and under the XDG folders on Linux. `flycastOptions` sets all of that up.
 */
export function flycastDirs(profileDir: string, host: NodeJS.Platform = process.platform): FlycastDirs {
  const root = path.resolve(profileDir);
  if (host === 'win32') return { config: root, data: path.join(root, 'data') };
  if (host === 'darwin') return { config: path.join(root, '.flycast'), data: path.join(root, '.flycast', 'data') };
  return { config: path.join(root, '.config', 'flycast'), data: path.join(root, '.local', 'share', 'flycast') };
}

/** The file Flycast uses for a savestate of `content` in `slot`, inside the data folder. */
export function flycastStateFile(content: string, slot = 0): string {
  const base = path.basename(content, path.extname(content));
  return `${base}${slot > 0 ? `_${slot}` : ''}.state`;
}

/** The BIOS and flash files copied from `biosDir`, when they are there. */
const BIOS_FILES: Readonly<Record<FlycastPlatform, readonly string[]>> = {
  dreamcast: ['dc_boot.bin', 'dc_bios.bin', 'dc_flash.bin', 'dc_nvmem.bin'],
  naomi: ['naomi.zip'],
};

/** Keeps the window from taking focus, and a physical pad from reaching an unfocused run. */
const UNFOCUSED_ENV: Readonly<Record<string, string>> = {
  SDL_WINDOW_NO_ACTIVATION_WHEN_SHOWN: '1',
  SDL_WINDOW_ACTIVATE_WHEN_SHOWN: '0',
  SDL_WINDOW_ACTIVATE_WHEN_RAISED: '0',
  SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS: '0',
};

/** The `.dll` files directly in `folder`, or none when it cannot be read. */
function programDlls(folder: string): string[] {
  try {
    return readdirSync(folder, { withFileTypes: true })
      .filter((entry) => entry.isFile() && entry.name.toLowerCase().endsWith('.dll'))
      .map((entry) => path.join(folder, entry.name))
      .sort();
  } catch {
    return [];
  }
}

export interface FlycastOptions
  extends Omit<LaunchOptions, 'profile' | 'profileDir' | 'executable'>,
    Omit<FlycastConfigOptions, 'luaFile' | 'audioMuted'> {
  /** The Flycast program. On Windows it is copied into `profileDir`, with the DLLs beside it, unless it is already there. */
  executable: string;
  /** The folder for this run. Flycast's config, BIOS, saves and states live in it. */
  profileDir: string;
  /** The profile to start from. Defaults to the built-in `flycast`. */
  profile?: EmulatorProfile;
  /** A Lua script to run. It is copied into Flycast's config folder. */
  luaFile?: string;
  /** A folder with the BIOS files (`dc_boot.bin`, `dc_flash.bin`, `dc_nvmem.bin`, or `naomi.zip`). Never written to. */
  biosDir?: string;
  /**
   * On Windows, copy every `.dll` in the program's folder along with the program, as a MinGW or MSYS2 build needs.
   * Defaults to true.
   */
  shouldCopyDlls?: boolean;
  /** Other files the program needs beside it, copied with it on Windows. */
  runtimeFiles?: readonly string[];
  /**
   * A command and its arguments that starts Flycast, such as a launcher that opens it on another desktop. Flycast's
   * path and arguments are appended to it.
   */
  wrapper?: readonly string[];
  /** The operating system the run happens on. Defaults to this one. */
  host?: NodeJS.Platform;
}

/**
 * Builds the launch options for a Flycast run in its own folder: the `flycast` profile, the settings of
 * `buildFlycastConfig` as `-config` arguments and as `emu.cfg`, the BIOS and the Lua script copied into place, and the
 * environment that keeps the window in the background. `mute` (default true) decides the audio. Everything else in
 * `options` is passed through, and `settings` and `env` given here win over the ones this adds.
 */
export function flycastOptions(options: FlycastOptions): LaunchOptions {
  const {
    platform, renderer, internalHeight, emulateFramebuffer, fixUpscaleBleedingEdge, anisotropicFiltering,
    linearInterpolation, wideScreen, cable, threadedRendering, videoRouting, videoRoutingScale, videoRoutingVRes,
    loadStateSlot, saveStateSlot, luaFile, biosDir, shouldCopyDlls = true, runtimeFiles, wrapper, host = process.platform,
    executable, profileDir, profile, ...rest
  } = options;
  const root = path.resolve(profileDir);
  const dirs = flycastDirs(root, host);
  const inProfile = (file: string): string => path.relative(root, file);

  const config = buildFlycastConfig({
    platform, renderer, internalHeight, emulateFramebuffer, fixUpscaleBleedingEdge, anisotropicFiltering,
    linearInterpolation, wideScreen, cable, threadedRendering, videoRouting, videoRoutingScale, videoRoutingVRes,
    loadStateSlot, saveStateSlot,
    luaFile: luaFile === undefined ? undefined : path.basename(luaFile),
    audioMuted: rest.mute ?? true,
  });

  const seeds: SeedFile[] = [];
  let program = path.resolve(executable);
  // Flycast on Windows reads its config from the folder of the program, so a program elsewhere gets a copy here.
  const inOwnFolder = host === 'win32' && path.relative(root, path.dirname(program)) === '';
  if (host === 'win32' && !inOwnFolder) {
    const dlls = shouldCopyDlls ? programDlls(path.dirname(program)) : [];
    for (const from of new Set([program, ...dlls, ...(runtimeFiles ?? []).map((file) => path.resolve(file))])) seeds.push({ from, to: path.basename(from), overwrite: true });
    program = path.join(root, path.basename(program));
  }
  if (biosDir !== undefined) {
    for (const name of BIOS_FILES[platform ?? 'dreamcast']) {
      seeds.push({ from: path.join(biosDir, name), to: inProfile(path.join(dirs.data, name)), optional: true });
    }
  }
  if (luaFile !== undefined) {
    seeds.push({ from: luaFile, to: inProfile(path.join(dirs.config, path.basename(luaFile))), overwrite: true });
  }
  // A program that already sits in the run folder may have an emu.cfg of its own there; `-config` covers it.
  const writes = inOwnFolder ? [] : [{ to: inProfile(path.join(dirs.config, 'emu.cfg')), text: config.ini }];

  const homes: Record<string, string> =
    host === 'win32'
      ? {}
      : host === 'darwin'
        ? { HOME: root, CFFIXED_USER_HOME: root }
        : { HOME: root, XDG_CONFIG_HOME: path.join(root, '.config'), XDG_DATA_HOME: path.join(root, '.local', 'share') };

  const [command, ...commandRest] = wrapper ?? [];
  return {
    ...rest,
    profile: profile ?? 'flycast',
    profileDir: root,
    executable: command ?? program,
    commandArgs: [...(command === undefined ? [] : [...commandRest, program]), ...(rest.commandArgs ?? [])],
    cwd: rest.cwd ?? root,
    env: { ...homes, ...UNFOCUSED_ENV, ...rest.env },
    seedFiles: [...seeds, ...(rest.seedFiles ?? [])],
    writeFiles: [...writes, ...(rest.writeFiles ?? [])],
    settings: mergeSettings(config.settings, rest.settings),
  };
}
