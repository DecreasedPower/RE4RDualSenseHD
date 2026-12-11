local frame, draw, reset
local hooks, writes, replayed = {}, {}, {}
local now, timestamp = 0, 1000
local menu, paused, selected, fail_write = false, false, false, false
local ready = "abc123 1000\n"
local request, catalog
local weapon = 4000
os.clock = function() return now end
os.time = function() return timestamp end

local function call_object(values)
    return {call = function(_, name) return values[name] end}
end

local pad = {
    get_type_definition = function()
        return {get_full_name = function() return "via.hid.VendorNativeDualSenseDevice" end}
    end,
    get_address = function() return 1 end,
}
local pause = {call = function() return paused end}
local head = {call = function() return weapon end}
local player = call_object({
    ["get_Valid()"] = true, ["get_OperationEnable()"] = true, ["get_HeadUpdater()"] = head,
})
local singletons = {
    ["share.PauseManager"] = pause,
    ["chainsaw.CharacterManager"] = call_object({["getPlayerContextRef()"] = player}),
    ["share.hid.DeviceSystem"] = call_object({
        ["getGamePadDevice(share.hid.User)"] = call_object({["get_NativeDevice()"] = pad}),
    }),
}

sdk = {
    get_tdb_version = function() return 71 end,
    to_ptr = function(value) return value end,
    to_int64 = function(value) return value end,
    to_float = function(value) return value end,
    to_managed_object = function(value) return value end,
    PreHookResult = {SKIP_ORIGINAL = 1},
    get_managed_singleton = function(name) return singletons[name] end,
    find_type_definition = function()
        return {get_method = function(_, signature)
            return {name = signature:match("^[^(]+"), call = function(_, object, index, left, right)
                if signature == "getConnectingDevicesCount()" then return 1 end
                if signature:match("^setMotorPower") then
                    local args = {0, object, index, left, right}
                    assert(not hooks.setMotorPower(args), "replay must pass through the hook")
                    assert(args[4] == left and args[5] == right)
                    replayed[#replayed + 1] = args
                    return
                end
                return pad
            end}
        end}
    end,
    hook = function(method, callback) hooks[method.name] = callback end,
}
re = {
    on_frame = function(fn) frame = fn end,
    on_draw_ui = function(fn) draw = fn end,
    on_script_reset = function(fn) reset = fn end,
}
reframework = {
    get_game_name = function() return "re4" end,
    is_drawing_ui = function() return menu end,
}
fs = {
    read = function(path)
        if path:match("ready%.txt$") then return ready end
        if path:match("weapon%-catalog%.txt$") then return catalog end
        return request
    end,
    write = function(_, text)
        if not fail_write then
            request = text
            writes[#writes + 1] = text:match("([%w-]+)\n$")
        end
    end,
}
imgui = {
    tree_node = function() return true end,
    checkbox = function() return true, selected end,
    text = function() end,
    tree_pop = function() end,
}
log = {info = function() end, warn = function() end, error = error}

dofile("src/reframework/autorun/RE4_DualSenseHD.lua")
local function fire(event_id, mask, side)
    hooks.triggerVibration({0, 42, event_id or 0x186ea4ee, mask or 0xffffffff, side or 0})
end

local function motor(pad_index, power)
    local args = {0, 42, pad_index or 0, power or 1, power or 1}
    if hooks.setMotorPower(args) == sdk.PreHookResult.SKIP_ORIGINAL then return "deferred" end
    assert(args[4] == args[5])
    return args[4]
end

frame()
fire()
assert(motor() == 1 and #writes == 0, "off at startup")
menu, selected = true, true
draw()
frame()
fire()
assert(motor() == 1, "no replacement while menu is open")
menu = false
frame()
fire(0x7e1c63dc)
assert(motor(0, 0.5) == "deferred" and #writes == 0, "observed companion writing before shot")
fire()
assert(writes[1] == "shot" and #replayed == 0, "confirmed pair replaces legacy")
frame()
assert(#replayed == 0, "confirmed pair must not replay legacy")
now = 0.225
fire(0x7e1c63dc)
assert(motor(0, 0.5) == "deferred")
frame()
assert(#replayed == 1 and replayed[1][4] == 0.5 and #writes == 1, "unpaired legacy is restored")

weapon = 4100
frame()
fire(0x7e1c63dc)
assert(motor() == 1, "the companion is not intercepted on other weapons")
weapon = 4000
frame()
fire()
assert(#writes == 1 and motor(1) == 1 and motor(0, 0) == 0)
assert(#writes == 1, "require a nonzero write for the active pad")
assert(motor() == 0 and writes[2] == "shot")
assert(motor() == 0 and #writes == 2, "mute remaining writes without repeating HD")
now = 0.451
assert(motor() == 1, "preserve rumble outside the replacement window")
paused = true
frame()
assert(writes[3] == "stop")
fire()
assert(motor() == 1)
paused, fail_write = false, true
frame()
fire(0x7e1c63dc)
assert(motor(0, 0.5) == "deferred")
fire()
frame()
assert(#replayed == 2 and #writes == 3, "replay legacy if a paired HD request fails")
fail_write, now, timestamp = false, 1, 1003
frame()
fire()
assert(motor() == 1 and writes[4] == "stop" and #writes == 4, "expire stale helper token")

ready, now = "abc123 1003\n", 1.25
frame()
fire(0x74392ac0)
assert(#writes == 4, "old helper does not advertise reload resources")
ready, now = "abc123 1003 reload\n", 1.50
frame()
fire(0x74392ac0, 1)
fire(0xf490cf0f, nil, 1)
weapon = 4100
frame()
fire(0x80ab7a8c)
assert(#writes == 4, "reload must target the active pad and SG-09 R")
weapon = 4000
frame()
fire(0x74392ac0)
fire(0xf490cf0f)
fire(0x80ab7a8c)
assert(writes[5] == "reload-pull" and writes[6] == "reload-set" and writes[7] == "reload-slide")
assert(motor(0, 0.35) == 0.35, "reload events must not mute standalone motor writes")

ready, now, weapon = "abcd12 1003 arsenal\n", 1.75, 4100
catalog = "wp4100-d3e177d7\nwp4100-5aef0e75\nwp4400-e1f2efb1\n"
frame()
local previous_writes = #writes
fire(0xe1f2efb1)
fire(0xd3e177d7, 1)
assert(#writes == previous_writes, "only catalog entries for the active weapon and route are sent")
fire(0xd3e177d7)
fire(0x5aef0e75)
assert(request:match("wp4100%-d3e177d7\n.*wp4100%-5aef0e75\n$"), "the mailbox retains consecutive events")
for _ = 1, 33 do fire(0xd3e177d7) end
local _, lines = request:gsub("\n", "\n")
assert(lines == 32, "the request snapshot is bounded")
ready, now = "abcd13 1003 arsenal\n", 2
frame()
fire(0xd3e177d7)
assert(request:match("^abcd13 [^\n]+\n$"), "new helper token discards the old request history")

weapon = 4400
frame()
fire(0xe1f2efb1)
assert(motor(0, 0.5) == 0.5, "a rifle motor write alone is not a match")
fire(0x7e1c63dc)
assert(motor(1, 0.5) == 0.5 and motor(0, 0.5) == 0, "confirmed rifle pulse on active pad")
assert(motor(0, 0.5) == 0.5, "only the first paired rifle write is replaced")
fire(0xe1f2efb1)
fire(0x7e1c63dc)
assert(motor(0, 0.05) == 0.05 and motor(0, 0.5) == 0.5, "unrelated write invalidates the rifle pair")
fire(0xe1f2efb1)
fire(0x7e1c63dc)
now = 2.013
assert(motor(0, 0.5) == 0.5, "expired rifle pair")
fail_write = true
fire(0xe1f2efb1)
fire(0x7e1c63dc)
assert(motor(0, 0.5) == 0.5, "failed HD request keeps the stock rifle pulse")
fail_write = false

ready, now, weapon = "abcd14 1003 arsenal\n", 2.25, 5000
catalog = "event-b7aad47e\r\nevent-beca542d\r\nevent-7e1c63dc\r\njunk-event-aaaaaaaa\r\n"
frame()
previous_writes = #writes
fire(0xb7aad47e, 1)
fire(0xb7aad47e, nil, 1)
fire(0xaaaaaaaa)
fire(0x7e1c63dc)
assert(#writes == previous_writes, "reject unverified routes, malformed entries and shot companions")
fire(0xb7aad47e)
assert(writes[previous_writes + 1] == "event-b7aad47e", "parry is routed by event ID")
assert(motor(0, 0.35) == 0.35, "common effects leave standalone motor writes intact")
weapon = 4100
frame()
fire(0xbeca542d)
assert(writes[previous_writes + 2] == "event-beca542d", "the equipped firearm does not gate knife events")
ready, now = nil, 2.50
frame()
previous_writes = #writes
fire(0xb7aad47e)
assert(#writes == previous_writes, "missing helper heartbeat disables common events")
reset()
print("PASS: weapon pairing, common event routing, and bounded burst dispatch")
