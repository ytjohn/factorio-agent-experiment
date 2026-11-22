local serialize = require("__fv_embodied_agent__.utils.serialize")
local failures = {}
local function check(name, fn)
    local ok, err = pcall(fn)
    if ok then log('PASS: ' .. name)
    else failures[#failures+1] = name .. ': ' .. tostring(err); log('FAIL: ' .. failures[#failures]) end
end
local function call(method, ...) return remote.call('agent_1', method, ...) end
script.on_init(function()
    game.speed=20
    local s = game.surfaces[1]
    s.request_to_generate_chunks({0,0}, 2); s.force_generate_chunk_requests()
    for _, e in pairs(s.find_entities_filtered{area={{-40,-40},{40,40}}}) do
        if e.type ~= 'character' then e.destroy() end
    end
    local tiles = {}
    for x=-40,40 do for y=-40,40 do tiles[#tiles+1]={name='grass-1',position={x,y}} end end
    s.set_tiles(tiles)
    check('three independent single creations', function()
        local ids={}
        for i=1,3 do
            local a=remote.call('agent','create_agent')
            assert(not ids[a.agent_id], 'reused agent ID '..a.agent_id)
            ids[a.agent_id]=true
        end
        assert(#remote.call('agent','list_agents') == 3)
    end)
    -- Continue compatibility checks even when multi-agent creation fails.
    check('recipe enumeration', function()
        local recipes=call('get_recipes','crafting'); assert(#recipes>0)
    end)
    local assembler=s.create_entity{name='assembling-machine-1',position={4,0},force='player'}
    s.create_entity{name='pipe',position={0,4},force='player'}
    s.create_entity{name='pipe',position={1,4},force='player'}
    check('machine recipe configuration', function()
        call('set_entity_recipe','assembling-machine-1',{x=4,y=0},'iron-gear-wheel')
        assert(assembler.get_recipe().name=='iron-gear-wheel')
    end)
    check('machine inventory transfer',function()
        remote.call('admin','add_items',1,{['iron-plate']=4})
        call('put_inventory_item','assembling-machine-1',assembler.position,'input','iron-plate',4)
        assert(assembler.get_inventory(defines.inventory.crafter_input).get_item_count('iron-plate')==4)
        call('take_inventory_item','assembling-machine-1',assembler.position,'input','iron-plate',4)
        assert(assembler.get_inventory(defines.inventory.crafter_input).get_item_count('iron-plate')==0)
    end)
    check('machine and pipe observation', function()
        local result=call('get_reachable'); assert(result)
        assert(#helpers.table_to_json(result)>2)
        local pipes=0
        for _, e in pairs(result.entities) do if e.name=="pipe" then pipes=pipes+1; assert(serialize.serialize_entity(game.surfaces[1].find_entity("pipe",e.position)).pipe_data.pipe_neighbours) end end
        assert(pipes==2,"pipe observations missing")
    end)
    check('rotate_entity turns an inserter', function()
        local ins=s.create_entity{name='inserter',position={0.5,-3.5},direction=defines.direction.north,force='player'}
        local r=call('rotate_entity','inserter',{x=0.5,y=-3.5})
        assert(r.success and ins.direction==defines.direction.east,'direction '..tostring(ins.direction))
        call('rotate_entity','inserter',{x=0.5,y=-3.5},true)
        assert(ins.direction==defines.direction.north)
        ins.destroy()
    end)
    check('copy_settings pastes a recipe', function()
        local b=s.create_entity{name='assembling-machine-1',position={8.5,0.5},force='player'}
        local r=call('copy_settings','assembling-machine-1',assembler.position,'assembling-machine-1',b.position)
        assert(r.success and b.get_recipe() and b.get_recipe().name=='iron-gear-wheel',helpers.table_to_json(r))
        storage.bp_b=b
    end)
    check('create_blueprint and build_blueprint round trip', function()
        local cap=call('create_blueprint',{{2,-2},{10,3}})
        assert(cap.success and cap.entity_count==2,helpers.table_to_json(cap))
        local r=call('build_blueprint',cap.blueprint_string,{x=6,y=14})
        assert(r.ghosts==2 and r.not_placed==0,helpers.table_to_json(r))
        local g=s.find_entities_filtered{name='entity-ghost',area={{0,9},{12,19}}}
        assert(#g==2,'ghosts '..#g)
        for _,e in pairs(g) do assert(e.ghost_name=='assembling-machine-1') e.destroy() end
        local far=pcall(call,'build_blueprint',cap.blueprint_string,{x=200,y=0})
        assert(not far,'out-of-range blueprint accepted')
        storage.bp_b.destroy()
    end)
    check('mark and cancel deconstruction', function()
        local ch=s.create_entity{name='wooden-chest',position={-3.5,-3.5},force='player'}
        local tree=s.create_entity{name='tree-01',position={-5.5,-3.5}}
        local r=call('mark_deconstruct',{{-7,-5},{-2,-2}})
        assert(r.marked==2 and ch.to_be_deconstructed() and tree.to_be_deconstructed(),helpers.table_to_json(r))
        local c=call('cancel_deconstruct',{{-7,-5},{-2,-2}},{'wooden-chest'})
        assert(c.cancelled==1 and not ch.to_be_deconstructed() and tree.to_be_deconstructed(),helpers.table_to_json(c))
        ch.destroy() tree.destroy()
    end)
    check('set_request on a requester chest', function()
        local rq=s.create_entity{name='requester-chest',position={2.5,-5.5},force='player'}
        local r=call('set_request','requester-chest',rq.position,1,'iron-plate',50)
        assert(r.success and r.requests[1].item=='iron-plate' and r.requests[1].count==50,helpers.table_to_json(r))
        local f=rq.get_logistic_sections().get_section(1).filters[1]
        assert(f.value.name=='iron-plate' and f.min==50)
        call('set_request','requester-chest',rq.position,1,nil,0)
        local fs=rq.get_logistic_sections().get_section(1).filters
        assert(not fs[1] or not fs[1].value,'slot not cleared')
        rq.destroy()
    end)
    check('pickup_from_belts scoops items near the agent', function()
        local p=call('get_position')
        local bx,by=math.floor(p.x)+0.5, math.floor(p.y)+1.5
        local b=s.create_entity{name='transport-belt',position={bx,by},direction=defines.direction.east,force='player'}
        b.get_transport_line(1).insert_at(0.3,{name='iron-plate',count=1})
        b.get_transport_line(2).insert_at(0.3,{name='copper-plate',count=1})
        b.get_transport_line(1).insert_at(0.7,{name='iron-plate',count=1})
        local before=call('inspect_state').character.get_main_inventory().get_item_count('iron-plate')
        local r=call('pickup_from_belts',2,'iron-plate')
        assert(r.picked['iron-plate']==2 and not r.picked['copper-plate'],helpers.table_to_json(r))
        assert(call('inspect_state').character.get_main_inventory().get_item_count('iron-plate')==before+2)
        local r2=call('pickup_from_belts',2)
        assert(r2.picked['copper-plate']==1,helpers.table_to_json(r2))
        b.destroy()
    end)
    check('batch creation API', function()
        local before=#remote.call('agent','list_agents')
        local created=remote.call('agent','create_agents',3)
        assert(#created==3)
        assert(#remote.call('agent','list_agents')==before+3)
    end)
    check('invalid batch leaves agents unchanged', function()
        local before=#remote.call('agent','list_agents')
        assert(not pcall(remote.call,'agent','create_agents',0))
        assert(#remote.call('agent','list_agents')==before)
    end)
    check('deletion reports success and preserves other agents', function()
        local a=remote.call('agent','create_agent')
        local result=remote.call('agent','destroy_agents',{a.agent_id})
        assert(#result.destroyed==1 and #result.errors==0)
        assert(remote.interfaces.agent_1)
    end)
    check('invalid inventory batch is atomic',function()
        local before=#remote.call('agent','list_agents')
        local ok=pcall(remote.call,'agent','create_agents',2,nil,false,nil,{['not-a-real-item']=1})
        assert(not ok)
        assert(#remote.call('agent','list_agents')==before,'failed batch leaked agent')
    end)
    check('named options preserve omitted arguments',function()
        local a=remote.call('agent','create_agent',{initial_inventory={['iron-plate']=3}})
        assert(remote.call(a.interface_name,'inspect_state').character.get_main_inventory().get_item_count('iron-plate')==3)
        remote.call('agent','destroy_agents',{a.agent_id})
    end)
    storage.failures=failures
    storage.stage=0
end)
script.on_event(defines.events.on_tick,function(e)
    if script.test_arg == 'reload' then
        check('three agents survive save/reload',function()
            local agents=remote.call('agent','list_agents')
            assert(#agents==3)
            for i=1,3 do
                assert(agents[i].id==i and agents[i].entity_valid)
                assert(remote.interfaces['agent_'..i])
                local state=remote.call('agent_'..i,'inspect',true)
                assert(state.position)
            end
            assert(call('inspect_state').character.get_main_inventory().get_item_count('iron-gear-wheel')==2)
        end)
        check('labels and owner survive save/reload',function()
            local m=remote.call('agent_2','get_meta')
            assert(m.label=='hauler-2' and m.owner=='lead-b',helpers.table_to_json(m))
            assert(remote.call('agent_2','inspect_state').character.name_tag=='hauler-2')
        end)
        check('ID allocator survives save/reload',function()
            local a=remote.call('agent','create_agent')
            assert(a.agent_id>7)
            local result=remote.call('agent','destroy_agents',{a.agent_id})
            assert(#result.destroyed==1)
        end)
        script.finish_test(#failures==0)
        return
    end
    if e.tick==2 then
        failures=storage.failures
        check('walking starts',function() assert(call('walk_to',{x=-10,y=-10},true).queued)
            assert(remote.call('agent_2','walk_to',{x=10,y=-10},true).queued)
            assert(remote.call('agent_3','walk_to',{x=-10,y=10},true).queued) end)
        storage.failures=failures
    elseif e.tick==600 then
        failures=storage.failures
        check('walking arrives',function()
            local state=call('inspect',true)
            assert(math.abs(state.position.x+10)<1 and math.abs(state.position.y+10)<1,helpers.table_to_json(state))
        end)
        check('other agents walk independently',function()
            local a=remote.call('agent_2','inspect',true)
            local b=remote.call('agent_3','inspect',true)
            assert(math.abs(a.position.x-10)<1 and math.abs(a.position.y+10)<1)
            assert(math.abs(b.position.x+10)<1 and math.abs(b.position.y-10)<1)
        end)
        check('mining starts',function()
            game.surfaces[1].create_entity{name='iron-ore',position={-8,-10},amount=100}
            assert(call('mine_resource','iron-ore',2).queued)
        end)
        check('crafting starts',function()
            remote.call('admin','add_items',1,{['iron-plate']=10,['transport-belt']=1,['wooden-chest']=1})
            assert(call('craft_enqueue','iron-gear-wheel',2).queued)
        end)
        storage.failures=failures
    elseif e.tick==1000 then
        failures=storage.failures
        check('agent crafting counts in production statistics',function()
            local n=game.forces.player.get_item_production_statistics(game.surfaces[1]).get_input_count('iron-gear-wheel')
            assert(n>=2,'gears counted: '..n)
        end)
        check('mining and crafting finish',function()
            local state=call('inspect_state')
            local inv=state.character.get_main_inventory()
            assert(inv.get_item_count('iron-ore')>=2,'mining incomplete')
            assert(inv.get_item_count('iron-gear-wheel')==2,'crafting incomplete')
        end)
        check('placement preserves requested direction',function()
            local placed=call('place_entity','transport-belt',{x=-10,y=-8},defines.direction.west)
            local belt=game.surfaces[1].find_entity('transport-belt',placed.position)
            assert(belt and belt.direction==defines.direction.west)
        end)
        check('placement and pickup conserve inventory',function()
            local placed=call('place_entity','wooden-chest',{x=-12,y=-10})
            call('pickup_entity','wooden-chest',placed.position)
            assert(call('inspect_state').character.get_main_inventory().get_item_count('wooden-chest')==1)
        end)
        check('hand-mining a tree yields wood',function()
            local p=call('get_position')
            local s=game.surfaces[1]
            local pos=s.find_non_colliding_position('tree-01',{p.x+1.5,p.y+1.5},2,0.5)
            assert(pos,'no room for tree')
            local tree=s.create_entity{name='tree-01',position=pos}
            assert(tree and tree.valid,'tree not created')
            assert(call('mine_resource','tree',1).queued)
        end)
        check('placing onto a planned ghost revives it',function()
            local p=call('get_position')
            local pos={x=math.floor(p.x)+2.5,y=math.floor(p.y)+0.5}
            local g=call('place_entity','wooden-chest',pos,nil,true)
            assert(g.success and g.entity_type=='entity-ghost','ghost not placed: '..helpers.table_to_json(g))
            remote.call('admin','add_items',1,{['wooden-chest']=1})
            local before=call('inspect_state').character.get_main_inventory().get_item_count('wooden-chest')
            local r=call('place_entity','wooden-chest',pos)
            assert(r.from_ghost,'not built from ghost: '..helpers.table_to_json(r))
            local s=game.surfaces[1]
            assert(s.count_entities_filtered{name='entity-ghost',position=pos,radius=0.6}==0,'ghost still there')
            assert(s.count_entities_filtered{name='wooden-chest',position=pos,radius=0.6}==1,'chest missing')
            assert(call('inspect_state').character.get_main_inventory().get_item_count('wooden-chest')==before-1,'item not consumed')
            call('pickup_entity','wooden-chest',pos)
        end)
        check('walking starts even when overlapping an entity',function()
            local c=remote.call('agent_3','inspect_state').character
            local p=c.position
            local s=game.surfaces[1]
            local f=s.create_entity{name='stone-furnace',position={math.floor(p.x)+1,math.floor(p.y)+1},force='player'}
            assert(f,'furnace not created')
            storage.overlap_furnace=f
            storage.overlap_start={x=p.x,y=p.y}
            local r=remote.call('agent_3','walk_to',{x=p.x-6,y=p.y})
            assert(r.queued,'not queued')
        end)
        check('unreachable walking starts',function()
            local tiles={}
            for x=25,35 do for y=25,35 do tiles[#tiles+1]={name='water',position={x,y}} end end
            game.surfaces[1].set_tiles(tiles)
            assert(call('walk_to',{x=30,y=30},true).queued)
        end)
        check('stop_walking cancels a pending path',function()
            local start=remote.call('agent_2','inspect',true).position
            storage.agent2_start=start
            assert(remote.call('agent_2','walk_to',{x=0,y=20},true).queued)
            local r=remote.call('agent_2','stop_walking')
            assert(r.success and r.cancelled_pending,helpers.table_to_json(r))
        end)
        check('pending path tolerates character death',function()
            assert(remote.call('agent_6','walk_to',{x=30,y=30},true).queued)
            remote.call('agent_6','inspect_state').character.destroy()
        end)
        storage.failures=failures
    elseif e.tick==1600 then
        failures=storage.failures
        check('failed path clears pending action',function()
            local state=call('inspect_state')
            assert(not state.walking.path_id and not state.walking.action_id,'path remains pending')
        end)
        check('tree mining finished with wood',function()
            local inv=call('inspect_state').character.get_main_inventory()
            assert(inv.get_item_count('wood')>=4,'wood '..inv.get_item_count('wood'))
        end)
        check('character walked out of the overlap',function()
            local st=remote.call('agent_3','inspect',true)
            local lr=st.last_results.walking
            assert(lr and lr.status=='completed','walk did not complete: '..helpers.table_to_json(lr or {}))
            assert(st.position.x < storage.overlap_start.x-4,'did not move west: '..helpers.table_to_json(st.position))
            if storage.overlap_furnace and storage.overlap_furnace.valid then storage.overlap_furnace.destroy() end
        end)
        check('failed path is visible in last_results',function()
            local lr=call('inspect',true).last_results.walking
            assert(lr and lr.status=='failed' and lr.reason=='no_path' and lr.seq,helpers.table_to_json(lr or {}))
        end)
        check('cancelled pending path does not move the agent',function()
            local st=remote.call('agent_2','inspect',true)
            local s0=storage.agent2_start
            assert(math.abs(st.position.x-s0.x)<0.01 and math.abs(st.position.y-s0.y)<0.01,helpers.table_to_json(st.position))
            assert(not st.state.walking.active)
            assert(st.last_results.walking.status=='cancelled',helpers.table_to_json(st.last_results))
        end)
        check('spawn_agent with label, colour and position', function()
            local m=remote.call('agent','spawn_agent',{position={x=20,y=20},label='scout-1',color={r=255,g=128,b=0}})
            assert(m.label=='scout-1' and m.entity_valid,helpers.table_to_json(m))
            assert(math.abs(m.position.x-20)<3 and math.abs(m.position.y-20)<3,helpers.table_to_json(m.position))
            local iface='agent_'..m.agent_id
            assert(remote.interfaces[iface],'no interface')
            assert(remote.call(iface,'inspect_state').character.name_tag=='scout-1')
            assert(remote.call(iface,'say','hello from scout').success)
            assert(remote.call(iface,'set_meta',{owner='lead-a',role='scout'}).owner=='lead-a')
            assert(remote.call(iface,'get_meta').meta.role=='scout')
            assert(remote.call(iface,'clear_meta',{'role'}).meta.role==nil)
            local metas=remote.call('agent','list_agent_meta')
            local found=false for _,x in pairs(metas) do if x.agent_id==m.agent_id then found=true end end
            assert(found,'not in list_agent_meta')
            remote.call('agent','despawn_agent',{agent_id=m.agent_id})
            assert(not remote.interfaces[iface],'interface left after despawn')
        end)
        check('set_label renames a body', function()
            local r=remote.call('agent_2','set_label','hauler-2')
            assert(r.label=='hauler-2')
            remote.call('agent_2','set_meta',{owner='lead-b'})
            assert(remote.call('agent_2','inspect_state').character.name_tag=='hauler-2')
        end)
        for _, f in ipairs(failures) do log('FAILURE: '..f) end
        if #failures>0 then script.finish_test(false); return end
        remote.call('agent','destroy_agents',{4,5,6})
        storage.failures=failures
        game.server_save('fv-three-agents')
    elseif e.tick==1650 then
        script.finish_test(true)
    end
end)
