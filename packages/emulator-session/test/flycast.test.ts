import { mkdir, readFile, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import {
  FLYCAST_RENDERERS,
  type FlycastConfigOptions,
  buildFlycastConfig,
  flycastDirs,
  flycastOptions,
  flycastStateFile,
  launchEmulator,
  prepareLaunch,
} from '../src/index.js';
import { fakeEmulator, scratch } from './support.js';

/** The upscaled capture settings: Vulkan, no framebuffer emulation, 4x, 16x anisotropic, VGA. */
const HD = {
  'config:pvr.rend': 4,
  'config:rend.Resolution': 1920,
  'config:rend.EmulateFramebuffer': 'no',
  'config:rend.FixUpscaleBleedingEdge': 'yes',
  'config:rend.AnisotropicFiltering': 16,
  'config:rend.LinearInterpolation': 'yes',
  'config:Dreamcast.Cable': 0,
};

async function file(folder: string, name: string, text = 'DATA'): Promise<string> {
  const target = path.join(folder, name);
  await mkdir(path.dirname(target), { recursive: true });
  await writeFile(target, text);
  return target;
}

describe('buildFlycastConfig', () => {
  it('defaults to the muted 4x Vulkan settings', () => {
    const { settings } = buildFlycastConfig();
    expect(settings).toMatchObject({ ...HD, 'audio:backend': 'null', 'config:aica.Volume': 0, 'config:rend.WideScreen': 'no' });
    expect(settings).toMatchObject({ 'config:Dreamcast.AutoLoadState': 'no', 'config:Dreamcast.AutoSaveState': 'no' });
    expect(Object.keys(settings)).not.toContain('config:LuaFileName');
    expect(Object.keys(settings)).not.toContain('config:rend.VideoRouting');
  });

  it('mutes through config:aica.Volume and never writes audio:aica.Volume, which Flycast ignores', () => {
    for (const audioMuted of [undefined, true, false]) {
      const { settings, ini, args } = buildFlycastConfig({ audioMuted });
      expect(Object.keys(settings)).not.toContain('audio:aica.Volume');
      expect(args.filter((arg) => arg.startsWith('audio:aica.'))).toEqual([]);
      expect(ini.split('[audio]')[1]?.split('[')[0]).not.toContain('aica');
      expect(settings['config:aica.Volume']).toBe(audioMuted === false ? 100 : 0);
      expect(settings['audio:backend']).toBe(audioMuted === false ? 'auto' : 'null');
    }
  });

  it('writes the same settings as emu.cfg sections and as -config arguments', () => {
    const { ini, args } = buildFlycastConfig({ internalHeight: 2160, luaFile: 'run.lua' });
    expect(ini).toContain('[config]\npvr.rend = 4\nrend.Resolution = 2160\n');
    expect(ini).toContain('LuaFileName = run.lua\n');
    expect(ini).toContain('[audio]\nbackend = null\n');
    expect(ini).toContain('[window]\nfullscreen = no\n');
    expect(args.slice(0, 4)).toEqual(['-config', 'config:pvr.rend=4', '-config', 'config:rend.Resolution=2160']);
  });

  it('maps the renderers, the NAOMI board, video routing and savestate slots', () => {
    expect(FLYCAST_RENDERERS).toEqual({ opengl: 0, dx11: 2, vulkan: 4 });
    expect(buildFlycastConfig({ renderer: 'opengl' }).settings['config:pvr.rend']).toBe(0);
    expect(Object.keys(buildFlycastConfig({ platform: 'naomi' }).settings)).not.toContain('config:Dreamcast.Cable');
    expect(buildFlycastConfig({ videoRouting: true, videoRoutingScale: true, videoRoutingVRes: 1080 }).settings).toMatchObject({
      'config:rend.VideoRouting': 'yes',
      'config:rend.VideoRoutingScale': 'yes',
      'config:rend.VideoRoutingVRes': 1080,
    });
    expect(buildFlycastConfig({ loadStateSlot: 2 }).settings).toMatchObject({
      'config:Dreamcast.AutoLoadState': 'yes',
      'config:Dreamcast.AutoSaveState': 'no',
      'config:Dreamcast.SavestateSlot': 2,
    });
    expect(buildFlycastConfig({ emulateFramebuffer: true, internalHeight: 480 }).settings['config:rend.EmulateFramebuffer']).toBe('yes');
  });

  it.each<[string, FlycastConfigOptions]>([
    ['upscaling with framebuffer emulation', { emulateFramebuffer: true }],
    ['an unlisted height', { internalHeight: 1080 as never }],
    ['an unknown renderer', { renderer: 'metal' as never }],
    ['a cable on NAOMI', { platform: 'naomi', cable: 0 }],
    ['two different slots', { loadStateSlot: 1, saveStateSlot: 2 }],
    ['a slot past 99', { saveStateSlot: 100 }],
    ['a script name with a comma', { luaFile: 'a,b.lua' }],
  ])('refuses %s', (_name, options) => {
    expect(() => buildFlycastConfig(options)).toThrow(expect.objectContaining({ code: 'BAD_CONFIG' }));
  });
});

describe('flycastDirs', () => {
  it('follows the folders Flycast itself reads on each system', () => {
    const root = path.resolve('run');
    expect(flycastDirs(root, 'win32')).toEqual({ config: root, data: path.join(root, 'data') });
    expect(flycastDirs(root, 'darwin').data).toBe(path.join(root, '.flycast', 'data'));
    expect(flycastDirs(root, 'linux')).toEqual({ config: path.join(root, '.config', 'flycast'), data: path.join(root, '.local', 'share', 'flycast') });
    expect(flycastStateFile('discs/My Game.gdi')).toBe('My Game.state');
    expect(flycastStateFile('discs/My Game.gdi', 3)).toBe('My Game_3.state');
  });
});

describe('flycastOptions', () => {
  it('copies the program beside its config on Windows and leaves the BIOS source alone', async () => {
    const install = await scratch();
    const executable = await file(install, 'flycast.exe', 'EXE');
    const library = await file(install, 'libextra.dll', 'DLL');
    await file(install, 'bios/dc_boot.bin', 'BOOT');
    await file(install, 'bios/dc_flash.bin', 'FLASH');
    const lua = await file(install, 'scripts/capture.lua', 'return');
    const content = await file(install, 'game.gdi');
    const profileDir = path.join(await scratch(), 'run');

    const plan = await prepareLaunch(
      flycastOptions({ executable, profileDir, content: [content], biosDir: path.join(install, 'bios'), runtimeFiles: [library], luaFile: lua, host: 'win32' }),
    );

    expect(plan.executable).toBe(path.join(profileDir, 'flycast.exe'));
    expect(plan.cwd).toBe(profileDir);
    expect(await readFile(path.join(profileDir, 'libextra.dll'), 'utf8')).toBe('DLL');
    expect(await readFile(path.join(profileDir, 'data', 'dc_boot.bin'), 'utf8')).toBe('BOOT');
    expect(await readFile(path.join(profileDir, 'capture.lua'), 'utf8')).toBe('return');
    expect(await readFile(path.join(profileDir, 'emu.cfg'), 'utf8')).toContain('rend.Resolution = 1920');
    expect(plan.argv).toContain('config:LuaFileName=capture.lua');
    expect(plan.argv).toContain('audio:backend=null');
    expect(plan.argv.at(-1)).toBe(content);
    expect(plan.env.SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS).toBe('0');
    expect(plan.muted).toBe(true);
    await expect(stat(path.join(install, 'bios', 'dc_nvmem.bin'))).rejects.toThrow();
  });

  it('copies every DLL beside the program on Windows unless told not to', async () => {
    const install = await scratch();
    const executable = await file(install, 'flycast.exe', 'EXE');
    await file(install, 'libwinpthread-1.dll', 'PTHREAD');
    await file(install, 'SDL2.DLL', 'SDL');
    await file(install, 'readme.txt', 'TEXT');
    await file(install, 'plugins/nested.dll', 'NESTED');

    const profileDir = path.join(await scratch(), 'run');
    const plan = await prepareLaunch(flycastOptions({ executable, profileDir, host: 'win32' }));
    expect(plan.executable).toBe(path.join(profileDir, 'flycast.exe'));
    expect(await readFile(path.join(profileDir, 'libwinpthread-1.dll'), 'utf8')).toBe('PTHREAD');
    expect(await readFile(path.join(profileDir, 'SDL2.DLL'), 'utf8')).toBe('SDL');
    await expect(stat(path.join(profileDir, 'readme.txt'))).rejects.toThrow();
    await expect(stat(path.join(profileDir, 'nested.dll'))).rejects.toThrow();

    const bare = path.join(await scratch(), 'run');
    await prepareLaunch(flycastOptions({ executable, profileDir: bare, host: 'win32', shouldCopyDlls: false }));
    expect(await readFile(path.join(bare, 'flycast.exe'), 'utf8')).toBe('EXE');
    await expect(stat(path.join(bare, 'libwinpthread-1.dll'))).rejects.toThrow();
  });

  it('keeps an emu.cfg that already sits beside the program', async () => {
    const profileDir = await scratch();
    const executable = await file(profileDir, 'flycast.exe', 'EXE');
    await file(profileDir, 'emu.cfg', 'MINE');
    const plan = await prepareLaunch(flycastOptions({ executable, profileDir, host: 'win32' }));
    expect(plan.executable).toBe(executable);
    expect(await readFile(path.join(profileDir, 'emu.cfg'), 'utf8')).toBe('MINE');
  });

  it('points HOME into the run folder on macOS and Linux and seeds the NAOMI BIOS', async () => {
    const source = await scratch();
    await file(source, 'naomi.zip', 'ZIP');
    const mac = await scratch();
    const macPlan = await prepareLaunch(flycastOptions({ executable: 'flycast', profileDir: mac, platform: 'naomi', biosDir: source, host: 'darwin' }));
    expect(macPlan.env.HOME).toBe(mac);
    expect(await readFile(path.join(mac, '.flycast', 'data', 'naomi.zip'), 'utf8')).toBe('ZIP');
    expect((await stat(path.join(mac, '.flycast', 'emu.cfg'))).isFile()).toBe(true);
    const linux = await scratch();
    const linuxPlan = await prepareLaunch(flycastOptions({ executable: 'flycast', profileDir: linux, host: 'linux' }));
    expect(linuxPlan.env.XDG_DATA_HOME).toBe(path.join(linux, '.local', 'share'));
    expect((await stat(path.join(linux, '.config', 'flycast', 'emu.cfg'))).isFile()).toBe(true);
  });

  it('lets the caller turn sound on and override a setting', async () => {
    const plan = await prepareLaunch(
      flycastOptions({ executable: 'flycast', profileDir: await scratch(), host: 'linux', mute: false, settings: { 'config:rend.ShowFPS': 'yes' } }),
    );
    expect(plan.argv).toContain('audio:backend=auto');
    expect(plan.argv).toContain('config:rend.ShowFPS=yes');
    expect(plan.muted).toBe(false);
  });

  it('starts Flycast through a wrapper with its path and arguments appended', async () => {
    const folder = await scratch();
    const record = path.join(folder, 'record.json');
    const content = await file(folder, 'game.gdi');
    const session = await launchEmulator(
      flycastOptions({
        executable: path.join(folder, 'flycast'),
        profileDir: path.join(folder, 'run'),
        content: [content],
        wrapper: [process.execPath, fakeEmulator],
        env: { FAKE_ARGS_OUT: record },
        host: 'linux',
      }),
    );
    let recorded: { argv: string[] } | undefined;
    for (let attempt = 0; attempt < 250 && recorded === undefined; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 20));
      recorded = await readFile(record, 'utf8').then((text) => JSON.parse(text) as { argv: string[] }).catch(() => undefined);
    }
    await session.stop();
    expect(session.executable).toBe(process.execPath);
    expect(recorded?.argv[0]).toBe(path.join(folder, 'flycast'));
    expect(recorded?.argv).toContain('config:pvr.rend=4');
    expect(recorded?.argv.at(-1)).toBe(content);
  });
});
