--- Fleet verbs: labels, colour, chat and controller metadata (mod API v1).
--- The body id (agent_N) never changes; the label is what people see and can change on
--- a hand-over between controllers. The mod stores the owner tag but never enforces it:
--- leases belong to the gateway.

local FleetActions = {}

local MAX_LABEL = 40
local MAX_SAY = 500

local function valid_character(self)
    if not (self.character and self.character.valid) then
        error("Agent: Agent entity is invalid")
    end
    return self.character
end

local function set_render_text(obj, text)
    if obj and obj.valid then obj.text = text end
end

local function set_render_color(obj, color)
    if obj and obj.valid then obj.color = color end
end

function FleetActions.label(self)
    return (self.meta and self.meta.label) or ("Agent-" .. tostring(self.agent_id))
end

--- Set the display label (name tag, label over the character, map label).
function FleetActions.set_label(self, text)
    local c = valid_character(self)
    if type(text) ~= "string" or text == "" then error("label must be a non-empty string") end
    text = text:sub(1, MAX_LABEL)
    self.meta = self.meta or {}
    self.meta.label = text
    c.name_tag = text
    local labels = self.labels or {}
    set_render_text(labels.main_tag, text)
    set_render_text(labels.map_tag, text)
    return { success = true, agent_id = self.agent_id, label = text }
end

--- Set the character colour (also the map marker).
function FleetActions.set_color(self, color)
    local c = valid_character(self)
    if type(color) ~= "table" then error("color must be {r,g,b[,a]}") end
    local col = { r = color.r or color[1] or 0, g = color.g or color[2] or 0, b = color.b or color[3] or 0,
                  a = color.a or color[4] or 1 }
    for _, k in ipairs({ "r", "g", "b", "a" }) do
        if type(col[k]) ~= "number" then error("color." .. k .. " must be a number") end
        if col[k] > 1 then col[k] = col[k] / 255 end
    end
    c.color = col
    set_render_color((self.labels or {}).map_marker, col)
    return { success = true, agent_id = self.agent_id, color = col }
end

--- Say something: game chat line with the agent's label, plus a speech bubble over the body.
function FleetActions.say(self, text)
    local c = valid_character(self)
    if type(text) ~= "string" or text == "" then error("text must be a non-empty string") end
    text = text:sub(1, MAX_SAY)
    local label = FleetActions.label(self)
    game.print("[" .. label .. "] " .. text, { color = c.color })
    pcall(function()
        c.surface.create_entity({ name = "compi-speech-bubble", position = c.position, source = c,
                                  text = text, lifetime = 60 * 8 })
    end)
    self:enqueue_message({ action = "say", agent_id = self.agent_id, label = label, text = text,
                           tick = game.tick }, "fleet")
    return { success = true, agent_id = self.agent_id, label = label, tick = game.tick }
end

--- Controller metadata. Values must be strings, numbers or booleans; clear keys with clear_meta.
--- `owner` is the conventional key for the gateway's lease holder; `label` is managed by set_label.
function FleetActions.set_meta(self, values)
    if type(values) ~= "table" then error("meta must be a table") end
    self.meta = self.meta or {}
    for k, v in pairs(values) do
        if type(k) ~= "string" then error("meta keys must be strings") end
        if k == "label" then error("use set_label for the label") end
        local t = type(v)
        if t ~= "string" and t ~= "number" and t ~= "boolean" then error("meta." .. k .. " must be a scalar") end
        self.meta[k] = v
    end
    return FleetActions.get_meta(self)
end

function FleetActions.clear_meta(self, keys)
    self.meta = self.meta or {}
    for _, k in pairs(keys or {}) do
        if k ~= "label" then self.meta[k] = nil end
    end
    return FleetActions.get_meta(self)
end

function FleetActions.get_meta(self)
    local c = self.character
    local meta = {}
    for k, v in pairs(self.meta or {}) do meta[k] = v end
    return {
        agent_id = self.agent_id,
        interface_name = "agent_" .. self.agent_id,
        label = FleetActions.label(self),
        owner = meta.owner,
        meta = meta,
        color = c and c.valid and c.color or nil,
        position = c and c.valid and { x = c.position.x, y = c.position.y } or nil,
        entity_valid = c ~= nil and c.valid,
    }
end

return FleetActions
