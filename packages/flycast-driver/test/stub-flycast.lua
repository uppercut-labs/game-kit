-- Stands in for Flycast's Lua API, for tests. Runs an entry script, then calls its vblank callback.
--   arg[1]        the entry script
--   STUB_LOG      file that receives one line per call into the stubbed API
--   STUB_HEIGHT   height of the PNG that screenshot writes (only the header is real)
--   STUB_PLAIN    "1" for a build with no screenshot or audio capture
--   STUB_VBLANKS  how many vblanks to run at most
local record = assert(io.open(os.getenv("STUB_LOG"), "w"))
local exited = false

local function note(...)
  local parts = { ... }
  for i = 1, select("#", ...) do parts[i] = tostring(parts[i]) end
  record:write(table.concat(parts, " "), "\n")
end

-- The registers of a 640x480 16-bit framebuffer at 0x200000: 320 words a line, 4 lines to keep the dump small.
local memory = {
  [0xA05F8044] = 5,
  [0xA05F8050] = 0x200000,
  [0xA05F805C] = 319 | (3 << 10) | (1 << 20),
  [0x8C000010] = string.unpack("<I4", string.pack("<f", 1.5)),
}

flycast = {
  emulator = {
    exit = function()
      exited = true
      note("exit")
    end,
  },
  input = {
    pressButtons = function(player, mask) note("press", player, mask) end,
    releaseButtons = function(player, mask) note("release", player, mask) end,
    setAxis = function(player, axis, value) note("axis", player, axis, value) end,
    getButtons = function() return 0xFFFFFFFF end,
  },
  memory = {
    read32 = function(address) return memory[address] or (address & 0xFFFF) end,
    readTable32 = function(address, count)
      note("readTable32", address, count)
      local words = {}
      for i = 0, count - 1 do words[address + i * 4] = flycast.memory.read32(address + i * 4) end
      return words
    end,
  },
}

if os.getenv("STUB_PLAIN") ~= "1" then
  local height = tonumber(os.getenv("STUB_HEIGHT") or "1920")
  flycast.emulator.screenshot = function(path)
    local file = io.open(path, "wb")
    if not file then return false, "cannot open " .. path end
    file:write("\137PNG\r\n\26\n", string.pack(">I4", 13), "IHDR", string.pack(">I4I4", height * 4 // 3, height))
    file:close()
    note("screenshot", path)
    return true
  end
  flycast.emulator.startAudioCapture = function(path)
    local file = assert(io.open(path, "wb"))
    file:write("RIFF")
    file:close()
    note("startAudio", path)
    return true
  end
  flycast.emulator.stopAudioCapture = function()
    note("stopAudio")
    return true
  end
end

dofile(arg[1])
for _ = 1, tonumber(os.getenv("STUB_VBLANKS") or "2000") do
  if exited or not flycast_callbacks then break end
  flycast_callbacks.vblank()
end
record:close()
