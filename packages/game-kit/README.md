# @uppercut-labs/game-kit

Every game-kit module for game development in one package. Each module is its own import, so you load only what you use.

```sh
npm install @uppercut-labs/game-kit
```

```ts
import * as fgcData from '@uppercut-labs/game-kit/fgc-data';
```

Install the library in the last column only for the modules you use that need one. Each link opens the module's own documentation. It shows the module's separate npm name; from this package, import it as in the table.

<!-- modules: written by tools/build-kit.mjs -->
| Import | What it does | Also install |
| --- | --- | --- |
| [`@uppercut-labs/game-kit/cappy-adapter`](https://github.com/uppercut-labs/game-kit/tree/main/packages/cappy-adapter#readme) | A typed client for Cappy's game adapter protocol v1: handshake, scenario registry, scenario, recording and replay operations, heartbeat and error codes, plus a child-process runner with an output ring and a clean shutdown. |  |
| [`@uppercut-labs/game-kit/emulator-session`](https://github.com/uppercut-labs/game-kit/tree/main/packages/emulator-session#readme) | Runs an emulator for a headless capture: an isolated profile with settings overrides, muted and allowed to run in the background, output read through a bounded line reader with noise filters, window captures at given seconds past boot latency, and a stop that signals only the launched process. Per-emulator launch profiles are data, with Dolphin (DTM movie playback) and xemu helpers. |  |
| [`@uppercut-labs/game-kit/fgc-data`](https://github.com/uppercut-labs/game-kit/tree/main/packages/fgc-data#readme) | Fighting-game rosters, gameplay summaries, a catalog of games with team-selection schemas, and the builder helpers that assemble them, as typed data with no dependencies. |  |
<!-- end of modules -->

## License

MIT
