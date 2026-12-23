-- The Lua half of flycast-driver: a vblank loop, pad input, memory dumps and captures for Flycast.
-- A run ends with done.flag (the script finished) or err.flag (anything else) in the run's output folder.
--
-- Flycast has no screenshot or audio capture in its own Lua API. screenshot, movieFrame and startAudio need a build
-- that adds flycast.emulator.screenshot(path) and startAudioCapture(path) / stopAudioCapture(), each returning true,
-- or false and a message. Everything else runs on a stock build.

local Driver = {}

-- Dreamcast pad bits, as pressButtons takes them. INSERT_COIN is a NAOMI cabinet's coin slot.
Driver.BTN = {
  C = 1, B = 2, A = 4, START = 8,
  UP = 16, DOWN = 32, LEFT = 64, RIGHT = 128,
  Z = 256, Y = 512, X = 1024, D = 2048,
  INSERT_COIN = 131072,
}

-- Analog axes, as setAxis takes them. Sticks run from -32768 to 32767, triggers from 0 to 65535.
Driver.AXIS = { LX = 1, LY = 2, RX = 3, RY = 4, LT = 5, RT = 6 }

local CHUNK_WORDS = 0x4000
local PNG_SIGNATURE = "\137PNG\r\n\26\n"
local PVR_REGS = 0xA05F8000
-- Video RAM through the 32-bit path, which is where the display reads the framebuffer.
local VRAM_32 = 0xA5000000

local function png_height(path)
  local file = io.open(path, "rb")
  if not file then return nil end
  local head = file:read(24)
  file:close()
  if not head or #head < 24 or head:sub(1, 8) ~= PNG_SIGNATURE then return nil end
  return (string.unpack(">I4", head, 21))
end

local function json_string(value)
  local escaped = tostring(value):gsub('[%c\\"]', function(c)
    if c == '"' then return '\\"' end
    if c == "\\" then return "\\\\" end
    return string.format("\\u%04x", c:byte())
  end)
  return '"' .. escaped .. '"'
end

-- JSON for an event's payload: nil, booleans, finite numbers, strings, arrays (1..n) and tables with string keys.
local function json_value(value, depth)
  depth = depth or 0
  assert(depth < 32, "an event payload nests too deeply")
  local kind = type(value)
  if value == nil then return "null" end
  if kind == "boolean" then return tostring(value) end
  if kind == "number" then
    assert(value == value and value ~= math.huge and value ~= -math.huge, "an event payload number must be finite")
    if math.type(value) == "integer" then return string.format("%d", value) end
    return string.format("%.17g", value)
  end
  if kind == "string" then return json_string(value) end
  assert(kind == "table", "an event payload cannot hold a " .. kind)
  local count = 0
  for _ in pairs(value) do count = count + 1 end
  if count == #value then
    local parts = {}
    for i = 1, #value do parts[i] = json_value(value[i], depth + 1) end
    return "[" .. table.concat(parts, ",") .. "]"
  end
  local keys = {}
  for key in pairs(value) do
    assert(type(key) == "string", "an event payload table mixes keys that are not strings")
    keys[#keys + 1] = key
  end
  table.sort(keys)
  local parts = {}
  for i, key in ipairs(keys) do parts[i] = json_string(key) .. ":" .. json_value(value[key], depth + 1) end
  return "{" .. table.concat(parts, ",") .. "}"
end

local function pack_words(words)
  local parts = {}
  for first = 1, #words, 1024 do
    local last = math.min(first + 1023, #words)
    parts[#parts + 1] = string.pack("<" .. string.rep("I4", last - first + 1), table.unpack(words, first, last))
  end
  return table.concat(parts)
end

-- job: out_dir, min_height, max_vblanks, and for a movie movie_dir, frame_rate and vblank_hz.
function Driver.new(job)
  local out_dir = assert(job.out_dir, "out_dir required")
  -- A flag left by an earlier run into the same folder would read as this run's result.
  os.remove(out_dir .. "/done.flag")
  os.remove(out_dir .. "/err.flag")

  local self = {
    BTN = Driver.BTN,
    AXIS = Driver.AXIS,
    job = job,
    out_dir = out_dir,
    frame = 0,
    shots = 0,
    events = 0,
    movie_frames = 0,
    movie_written_on = nil,
    movie_calls = 0,
    movie_audio = false,
    failed = false,
    finished = false,
    attached = false,
    buttons = 0,
    release_buttons_at = nil,
    release_triggers_at = nil,
    logf = assert(io.open(out_dir .. "/driver.log", "w")),
    manifestf = assert(io.open(out_dir .. "/frames.jsonl", "w")),
    eventsf = assert(io.open(out_dir .. "/events.jsonl", "w")),
  }

  local function out_path(name)
    return out_dir .. "/" .. name
  end

  function self:log(message)
    if self.logf then
      self.logf:write(string.format("[%06d] %s\n", self.frame, tostring(message)))
      self.logf:flush()
    end
  end

  local function write_flag(name, body)
    local path = out_path(name)
    local file = io.open(path .. ".tmp", "w")
    if file then
      file:write(body)
      file:close()
      os.remove(path)
      os.rename(path .. ".tmp", path)
    end
  end

  -- Input.

  function self:setAxis(axis, value)
    flycast.input.setAxis(1, axis, value)
  end

  -- Pressure from 0 (released) to 255 (full), which is what the game reads. setAxis takes 16 bits and the game gets
  -- the high byte, so writing a stick's full scale (32767) to a trigger is only half a pull (127).
  function self:setTrigger(axis, pressure)
    assert(axis == Driver.AXIS.LT or axis == Driver.AXIS.RT, "setTrigger takes AXIS.LT or AXIS.RT")
    assert(pressure >= 0 and pressure <= 255, "trigger pressure is 0 to 255")
    self:setAxis(axis, math.floor(pressure) * 257)
  end

  function self:setStick(x, y)
    self:setAxis(Driver.AXIS.LX, x)
    self:setAxis(Driver.AXIS.LY, y)
  end

  function self:setButtons(mask)
    if mask ~= self.buttons then
      if self.buttons ~= 0 then flycast.input.releaseButtons(1, self.buttons) end
      if mask ~= 0 then flycast.input.pressButtons(1, mask) end
      self.buttons = mask
    end
  end

  -- Holds buttons for `hold` vblanks. With triggers ({ lt = 255, rt = 255 }), they go down on the same vblank and come
  -- up two vblanks after the buttons, so a game reads the chord.
  function self:press(mask, hold, triggers)
    hold = hold or 4
    if triggers then
      self:setTrigger(Driver.AXIS.LT, triggers.lt or 0)
      self:setTrigger(Driver.AXIS.RT, triggers.rt or 0)
      self.release_triggers_at = self.frame + hold + 2
    end
    self:setButtons(mask)
    self.release_buttons_at = self.frame + hold
  end

  function self:clearInput()
    self.release_buttons_at = nil
    self.release_triggers_at = nil
    self:setButtons(0)
    for _, axis in pairs(Driver.AXIS) do self:setAxis(axis, 0) end
  end

  -- Memory.

  function self:read32(address)
    return flycast.memory.read32(address)
  end

  function self:readFloat(address)
    return (string.unpack("<f", string.pack("<I4", self:read32(address))))
  end

  -- readTable32 builds a table keyed by address, so large reads go in chunks to bound its size.
  local function each_chunk(address, count, use)
    for done = 0, count - 1, CHUNK_WORDS do
      local size = math.min(CHUNK_WORDS, count - done)
      local base = address + done * 4
      local by_address = flycast.memory.readTable32(base, size)
      local words = {}
      for i = 1, size do words[i] = by_address[base + (i - 1) * 4] end
      use(words)
    end
  end

  -- `count` 32-bit words from `address`, as an array.
  function self:readWords(address, count)
    local words = {}
    each_chunk(address, count, function(chunk)
      table.move(chunk, 1, #chunk, #words + 1, words)
    end)
    return words
  end

  -- Writes `length` bytes from `address` (a multiple of 4) to a file in the output folder.
  function self:dumpMemory(name, address, length)
    assert(length % 4 == 0, "dumpMemory reads whole 32-bit words")
    local file = assert(io.open(out_path(name), "wb"))
    each_chunk(address, length // 4, function(chunk)
      file:write(pack_words(chunk))
    end)
    file:close()
    self:log(string.format("DUMP %s address=0x%08x length=%d", name, address, length))
    return out_path(name)
  end

  -- The displayed framebuffer as it lies in video RAM, raw, with the registers that describe it in framebuffers.jsonl.
  -- It only holds the rendered picture when the run uses emulateFramebuffer, so it is never used in place of
  -- screenshot. Interlaced modes: this is the first field.
  function self:dumpFramebuffer(name)
    local ctrl = self:read32(PVR_REGS + 0x44)
    local sof1 = self:read32(PVR_REGS + 0x50)
    local size = self:read32(PVR_REGS + 0x5C)
    local words_per_line = (size & 0x3FF) + 1
    local lines = ((size >> 10) & 0x3FF) + 1
    local stride_words = words_per_line + ((size >> 20) & 0x3FF) - 1
    self:dumpMemory(name, VRAM_32 + sof1, stride_words * lines * 4)
    local index = assert(io.open(out_path("framebuffers.jsonl"), "a"))
    index:write(string.format(
      '{"file":%s,"frame":%d,"fb_r_ctrl":%d,"fb_r_size":%d,"fb_r_sof1":%d,"words_per_line":%d,"lines":%d,"stride_words":%d}\n',
      json_string(name), self.frame, ctrl, size, sof1, words_per_line, lines, stride_words))
    index:close()
    return out_path(name)
  end

  -- The addresses of `names` (an array) in a GNU ld map file, as a table from name to address. A decomp or homebrew
  -- build moves its symbols on every rebuild, so read them from the build's own map. Fails on a name the map lacks or
  -- lists at two different addresses. Names are as the linker writes them, so a C symbol usually starts with "_".
  function self:symbols(map_path, names)
    assert(type(names) == "table" and #names > 0, "symbols takes a list of names")
    local wanted = {}
    for _, name in ipairs(names) do
      assert(type(name) == "string" and name ~= "", "a symbol name is a string")
      wanted[name] = true
    end
    local file, open_err = io.open(map_path, "r")
    if not file then error("cannot open the map file: " .. tostring(open_err), 2) end
    local found = {}
    for line in file:lines() do
      -- A symbol line is an address and a name, with nothing after it: "                0x8c010000                _main".
      local hex, name = line:match("^%s+0x(%x+)%s+([%w_%.%$]+)%s*$")
      if name and wanted[name] then
        local address = tonumber(hex, 16)
        if found[name] and found[name] ~= address then
          file:close()
          error(string.format("%s lists %s at 0x%08x and 0x%08x", map_path, name, found[name], address), 2)
        end
        found[name] = address
      end
    end
    file:close()
    for _, name in ipairs(names) do
      if not found[name] then error(string.format("%s has no symbol %s", map_path, name), 2) end
    end
    for _, name in ipairs(names) do self:log(string.format("SYMBOL %s=0x%08x", name, found[name])) end
    return found
  end

  -- Captures.

  local function capture(path)
    if type(flycast.emulator.screenshot) ~= "function" then
      error("flycast.emulator.screenshot is missing: this Flycast build cannot capture from Lua")
    end
    local ok, message = flycast.emulator.screenshot(path)
    if not ok then
      error(string.format("screenshot failed for %s: %s", path, tostring(message)))
    end
    local height = png_height(path)
    if not height then
      error("screenshot is missing or not a PNG: " .. path)
    end
    if height < (job.min_height or 0) then
      error(string.format("screenshot %s is %d pixels high, expected at least %d (check rend.Resolution and pvr.rend)",
        path, height, job.min_height))
    end
  end

  -- A still, in the output folder, listed in frames.jsonl under `tag`.
  function self:screenshot(name, tag)
    local path = out_path(name)
    capture(path)
    self.shots = self.shots + 1
    self.manifestf:write(string.format('{"seq":%d,"frame":%d,"file":%s,"tag":%s}\n',
      self.shots, self.frame, json_string(name), json_string(tag or name)))
    self.manifestf:flush()
    self:log(string.format("SHOT %s", name))
    return path
  end

  -- Call on every vblank of the recorded section. Writes frame%08d.png into the movie folder at the movie's frame rate
  -- and returns its number, or nil on a vblank that falls between two movie frames.
  function self:movieFrame()
    assert(job.movie_dir, "this run has no movie folder")
    local call = self.movie_calls
    self.movie_calls = call + 1
    if math.floor(call * job.frame_rate / job.vblank_hz) < self.movie_frames then return nil end
    capture(string.format("%s/frame%08d.png", job.movie_dir, self.movie_frames))
    self.movie_frames = self.movie_frames + 1
    self.movie_written_on = self.frame
    return self.movie_frames - 1
  end

  -- Marks something that happened on this vblank, listed in events.jsonl and in the result's events. In a movie it is
  -- placed on the first movie frame that shows this vblank: the one movieFrame wrote on it, or else the next one. A
  -- Cappy render fails when that frame is never written, so mark events before the last movieFrame call.
  -- `payload` is optional and becomes JSON.
  function self:event(name, payload)
    assert(type(name) == "string" and name ~= "", "an event needs a name")
    local movie = ""
    if job.movie_dir then
      local frame = self.movie_written_on == self.frame and self.movie_frames - 1 or self.movie_frames
      movie = string.format(',"movieFrame":%d', frame)
    end
    local body = payload == nil and "" or (',"payload":' .. json_value(payload))
    self.events = self.events + 1
    self.eventsf:write(string.format('{"name":%s,"vblank":%d%s%s}\n', json_string(name), self.frame, movie, body))
    self.eventsf:flush()
    self:log("EVENT " .. name)
  end

  -- Records the console's audio as a WAV. With no name it is the movie's frame.wav. Audio runs on in console time, so
  -- keep calling movieFrame on every vblank until stopAudio.
  function self:startAudio(name)
    if type(flycast.emulator.startAudioCapture) ~= "function" then
      error("flycast.emulator.startAudioCapture is missing: this Flycast build cannot capture audio from Lua")
    end
    local path = name and out_path(name) or (assert(job.movie_dir, "startAudio needs a name without a movie folder") .. "/frame.wav")
    local ok, message = flycast.emulator.startAudioCapture(path)
    if not ok then
      error(string.format("audio capture failed for %s: %s", path, tostring(message)))
    end
    if not name then self.movie_audio = true end
    self.recording = true
    self:log("AUDIO_START " .. path)
    return path
  end

  function self:stopAudio()
    if self.recording then
      self.recording = false
      flycast.emulator.stopAudioCapture()
      self:log("AUDIO_STOP")
    end
  end

  -- The end of a run.

  local function close_files()
    if self.manifestf then self.manifestf:close(); self.manifestf = nil end
    if self.eventsf then self.eventsf:close(); self.eventsf = nil end
    if self.logf then self.logf:close(); self.logf = nil end
  end

  -- Ends the run as a failure: err.flag, no done.flag. The caller must return.
  function self:fail(reason)
    if self.finished or self.failed then return end
    self.failed = true
    self:log("FAIL " .. tostring(reason))
    write_flag("err.flag", tostring(reason))
    -- Cleanup is best effort: the failure may have come from these same APIs.
    local ok, message = pcall(function()
      self:stopAudio()
      self:clearInput()
    end)
    if not ok then self:log("CLEANUP_FAIL " .. tostring(message)) end
    close_files()
    flycast.emulator.exit()
  end

  -- Ends the run as a success. The caller must return.
  function self:finish(summary)
    if self.finished or self.failed then return end
    self:stopAudio()
    self:clearInput()
    self.finished = true
    self:log("DONE " .. tostring(summary or ""))
    close_files()
    write_flag("done.flag", string.format('{"vblanks":%d,"shots":%d,"events":%d,"movieFrames":%d,"movieAudio":%s}',
      self.frame, self.shots, self.events, self.movie_frames, tostring(self.movie_audio)))
    flycast.emulator.exit()
  end

  -- Calls tick(driver) on every vblank until it calls finish or fail. An error in tick fails the run.
  function self:attach(tick)
    self.attached = true
    flycast_callbacks = {
      vblank = function()
        if self.failed or self.finished then return end
        self.frame = self.frame + 1
        local ok, message = xpcall(function()
          if self.release_buttons_at and self.frame >= self.release_buttons_at then
            self:setButtons(0)
            self.release_buttons_at = nil
          end
          if self.release_triggers_at and self.frame >= self.release_triggers_at then
            self:setTrigger(Driver.AXIS.LT, 0)
            self:setTrigger(Driver.AXIS.RT, 0)
            self.release_triggers_at = nil
          end
          if job.max_vblanks and self.frame > job.max_vblanks then
            error(string.format("the script did not finish within %d vblanks", job.max_vblanks), 0)
          end
          tick(self)
        end, debug.traceback)
        if not ok then self:fail(message) end
      end,
    }
  end

  return self
end

return Driver
