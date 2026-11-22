--- Building verbs (mod API v1): rotate, copy settings, blueprints.
--- Rotation and settings copy need reach, like a player. Blueprints place ghosts only (no
--- items are used until an agent or robot builds them) and are limited to BLUEPRINT_RANGE
--- tiles from the body, roughly what a player can see and click on.

local EntityInterface = require("game_state.EntityInterface")

local BuildingActions = {}

local BLUEPRINT_RANGE = 64

local function valid_character(self)
    if not (self.character and self.character.valid) then
        error("Agent: Agent entity is invalid")
    end
    return self.character
end

local function reachable_entity(self, entity_name, position)
    local entity = EntityInterface:new(entity_name, position, nil, true).entity
    if not self:can_reach_entity(entity) then
        error("Agent: Entity is out of reach")
    end
    return entity
end

local function in_range(self, position)
    local p = valid_character(self).position
    local dx, dy = position.x - p.x, position.y - p.y
    if dx * dx + dy * dy > BLUEPRINT_RANGE * BLUEPRINT_RANGE then
        error("Agent: Position is more than " .. BLUEPRINT_RANGE .. " tiles away")
    end
end

local function pos(p)
    return { x = p.x or p[1], y = p.y or p[2] }
end

--- Rotate an entity in reach, like the R key (shift-R with reverse=true).
function BuildingActions.rotate_entity(self, entity_name, position, reverse)
    valid_character(self)
    local entity = reachable_entity(self, entity_name, pos(position))
    if not entity.rotatable then error("Agent: Entity cannot be rotated") end
    local before = entity.direction
    local ok = entity.rotate({ reverse = reverse == true })
    if not ok then error("Agent: Rotation was blocked") end
    self:enqueue_message({ action = "rotate_entity", agent_id = self.agent_id, entity_name = entity_name,
                           position = entity.position, direction = entity.direction, tick = game.tick }, "entity_ops")
    return { success = true, entity_name = entity.name, position = entity.position,
             previous_direction = before, direction = entity.direction }
end

--- Copy settings (recipe, filters, limits) from one entity to another, like shift-right/left click.
function BuildingActions.copy_settings(self, from_name, from_position, to_name, to_position)
    valid_character(self)
    local src = reachable_entity(self, from_name, pos(from_position))
    local dst = reachable_entity(self, to_name, pos(to_position))
    local leftovers = dst.copy_settings(src)
    local out = {}
    for _, it in pairs(leftovers or {}) do out[it.name] = (out[it.name] or 0) + it.count end
    local recipe = nil
    pcall(function() local r = dst.get_recipe() recipe = r and r.name end)
    return { success = true, from = src.position, to = dst.position, recipe = recipe, items_not_inserted = out }
end

local function with_blueprint(fn)
    local inv = game.create_inventory(1)
    local ok, res = pcall(function()
        local stack = inv[1]
        stack.set_stack({ name = "blueprint", count = 1 })
        return fn(stack)
    end)
    inv.destroy()
    if not ok then error(res, 0) end
    return res
end

--- Place a blueprint string as ghosts for the agent's force.
--- Returns how many ghosts were placed and how many blueprint entities could not be.
function BuildingActions.build_blueprint(self, blueprint_string, position, direction, force_build)
    local c = valid_character(self)
    if type(blueprint_string) ~= "string" or blueprint_string == "" then error("blueprint_string required") end
    local at = pos(position)
    in_range(self, at)
    return with_blueprint(function(stack)
        local r = stack.import_stack(blueprint_string)
        if r == -1 then error("Agent: Blueprint string could not be imported") end
        if not stack.is_blueprint then error("Agent: String is not a single blueprint (books are not supported)") end
        local expected = stack.get_blueprint_entity_count()
        local ghosts = stack.build_blueprint({
            surface = c.surface,
            force = c.force,
            position = at,
            direction = direction or defines.direction.north,
            build_mode = force_build and defines.build_mode.forced or defines.build_mode.normal,
            raise_built = true,
        }) or {}
        local placed = {}
        for _, g in pairs(ghosts) do
            if g.valid then
                placed[#placed + 1] = { name = g.name == "entity-ghost" and g.ghost_name or g.name,
                                        position = g.position, direction = g.direction }
            end
        end
        self:enqueue_message({ action = "build_blueprint", agent_id = self.agent_id, position = at,
                               ghosts = #placed, expected = expected, tick = game.tick }, "entity_ops")
        return { success = #placed > 0, ghosts = #placed, expected = expected,
                 not_placed = math.max(0, expected - #placed), import_warnings = r == 1, entities = placed }
    end)
end

--- Capture an area as a blueprint string (read-only). area = {{x1,y1},{x2,y2}} or {left_top=,right_bottom=}.
function BuildingActions.create_blueprint(self, area, include_tiles)
    local c = valid_character(self)
    if type(area) ~= "table" then error("area required") end
    local lt = pos(area.left_top or area[1])
    local rb = pos(area.right_bottom or area[2])
    in_range(self, { x = (lt.x + rb.x) / 2, y = (lt.y + rb.y) / 2 })
    return with_blueprint(function(stack)
        stack.create_blueprint({ surface = c.surface, force = c.force, area = { lt, rb },
                                 always_include_tiles = include_tiles == true })
        if not stack.is_blueprint_setup() then
            return { success = false, entity_count = 0, reason = "no blueprintable entities in area" }
        end
        return { success = true, entity_count = stack.get_blueprint_entity_count(),
                 blueprint_string = stack.export_stack() }
    end)
end

local function area_of(area)
    if type(area) ~= "table" then error("area required") end
    local lt = pos(area.left_top or area[1])
    local rb = pos(area.right_bottom or area[2])
    return { lt, rb }, { x = (lt.x + rb.x) / 2, y = (lt.y + rb.y) / 2 }
end

local function marked_in(self, area, names, cancel)
    local c = valid_character(self)
    local box, centre = area_of(area)
    in_range(self, centre)
    local filter = { area = box }
    if names then filter.name = names end
    local n, skipped = 0, 0
    for _, e in pairs(c.surface.find_entities_filtered(filter)) do
        local ours = e.force == c.force or e.type == "tree" or e.type == "simple-entity"
            or e.force.name == "neutral"
        if e.valid and ours and e.type ~= "character" and e.type ~= "resource" and e.name ~= "entity-ghost" then
            if cancel then
                if e.to_be_deconstructed() then
                    e.cancel_deconstruction(c.force)
                    if not e.to_be_deconstructed() then n = n + 1 end
                end
            elseif e.minable and not e.to_be_deconstructed() then
                if e.order_deconstruction(c.force) then n = n + 1 else skipped = skipped + 1 end
            end
        end
    end
    return n, skipped
end

--- Mark entities in an area for deconstruction by robots (optionally only these names).
function BuildingActions.mark_deconstruct(self, area, names)
    local n, skipped = marked_in(self, area, names, false)
    return { success = true, marked = n, skipped = skipped }
end

function BuildingActions.cancel_deconstruct(self, area, names)
    local n = marked_in(self, area, names, true)
    return { success = true, cancelled = n }
end

--- Set (or clear with count=0/nil item) a logistic request slot on a requester/buffer chest in reach.
function BuildingActions.set_request(self, entity_name, position, slot, item_name, count)
    valid_character(self)
    local e = reachable_entity(self, entity_name, pos(position))
    local sections = e.get_logistic_sections and e.get_logistic_sections()
    if not sections then error("Agent: Entity has no logistic requests") end
    local section = sections.get_section(1) or sections.add_section()
    if not section then error("Agent: Could not get a logistic section") end
    slot = slot or 1
    if not item_name or (count or 0) <= 0 then
        section.clear_slot(slot)
        return { success = true, slot = slot, cleared = true }
    end
    if not prototypes.item[item_name] then error("Unknown item: " .. tostring(item_name)) end
    section.set_slot(slot, { value = { name = item_name, quality = "normal" }, min = count })
    local requests = {}
    for i, f in pairs(section.filters) do
        if f.value then requests[#requests + 1] = { slot = i, item = f.value.name, count = f.min } end
    end
    return { success = true, slot = slot, requests = requests }
end

--- Scoop items off belts near the body, like a player's pickup key (F): every belt, underground
--- belt and splitter lane within `radius` (default 1.5, max 3) gives up its items, optionally only
--- `item_name`, up to `max_count` and what fits in the main inventory.
function BuildingActions.pickup_from_belts(self, radius, item_name, max_count)
    local c = valid_character(self)
    radius = math.min(tonumber(radius) or 1.5, 3)
    local budget = tonumber(max_count) or math.huge
    local inv = c.get_main_inventory()
    local picked, belts = {}, 0
    for _, e in pairs(c.surface.find_entities_filtered({ position = c.position, radius = radius,
            type = { "transport-belt", "underground-belt", "splitter" } })) do
        belts = belts + 1
        for i = 1, e.get_max_transport_line_index() do
            local line = e.get_transport_line(i)
            for _, it in pairs(line.get_contents()) do
                if budget <= 0 then break end
                if not item_name or it.name == item_name then
                    local want = math.min(it.count, budget)
                    local fits = inv.get_insertable_count({ name = it.name, quality = it.quality })
                    want = math.min(want, fits)
                    if want > 0 then
                        local removed = line.remove_item({ name = it.name, count = want, quality = it.quality })
                        if removed > 0 then
                            inv.insert({ name = it.name, count = removed, quality = it.quality })
                            picked[it.name] = (picked[it.name] or 0) + removed
                            budget = budget - removed
                        end
                    end
                end
            end
        end
    end
    local total = 0
    for _, n in pairs(picked) do total = total + n end
    return { success = total > 0, picked = picked, total = total, belts_in_range = belts }
end

return BuildingActions
