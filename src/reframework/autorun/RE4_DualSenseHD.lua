-- Original HD effects (Steam 22377325).
local prefix = "[RE4-DualSense/HD] "
if reframework:get_game_name() ~= "re4" or sdk.get_tdb_version() ~= 71 then
    log.warn(prefix .. "inactive: unsupported game or TDB")
    return
end

local function method(type_name, signature)
    local definition = assert(sdk.find_type_definition(type_name), type_name)
    local result = assert(definition:get_method(signature), signature)
    return result
end

local folder = "re4-dualsense-hd/"
local instance = tostring({}):match("%x+$")
local serial = 0
local armed, eligible = false, false
local token, reload_ready, arsenal_ready
local catalog, requests = {}, {}
local mute_until, muted_writes = 0, 0
local shot_manager, queued
local weapon_id, companion, deferred
local rifle_pair
local replaying = false
local shot_id, companion_id = 0x186ea4ee, 0x7e1c63dc
local rifle_command = "wp4400-e1f2efb1"
local reload_commands = {
    [0x74392ac0] = "reload-pull",
    [0xf490cf0f] = "reload-set",
    [0x80ab7a8c] = "reload-slide",
}
local pair_window = 0.012 -- Observed within a single frame on the tested weapons.
local next_heartbeat = 0
local trace_budget = 160
local manager_type = "soundlib.SoundVibrationManager"
local trigger = method(manager_type,
    "triggerVibration(System.UInt32, System.UInt32, soundlib.SoundVibrationManager.SideType, System.Single, System.Single)")
local set_motors = method(manager_type, "setMotorPower(System.Int32, System.Single, System.Single)")
local count = method("via.hid.GamePad", "getConnectingDevicesCount()")
local pad_at = method("via.hid.GamePad", "getConnectingDevices(System.UInt32)")
local zero = sdk.to_ptr(0)

local function trace(format, ...)
    if trace_budget == 0 then return end
    trace_budget = trace_budget - 1
    log.info(prefix .. string.format("trace t=%.3f ", os.clock()) .. string.format(format, ...))
end

local function send(command)
    if not token then return false end
    serial = serial + 1
    local request = string.format("%s %s-%d %s\n", token, instance, serial, command)
    local message = request
    if arsenal_ready then
        -- Retain rapid consecutive events until the helper polls the snapshot.
        local first = math.max(1, #requests - 30)
        message = table.concat(requests, "", first) .. request
    end
    fs.write(folder .. "request.txt", message)
    if fs.read(folder .. "request.txt") ~= message then return false end
    if arsenal_ready then
        if #requests == 32 then table.remove(requests, 1) end
        requests[#requests + 1] = request
    end
    return true
end

local function queue_effect(command)
    local ok, sent = pcall(send, command)
    if not ok or not sent then
        log.warn(prefix .. "HD request could not be written; legacy output kept")
        return false
    end
    local bank_entry = command:match("^wp") or command:match("^event%-")
    log.info(prefix .. (bank_entry and command or "wp4000 " .. command) .. " queued")
    return true
end

local function replay_legacy()
    local write = deferred
    deferred, companion = nil, nil
    if not write then return end
    replaying = true
    local ok, err = pcall(set_motors.call, set_motors, write.object, 0, write.left, write.right)
    replaying = false
    if ok then
        trace("unpaired legacy motor write replayed")
    else
        log.error(prefix .. "legacy replay failed: " .. tostring(err))
    end
end

local function finish_shot()
    if shot_manager then
        if queued then
            log.info(prefix .. "legacy motor writes zeroed: " .. muted_writes)
        else
            log.info(prefix .. "wp4000 shot left unchanged; no legacy motor write was replaced")
        end
    end
    shot_manager = nil
end

local function deactivate()
    if eligible then send("stop") end
    eligible, rifle_pair = false, nil
    finish_shot()
end

local function player_can_shoot()
    if reframework:is_drawing_ui() or count:call(nil) ~= 1 then return false end
    local pad = pad_at:call(nil, 0)
    local name = pad and pad:get_type_definition():get_full_name()
    if name ~= "via.hid.VendorNativeDualSenseDevice" and name ~= "via.hid.DualSenseDevice" then
        return false
    end
    local pause = sdk.get_managed_singleton("share.PauseManager")
    local character = sdk.get_managed_singleton("chainsaw.CharacterManager")
    local player = character and character:call("getPlayerContextRef()")
    if not pause or pause:call("isPaused()") or not player or not player:call("get_Valid()")
        or not player:call("get_OperationEnable()") or player:call("get_IsProcessedCharacterOnDead()") then
        return false
    end
    local devices = sdk.get_managed_singleton("share.hid.DeviceSystem")
    local input = devices and devices:call("getGamePadDevice(share.hid.User)", player:call("get_DeviceUser()"))
    local native = input and input:call("get_NativeDevice()")
    if not native or native:get_address() ~= pad:get_address() then return false end
    local head = player:call("get_HeadUpdater()")
    return true, head and head:call("get_EquipWeaponID()")
end

local function tick()
    replay_legacy()
    local now = os.clock()
    if shot_manager and now >= mute_until then finish_shot() end
    if now >= next_heartbeat then
        next_heartbeat = now + 0.25
        local heartbeat = fs.read(folder .. "ready.txt") or ""
        local id, timestamp, capability = heartbeat:match("^(%x+) (%d+) *(%a*)%s*$")
        local age = timestamp and os.difftime(os.time(), tonumber(timestamp))
        local current = age and age >= 0 and age < 2 and id or nil
        if token ~= current then
            deactivate()
            token = current
            requests, catalog = {}, {}
            if token and capability == "arsenal" then
                local list = fs.read(folder .. "weapon-catalog.txt") or ""
                for command in list:gmatch("[^\r\n]+") do
                    if command:match("^wp%d%d%d%d%-%x%x%x%x%x%x%x%x$")
                        or command:match("^event%-%x%x%x%x%x%x%x%x$") then
                        catalog[command] = true
                    end
                end
            end
        end
        arsenal_ready = current ~= nil and capability == "arsenal"
        reload_ready = current ~= nil and (capability == "reload" or arsenal_ready)
    end
    if armed and token then
        local allowed, weapon = player_can_shoot()
        if allowed then
            eligible, weapon_id = true, weapon
            return
        end
    end
    deactivate()
end

local function pass(result) return result end

sdk.hook(trigger, function(args)
    if not eligible then return end
    local event_id = sdk.to_int64(args[3]) & 0xffffffff
    local reload = reload_ready and reload_commands[event_id]
    local command
    if arsenal_ready and weapon_id and weapon_id ~= 4000 then
        local key = string.format("wp%04d-%08x", weapon_id, event_id)
        if catalog[key] then command = key end
    end
    if arsenal_ready and not command and not reload and event_id ~= shot_id and event_id ~= companion_id then
        local key = string.format("event-%08x", event_id)
        if catalog[key] then command = key end
    end
    if not command and not reload and event_id ~= shot_id and event_id ~= companion_id then return end
    local manager = sdk.to_int64(args[2])
    local mask = sdk.to_int64(args[4]) & 0xffffffff
    local side = sdk.to_int64(args[5]) & 0xffffffff
    trace("event=%08x manager=%x mask=%08x side=%u", event_id, manager, mask, side)
    if command and mask == 0xffffffff and side == 0 then
        local sent = queue_effect(command)
        if command == rifle_command then
            rifle_pair = sent and {manager = manager, deadline = os.clock() + pair_window} or nil
        end
        return
    end
    if weapon_id == 4400 and event_id == companion_id and mask == 0xffffffff and side == 0 then
        -- Rifle order is HD event, shared companion, then its first 0.5 write.
        if rifle_pair and manager == rifle_pair.manager and os.clock() <= rifle_pair.deadline then
            rifle_pair.confirmed = true
        end
        return
    end
    if weapon_id ~= 4000 or mask ~= 0xffffffff or side ~= 0 then return end
    if reload then
        -- Baseline showed no motor write accompanying these three HD events.
        queue_effect(reload)
        return
    end
    local now = os.clock()
    if event_id == companion_id then
        if not deferred then
            companion = {manager = manager, deadline = now + pair_window}
        end
        return
    end

    local paired = companion and deferred and manager == companion.manager and now <= companion.deadline
    companion = nil
    finish_shot()
    shot_manager = manager
    mute_until = now + 0.220
    muted_writes = 0
    queued = false
    if paired then
        if queue_effect("shot") then
            deferred = nil
            queued, muted_writes = true, 1
        else
            finish_shot()
        end
    end
end, pass)

-- The baseline HID shot pulse lasted about 154 ms. During the replacement
-- window zero the aggregate legacy output of that manager for the sole pad.
-- Do not play any HD signal unless a nonzero legacy write can be replaced.
sdk.hook(set_motors, function(args)
    if not eligible or replaying then return end
    local left, right = sdk.to_float(args[4]), sdk.to_float(args[5])
    local manager = sdk.to_int64(args[2])
    local pad = sdk.to_int64(args[3]) & 0xffffffff
    if left == 0 and right == 0 then
        if deferred and deferred.manager == manager and pad == 0 then
            deferred, companion = nil, nil
        end
        return
    end
    trace("motors manager=%x pad=%u left=%.3f right=%.3f", manager, pad, left, right)
    if pad ~= 0 then return end
    local now = os.clock()
    if weapon_id == 4400 and rifle_pair and rifle_pair.confirmed and rifle_pair.manager == manager then
        local deadline = rifle_pair.deadline
        rifle_pair = nil
        if now <= deadline and left == 0.5 and right == 0.5 then
            args[4], args[5] = zero, zero
            log.info(prefix .. "wp4400 paired legacy motor write zeroed")
            return
        end
    end
    if companion and now <= companion.deadline and manager == companion.manager then
        local object = sdk.to_managed_object(args[2])
        if object then
            deferred = {object = object, manager = manager, left = left, right = right}
            trace("legacy write deferred until the SG-09 R event or next frame")
            return sdk.PreHookResult.SKIP_ORIGINAL
        end
    end
    -- A newer real motor write supersedes a deferred one on the same pad.
    if deferred and deferred.manager == manager then deferred = nil end
    if not shot_manager or now >= mute_until or manager ~= shot_manager then return end
    if not queued then
        if not queue_effect("shot") then
            finish_shot()
            return
        end
        queued = true
    end
    args[4], args[5] = zero, zero
    muted_writes = muted_writes + 1
end, pass)

re.on_frame(function()
    local ok, err = pcall(tick)
    if not ok then
        armed, eligible, shot_manager = false, false, nil
        replay_legacy()
        pcall(send, "stop")
        log.error(prefix .. tostring(err))
    end
end)

re.on_draw_ui(function()
    if imgui.tree_node("RE4 DualSense HD Haptics") then
        local changed, value = imgui.checkbox("Weapon HD effects (experimental)", armed)
        if changed then
            armed = value
            if not armed then deactivate() end
        end
        imgui.text(token and "USB audio helper connected. Close this menu to test." or "Start the USB audio helper.")
        if arsenal_ready then
            imgui.text("PS5 weapon bank available.")
        elseif reload_ready then
            imgui.text("SG-09 R PS5 reload effects available.")
        end
        imgui.tree_pop()
    end
end)

re.on_script_reset(function()
    deactivate()
    replay_legacy()
end)
log.info(prefix .. "ready; use Script Generated UI > RE4 DualSense HD Haptics")
