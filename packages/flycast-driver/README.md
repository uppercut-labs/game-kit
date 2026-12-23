# @uppercut-labs/flycast-driver

Drives [Flycast](https://github.com/flyinghead/flycast) from a Lua script for Dreamcast and NAOMI captures. The Lua half runs your script once a vblank with pad input, memory reads and captures. The Node half starts Flycast muted in a folder of its own, waits for the script's `done.flag` or `err.flag`, stops the process tree it started, and can act as a frame-exact renderer for [Cappy](https://github.com/uppercut-labs/cappy). No game logic lives here: your script and your adapter hold it.

```sh
npm install @uppercut-labs/flycast-driver
```

It needs Node 22 or later and a Flycast you supply. No emulator, BIOS or game is bundled.

## What the Flycast build needs

Stock Flycast's Lua API has no screenshot or audio capture. Pad input, memory dumps and framebuffer dumps run on a stock build. `screenshot`, `movieFrame` and `startAudio` need a build that adds these to `flycast.emulator`:

| Function | Contract |
| --- | --- |
| `screenshot(path)` | Writes the rendered frame, at the internal resolution, as a PNG. Returns true, or false and a message |
| `startAudioCapture(path)` | Starts writing the console's audio to a WAV. Returns true, or false and a message |
| `stopAudioCapture()` | Closes the WAV |

Without them the run fails with a message that says which one is missing.

## Which `flycast.*` calls a vblank script can make

The vblank callback runs on the emulation thread. A call that stops or restarts emulation from there waits on the thread it is running on, so Flycast hangs. "Capture build" below means a build with the three functions above that also hands exit and savestates to the main thread between frames.

| Call | Stock build | Capture build |
| --- | --- | --- |
| `memory.read*`, `memory.readTable*`, `memory.write*` | Safe | Safe |
| `input.*` | Safe | Safe |
| `state.*` | Safe | Safe |
| `emulator.exit()` | Can hang on the way out. `finish` and `fail` call it, and `runFlycastScript` stops Flycast after `exitGraceMs`, with `exitForced` true in the result | Safe: the main loop stops, then joins the emulation thread |
| `emulator.saveState(slot)`, `emulator.loadState(slot)` | Unsafe: they stop emulation from inside the callback | Safe: queued and run between frames. `emulator.statePending()` is true until they have run. Either one ends a running audio capture |
| `emulator.screenshot`, `emulator.startAudioCapture`, `emulator.stopAudioCapture` | Missing | Safe |
| `emulator.pause()`, `emulator.stopGame()`, `emulator.startGame()` | Unsafe | Unsafe: still not handed to the main thread |

`config.*`, `ui.*` and `emulator.displayNotification` are not covered here.

## A scripted run

```ts
import { readFlycastEnv, runFlycastScript } from '@uppercut-labs/flycast-driver';

const env = readFlycastEnv(); // FLYCAST_BIN, FLYCAST_CONTENT, FLYCAST_WORK_DIR, FLYCAST_BIOS_DIR
const result = await runFlycastScript({
  flycast: { executable: env.executable, content: [env.content], biosDir: env.biosDir, internalHeight: 1920 },
  script: 'scripts/title.lua',
  runDir: `${env.workDir}/title`,
  params: { wait: 600 },
});
console.log(result.shots.map((shot) => shot.file));
```

```lua
-- scripts/title.lua
local driver, params = ...
driver:attach(function(d)
  if d.frame == params.wait then d:press(d.BTN.START, 4) end  -- held for 4 vblanks
  if d.frame == params.wait + 120 then
    d:screenshot("menu.png", "menu")
    d:finish()
  end
end)
```

`flycast` takes every option of `flycastOptions` from [`@uppercut-labs/emulator-session`](../emulator-session): renderer, upscaling, cable, BIOS folder, savestate slots, a wrapper command and raw settings. The defaults are Vulkan at 1920 lines, no framebuffer emulation, 16x anisotropic filtering and no sound.

`runDir/profile/` is Flycast's folder for the run and `runDir/out/` holds the script's output: `done.flag` or `err.flag`, `driver.log`, `frames.jsonl`, `events.jsonl` and whatever the script wrote. `done.flag` means the script called `finish`. A script error, a failed or short screenshot, or passing `maxVblanks` (36000) writes `err.flag`, and the run throws. Every screenshot is checked again after Flycast closes. Flycast gets `exitGraceMs` (15 seconds) to close by itself after the script ends, then it is stopped and `exitForced` is true.

## The driver in Lua

| Call | What it does |
| --- | --- |
| `attach(tick)` | Calls `tick(driver)` every vblank. `driver.frame` counts them from 1 |
| `press(mask, hold, triggers)` | Holds pad buttons for `hold` vblanks; `triggers` is `{ lt = 255, rt = 255 }` |
| `setButtons(mask)`, `setStick(x, y)`, `setTrigger(axis, pressure)`, `setAxis(axis, value)`, `clearInput()` | Direct pad control. Button bits are in `driver.BTN`, axes in `driver.AXIS` |
| `read32(address)`, `readFloat(address)`, `readWords(address, count)` | Guest memory. Large reads go through `readTable32` in 16K-word chunks |
| `symbols(mapPath, names)` | The addresses of a list of names in a GNU ld map file, as a table from name to address, for a decomp or homebrew build whose symbols move on every rebuild. Fails on a name the map lacks or lists at two different addresses. Use the linker's spelling, usually with a leading `_` for C |
| `dumpMemory(name, address, length)` | Writes a memory range, a multiple of 4 bytes, to a file |
| `dumpFramebuffer(name)` | Writes the displayed framebuffer from video RAM, raw, with its registers in `framebuffers.jsonl`. Needs `emulateFramebuffer` |
| `screenshot(name, tag)` | A still in the output folder, listed in the result's `shots` |
| `event(name, payload)` | Marks something that happened on this vblank. It is listed in `events.jsonl` and the result's `events`, and in a movie it becomes a Cappy event. `payload` is optional and must fit in JSON |
| `movieFrame()`, `startAudio(name)`, `stopAudio()` | See below |
| `finish(summary)`, `fail(reason)`, `log(message)` | End the run, or write to `driver.log` |

The full list of `flycast.*` functions stays available to your script.

A trigger's pressure is 0 to 255, as the game reads it. `setAxis` takes 0 to 65535 for a trigger and the game gets the high byte, so a script that writes a stick's full scale (32767) to a trigger pulls it only to 127. `setTrigger` handles the scale.

Lua's file functions on Windows take paths in the system code page, so keep the run folder's path to characters it has.

## Frame-exact movies for Cappy

`createFlycastRenderer` is [`createOfflineRenderer`](../cappy-adapter) with Flycast behind it. Your `job` function turns a scenario into a script, Flycast settings and parameters.

```ts
import { runAdapter } from '@uppercut-labs/cappy-adapter';
import { createFlycastRenderer, readFlycastEnv } from '@uppercut-labs/flycast-driver';

const env = readFlycastEnv();
const renderer = createFlycastRenderer({
  scenarios: [{ id: 'attract', name: 'Attract loop' }],
  workDir: env.workDir,
  job: ({ scenario }) => ({
    flycast: { executable: env.executable, content: [env.content], biosDir: env.biosDir },
    script: `scripts/${scenario.scenario.id}.lua`,
  }),
});
process.exit(await runAdapter({ adapter: { name: 'my-game', version: '1.0.0' }, game: { id: 'my-game' }, ...renderer }));
```

In the script, call `movieFrame()` on every vblank of the section to record. It writes `frame00000000.png` onward into Cappy's movie folder at Cappy's frame rate, taking one vblank in two at 30 fps and alternating two and three at 24 fps. Frame rates above the vblank rate are refused. `startAudio()` with no name writes the movie's `frame.wav`; audio runs on in console time, so keep calling `movieFrame` until `stopAudio`. Set `vblankHz: 50` in the job for a PAL game.

The movie counts one vblank as 1/60 of a second, but the console's clock is a little slower, and `frame.wav` is written in console time. In Flycast a VGA frame is 6355 x 525 CPU cycles and an audio sample 4535, so the WAV gets 735.69 samples (16.68 ms at 44.1 kHz) for each 16.67 ms movie frame, and the sound runs about 56 ms a minute longer than the picture. A 60-second movie at 60 fps on a VGA run measured 60.040 s of WAV (3599 frames' worth: starting and stopping the capture inside the vblank callback loses about one frame). Cappy trims the audio to the frames, so in its master the sound falls behind the picture at that rate, which matters for movies longer than a minute or so. Frame rates that do not divide the vblank rate are refused, so `vblankHz: 59.94` with 60 fps is not accepted.

`driver:event(name, payload)` during a movie is sent to Cappy as an adapter event, timed by the first movie frame that shows its vblank: the frame `movieFrame()` wrote on that vblank, or else the next one. Cappy fails a render with an event on a frame that was never written, so mark events before the last `movieFrame()` call.

## Working on it

From the repository root:

```sh
npm install
npm run check
```

The tests need no Flycast, display or game. They run the Lua driver under a real Lua 5.3 or later against a stubbed `flycast` table, behind a Node stand-in for the program. Set `LUA` to the interpreter if it is not on `PATH`; without one, those tests are skipped.

## License

MIT
