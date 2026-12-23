// A stand-in for the Flycast program, for tests. It is started as `node fake-flycast.mjs <flycast path> <args>`, finds
// the Lua script the way Flycast does (LuaFileName, in the config folder of this system) and runs it with real Lua
// against the stubbed API.
//   FAKE_LUA     the Lua interpreter
//   FAKE_HANG=1  stay alive after the script ends, as a Flycast that hangs on exit does
//   FAKE_CRASH=1 exit with code 9 without running the script
import { spawnSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const [program, ...args] = process.argv.slice(2);
if (process.env.FAKE_CRASH === '1') {
  console.error('renderer lost');
  process.exit(9);
}
const setting = (key) => args.find((arg) => arg.startsWith(`${key}=`))?.slice(key.length + 1);
const config =
  process.platform === 'win32'
    ? path.dirname(program)
    : process.platform === 'darwin'
      ? path.join(process.env.HOME, '.flycast')
      : path.join(process.env.XDG_CONFIG_HOME, 'flycast');
const stub = path.join(path.dirname(fileURLToPath(import.meta.url)), 'stub-flycast.lua');
const result = spawnSync(process.env.FAKE_LUA, [stub, path.join(config, setting('config:LuaFileName'))], { stdio: 'inherit' });
if (process.env.FAKE_HANG === '1') setInterval(() => {}, 1000);
else process.exit(result.status ?? 1);
