# Screenshots

The screenshots sent to Claude during the project (2026-11-21 to 11-27), extracted from the session transcript.
Times are local (EST), when the screenshot was sent; "after" is the last session that had started by then.
Captions describe what is visible; the note is what was written when sending it. Reference images (Nilaus videos,
blueprint sites) are third-party: for reference only, not for publishing. index.json has the same data.

## 01. mod-sync-join (other)

![mod-sync-join](2026-11-21_2051_01_mod-sync-join.png)

- **When:** Sat 2026-11-21 20:51, after None
- **Shows:** Factorio 'Sync mods with server' dialog: base correct, fv_embodied_agent listed as 'Not on mod portal', so the client must sync it by hand.
- **Note sent with it:** i'll join - i think i have to sync the zip file by hand  - clicking synchronize here just restarts and i 'm back to the same place

## 02. smelter-layout-reference (reference)

![smelter-layout-reference](2026-11-21_2235_02_smelter-layout-reference.webp)

- **When:** Sat 2026-11-21 22:35, after E11 lead build run
- **Shows:** Third-party large smelting array: copper and iron furnace columns fed by belts from a top ore line, with splitters and inserter-fed steel furnaces.
- **Note sent with it:** right - so i wonder what other tools we need to validate before taking these longer missions. 

I generally want to setup those missions, and the idea of a smelting setup (which generaly requires splitters or tricky belt placement)

## 03. splitter-smelter-reference (reference)

![splitter-smelter-reference](2026-11-21_2235_03_splitter-smelter-reference.webp)

- **When:** Sat 2026-11-21 22:35, after E11 lead build run
- **Shows:** Video frame: splitter dividing an ore belt into two furnace rows, with a splitter tooltip visible; an example smelter-input pattern.
- **Note sent with it:** right - so i wonder what other tools we need to validate before taking these longer missions. 

I generally want to setup those missions, and the idea of a smelting setup (which generaly requires splitters or tricky belt placement)

## 04. credit-burn (billing/account)

![credit-burn](2026-11-22_1102_04_credit-burn.png)

- **When:** Sun 2026-11-22 11:02, after E14 run 4
- **Shows:** Claude usage page: hourly usage heatmap for Fri 20 to Sun 22, and $46.73 of usage credits remaining.
- **Private:** account usage pattern and remaining credit balance ($46.73); no email or card
- **Note sent with it:** I see credits are down to $46.73  from $100.  Which itself is OK - i expected to burn a number of these during the build out process; though they did drain faster than I think we estimated.  

We should look at using a model like otari glm 

or-glm-flash in ~/.pi/agent/models.json. - the otari key is also in  dopller OTARI_FLEET_API_KEY

## 05. fresh-start (in-game)

![fresh-start](2026-11-22_1241_05_fresh-start.webp)

- **When:** Sun 2026-11-22 12:41, after Sessions 1-2
- **Shows:** Fresh world start: crashed ship with body-1 (red), body-2 (green) and body-3 (blue) agents plus the player character, and the Space Age freeplay intro text.
- **Note sent with it:** fresh started

## 06. first-furnaces (in-game)

![first-furnaces](2026-11-22_1248_06_first-furnaces.webp)

- **When:** Sun 2026-11-22 12:48, after Sessions 1-2
- **Shows:** Early game: body-1 and body-3 stacked on the same tile next to the player, beside two stone furnaces and a wooden chest.
- **Note sent with it:** 

## 07. stuck-body (in-game)

![stuck-body](2026-11-22_1448_07_stuck-body.webp)

- **When:** Sun 2026-11-22 14:48, after Session 3
- **Shows:** Blue body lead-a/fuel-keeper pinned against a stone furnace and burner drill among stone ore; stuck, unaware its movement is failing.
- **Note sent with it:** one thing i keep seeing is them getting stuck - not detecting that moving is failing.  this one has been stuck here multiple times

## 08. viewer-entity-details (viewer)

![viewer-entity-details](2026-11-22_1838_08_viewer-entity-details.png)

- **When:** Sun 2026-11-22 18:38, after Session 6
- **Shows:** Web viewer box render of the lab area: two labs at the top, belts merging to a centre line, inserters, a chest, and an assembler below.
- **Note sent with it:** that is rather awesome.
for the viewer - if i click on (or hover) on an entity - could i get deatils about it?  Like this has two science labs, an assembler buliding red scieence packs, two of the inserters are filtered (one red, one green)

## 09. lab-feed-belts (in-game)

![lab-feed-belts](2026-11-22_1846_09_lab-feed-belts.webp)

- **When:** Sun 2026-11-22 18:46, after Session 6
- **Shows:** In game, the same lab area: red science on a U-shaped belt loop feeding two labs via inserters, with a chest and an assembler below.
- **Note sent with it:** what the agents seem to have problems with is generally connecting machines - belts, inserters, etc.


i had something like this and when i came back later, they had redone the belts and tried to make two runs.    

the last picture is their green science area.  

I don't know if this is a glm model issue, or if it's just a harness validation issue. One thought is providing blueprints - either actual factorio ones, or docs they can read.  Just showing how to space an assembler with chests and inserters spaced out could go a fair way.

## 10. lab-feed-belts (in-game)

![lab-feed-belts](2026-11-22_1846_10_lab-feed-belts.webp)

- **When:** Sun 2026-11-22 18:46, after Session 6
- **Shows:** Lab area later, after the agents redid the belts: two parallel runs, red packs on one lane, a stray belt carrying few packs, and lead-a/body-1 nearby.
- **Note sent with it:** what the agents seem to have problems with is generally connecting machines - belts, inserters, etc.


i had something like this and when i came back later, they had redone the belts and tried to make two runs.    

the last picture is their green science area.  

I don't know if this is a glm model issue, or if it's just a harness validation issue. One thought is providing blueprints - either actual factorio ones, or docs they can read.  Just showing how to space an assembler with chests and inserters spaced out could go a fair way.

## 11. green-science-mess (in-game)

![green-science-mess](2026-11-22_1846_11_green-science-mess.webp)

- **When:** Sun 2026-11-22 18:46, after Session 6
- **Shows:** Green science area: scattered assemblers with chests and inserters above a small furnace block; belts loosely connected with chest drop-offs and no clean flow.
- **Note sent with it:** what the agents seem to have problems with is generally connecting machines - belts, inserters, etc.


i had something like this and when i came back later, they had redone the belts and tried to make two runs.    

the last picture is their green science area.  

I don't know if this is a glm model issue, or if it's just a harness validation issue. One thought is providing blueprints - either actual factorio ones, or docs they can read.  Just showing how to space an assembler with chests and inserters spaced out could go a fair way.

## 12. starter-blueprints (in-game)

![starter-blueprints](2026-11-22_1917_12_starter-blueprints.png)

- **When:** Sun 2026-11-22 19:17, after Session 6
- **Shows:** The user's blueprint ghost: two rows of three assemblers with inserters between three horizontal belts, a clean starter assembly layout.
- **Note sent with it:** The nialus jump start base blueprint is probably their best - they could build this  https://factoriobin.com/post/6jlPwt_d/2

https://factorio-blueprints.com/blueprint/all-smelters this contains smelters, and the string for the good smelter 

But to really narrow it down - i created two blueprints - one for smelters and one for assembly machines in @starter-blueprints.txt 

i've got a couple laying on the ground currently

## 13. starter-blueprints (in-game)

![starter-blueprints](2026-11-22_1917_13_starter-blueprints.webp)

- **When:** Sun 2026-11-22 19:17, after Session 6
- **Shows:** The user's blueprint ghost: a long double-row stone-furnace smelter line with a centre belt and inserters, and an ore input at the right end.
- **Note sent with it:** The nialus jump start base blueprint is probably their best - they could build this  https://factoriobin.com/post/6jlPwt_d/2

https://factorio-blueprints.com/blueprint/all-smelters this contains smelters, and the string for the good smelter 

But to really narrow it down - i created two blueprints - one for smelters and one for assembly machines in @starter-blueprints.txt 

i've got a couple laying on the ground currently

## 14. lab-feed-stone-block (in-game)

![lab-feed-stone-block](2026-11-22_2044_14_lab-feed-stone-block.webp)

- **When:** Sun 2026-11-22 20:44, after Session 8
- **Shows:** Lab-feed chest opened, with 79 red, 179 green and 28 stone; stone on the belts, filters removed, so the feed is blocked on stone and labs are idle.
- **Note sent with it:** lead-a made the wrong call

science was waiting for green. before they removed the filters, the inserter pointing to the right would output green, and the one to the right would output red.

labs stopped researching without green science packs -

they put stone in the box and removed the filter, now it's blocked on stone.

## 15. furnaces-removed (viewer)

![furnaces-removed](2026-11-23_1348_15_furnaces-removed.png)

- **When:** Mon 2026-11-23 13:48, after Session 14
- **Shows:** Viewer: an iron smelting column with its furnaces removed, beside another furnace array that feeds a box; lead-a/fuel-keeper marked.
- **Note sent with it:** this is interesting - the removed all the furnaces from the working iron smelting setup - the one that belt feeds the science assemblers and instead populated one that feeds into a box

## 16. viewer-water-render (viewer)

![viewer-water-render](2026-11-23_1510_16_viewer-water-render.webp)

- **When:** Mon 2026-11-23 15:10, after Session 16
- **Shows:** Viewer full map: much of the terrain drawn blue like water, with agent list, chat feed of lead-a/lead-b/reviewer coordination, and timeline controls.
- **Private:** chat input shows the user's handle 'ytjohn' ('Chat as ytjohn')
- **Note sent with it:** while that's running -  a lot of the map is turning blue like water.  I don't know if that's more like a visibility thing or not (i don't think any radars have been placed).  

secondly (as a question, not action item) - the boxes are pretty good and i'm starting to recognize some of them.  but are sprites possible?  factorios actual sprites are probably locke,d but there may be a suitable icon set - mainly for buildings and inserters.  the belt arrors are great

## 17. green-science-mess (in-game)

![green-science-mess](2026-11-24_1926_17_green-science-mess.webp)

- **When:** Tue 2026-11-24 19:26, after Session 24
- **Shows:** Night view of the green science assembly array: tangled belts, crossed undergrounds, and assemblers for circuits, gears, inserters and green packs placed ad hoc.
- **Note sent with it:** their assembly array for green science has been a mess since the beginning. They either don't have enough high level view to understand how broken it is, or they don't have enough incentive to replace it.

## 18. green-science-mess (viewer)

![green-science-mess](2026-11-24_1926_18_green-science-mess.png)

- **When:** Tue 2026-11-24 19:26, after Session 24
- **Shows:** Viewer of the same green science area: labelled assemblers (LS, CC, TB, Ins, EC, IGW), a maze of belts and red-flagged inserters.
- **Note sent with it:** their assembly array for green science has been a mess since the beginning. They either don't have enough high level view to understand how broken it is, or they don't have enough incentive to replace it.

## 19. area-naming-teardown (viewer)

![area-naming-teardown](2026-11-25_1413_19_area-naming-teardown.png)

- **When:** Wed 2026-11-25 14:13, after Session 30
- **Shows:** Viewer: a new long double-row iron smelter at the top, beside older small hand-fed furnace columns below that are still in place.
- **Note sent with it:** have leads/reviewer named all the areas so far?  how are area names going to get managed. like they have a propper functioning iron smelting area now - which can adequately replace two smaller hand fed ones.   but I suspect they have no inclination to tear down the two older ones to free up room. and if they do tear it down, what happens?

## 20. city-block-size (viewer)

![city-block-size](2026-11-25_1540_20_city-block-size.png)

- **When:** Wed 2026-11-25 15:40, after Session 30
- **Shows:** Viewer city-block grid overlay (NN43 to NN65) labelled starter/bus; the whole starter base fits in a few large blocks.
- **Note sent with it:** those blocks are. much bigger than I anticipated - they can build many things in a block.  and maybe that's perception?  

here are some screenshots from a nailus city block video - a robo port fills his intersection.

## 21. city-block-size (reference)

![city-block-size](2026-11-25_1540_21_city-block-size.webp)

- **When:** Wed 2026-11-25 15:40, after Session 30
- **Shows:** Nilaus video frame: concrete city-block grid with roboports at the intersections, a science assembler row in one block, and a bus of belts below.
- **Note sent with it:** those blocks are. much bigger than I anticipated - they can build many things in a block.  and maybe that's perception?  

here are some screenshots from a nailus city block video - a robo port fills his intersection.

## 22. city-block-size (reference)

![city-block-size](2026-11-25_1540_22_city-block-size.webp)

- **When:** Wed 2026-11-25 15:40, after Session 30
- **Shows:** Nilaus Space Age early-game book base in map editor, with a dense block of assemblers between roads, belts, and a FactorioBin link tooltip, on YouTube Premium.
- **Note sent with it:** those blocks are. much bigger than I anticipated - they can build many things in a block.  and maybe that's perception?  

here are some screenshots from a nailus city block video - a robo port fills his intersection.

## 23. city-block-size (reference)

![city-block-size](2026-11-25_1545_23_city-block-size.webp)

- **When:** Wed 2026-11-25 15:45, after Session 30
- **Shows:** Guide table of city-block blueprint sizes (64x64, 96/100, 128, multi-station, Space Age) with tradeoffs, and illustrative block renders.
- **Note sent with it:** that is more in what i had in mind.  I got the 100x100 from a comment.    Reading here - even this guide is at 64x64
Then the second screenshot is a concrete city block with nothing inside, the 3rd has the block with roboports 

here are a bunch of nialus city block blueprints
https://www.factorio.school/view/-OXRxN4v1U8dwIjSO4l4

## 24. city-block-size (reference)

![city-block-size](2026-11-25_1545_24_city-block-size.webp)

- **When:** Wed 2026-11-25 15:45, after Session 30
- **Shows:** Blueprint-site render: an empty concrete city-block outline on a grid.
- **Note sent with it:** that is more in what i had in mind.  I got the 100x100 from a comment.    Reading here - even this guide is at 64x64
Then the second screenshot is a concrete city block with nothing inside, the 3rd has the block with roboports 

here are a bunch of nialus city block blueprints
https://www.factorio.school/view/-OXRxN4v1U8dwIjSO4l4

## 25. city-block-size (reference)

![city-block-size](2026-11-25_1545_25_city-block-size.webp)

- **When:** Wed 2026-11-25 15:45, after Session 30
- **Shows:** Blueprint-site render: a concrete city-block outline with roboports and big poles at each corner.
- **Note sent with it:** that is more in what i had in mind.  I got the 100x100 from a comment.    Reading here - even this guide is at 64x64
Then the second screenshot is a concrete city block with nothing inside, the 3rd has the block with roboports 

here are a bunch of nialus city block blueprints
https://www.factorio.school/view/-OXRxN4v1U8dwIjSO4l4

## 26. hand-fed-batch-assemblers (reference)

![hand-fed-batch-assemblers](2026-11-25_1620_26_hand-fed-batch-assemblers.webp)

- **When:** Wed 2026-11-25 16:20, after Session 31
- **Shows:** Third-party batch of hand-fed assemblers making piercing rounds magazines, with output popups; a Michael Hendricks-style hand-fed batch setup.
- **Note sent with it:** sounds good - and that's part of why i rarely play nilaus as a human: there's so much to do up front to get to where you can build blocks.  But in a worse case - 5 bodies hand crafting / mining  can probably get a block going quickly and not get too bored.

Another factorio player i follow - michael hendricks, will setup a batch assembler setup that he hand feeds like crazy

## 27. first-red-science (in-game)

![first-red-science](2026-11-25_1816_27_first-red-science.webp)

- **When:** Wed 2026-11-25 18:16, after Session 33
- **Shows:** Copper and gear sharing a belt via undergrounds into gear assemblers and a red-science assembler; the setup that made the first red science.
- **Note sent with it:** ahh - they got it right.  gears and copper do share, and the dowstream red science assemblers want copper and gears. 

I went ahead and intervened -shifting the copper to the right line.  It made the first red science. 

While i was watching - power ran out, so their first mission will be restoring power/coal.   Make sure rules allow them to keep power going in the starter base.

Otherwise go ahead, flip the rules and start session 33

## 28. power-line-break (in-game)

![power-line-break](2026-11-25_1820_28_power-line-break.webp)

- **When:** Wed 2026-11-25 18:20, after Session 33
- **Shows:** Dark area showing a power line with a gap between poles, cutting power to the coal miners, and a player character nearby.
- **Note sent with it:** i let reveiwer know why coal stopped - power line break, so the miners weren't running.   will see if they fix it

## 29. workshop-scope (viewer)

![workshop-scope](2026-11-25_1833_29_workshop-scope.png)

- **When:** Wed 2026-11-25 18:33, after Session 33
- **Shows:** Viewer: NN84 workshop block with an assembler row at the bottom and a long belt running north to assemblers in the science block above.
- **Note sent with it:** notes as we're running:

18:32:27ytjohn (web) @lead-a don't connect the workshop to green science, workshop is only for building materials needed to build other blocks
18:32:36lead-a game chat Understood — workshop makes building materials only, hand-fed; no line to green science. The belt I'm laying runs from the stock chest to the science block's circuits-in port (feeds the block, not from the workshop).

## 30. mixed-lanes (in-game)

![mixed-lanes](2026-11-26_0950_30_mixed-lanes.webp)

- **When:** Thu 2026-11-26 09:50, after Session 38
- **Shows:** Science template: red and green assembler rows; the output belt to the labs has red on both lanes and green split onto its own belt.
- **Note sent with it:** we should make templates the first choice - "strongly encouraged"  - but I don't know if we have enough templates for the entire game to make it mandatory.    And areas like miners will have to make compromises.

The other rules make sense, especially limiting new areas.  

Separately - i'm asking lead-b why they broke the science output 

> 09:49:49soawesomejohn @lead-b - why did you pull logistic science packs into its own belt? The templat outputs them on the top of the belt. Now the belt to labs has both lanes full of red and the green is blocked

## 31. mixed-lanes (in-game)

![mixed-lanes](2026-11-26_1749_31_mixed-lanes.webp)

- **When:** Thu 2026-11-26 17:49, after sa-2 session 3
- **Shows:** sa-2 smelter array: splitters at the input put copper ore and coal onto one lane; big poles mixed in; body-5 and body-2 labels overlap.
- **Note sent with it:** checking in game - they got a lot of things right, and a few things wrong - mostly around the connections


* mixed ore on the smelter belts - the input expects coal on one line, copper on the other and the splitters dump onto one line
* the copper mine - they used big poles which are great for long distance haul but not for powering machines
* iron to smelter array - they have almost connected up the bottom part of the smelter, but the belts are setup to bring iron in from the top.  


So this is really more of the "free-hand building mistakes"  we saw before.   

I think power poles is because there isn't enough guidance on when to use which pole type.  Big poles for long lines, medium poles for almost anything else.  The small poles aren't really used once you get to making medium poles (or if you run our of medium and want to use small in a pinch).  Sub-stations come later - mostly used when you need to power a block of densely packed equipment or solar panels. 

I've seen some blueprints will put a combinator with a signal of what's expected on the belt. That requires more research and items; but there might be a simliar approach we can use if we map what is expected.  For sme…

## 32. pole-choice (in-game)

![pole-choice](2026-11-26_1749_32_pole-choice.webp)

- **When:** Thu 2026-11-26 17:49, after sa-2 session 3
- **Shows:** sa-2 copper mine: electric drills on belts powered by a cluster of big electric poles instead of medium poles.
- **Note sent with it:** checking in game - they got a lot of things right, and a few things wrong - mostly around the connections


* mixed ore on the smelter belts - the input expects coal on one line, copper on the other and the splitters dump onto one line
* the copper mine - they used big poles which are great for long distance haul but not for powering machines
* iron to smelter array - they have almost connected up the bottom part of the smelter, but the belts are setup to bring iron in from the top.  


So this is really more of the "free-hand building mistakes"  we saw before.   

I think power poles is because there isn't enough guidance on when to use which pole type.  Big poles for long lines, medium poles for almost anything else.  The small poles aren't really used once you get to making medium poles (or if you run our of medium and want to use small in a pinch).  Sub-stations come later - mostly used when you need to power a block of densely packed equipment or solar panels. 

I've seen some blueprints will put a combinator with a signal of what's expected on the belt. That requires more research and items; but there might be a simliar approach we can use if we map what is expected.  For sme…

## 33. smelter-input-side (in-game)

![smelter-input-side](2026-11-26_1749_33_smelter-input-side.webp)

- **When:** Thu 2026-11-26 17:49, after sa-2 session 3
- **Shows:** sa-2 smelter arrays at left with an iron belt routed from the coal/iron miners; the feed comes in where the smelter expects input from the top.
- **Note sent with it:** checking in game - they got a lot of things right, and a few things wrong - mostly around the connections


* mixed ore on the smelter belts - the input expects coal on one line, copper on the other and the splitters dump onto one line
* the copper mine - they used big poles which are great for long distance haul but not for powering machines
* iron to smelter array - they have almost connected up the bottom part of the smelter, but the belts are setup to bring iron in from the top.  


So this is really more of the "free-hand building mistakes"  we saw before.   

I think power poles is because there isn't enough guidance on when to use which pole type.  Big poles for long lines, medium poles for almost anything else.  The small poles aren't really used once you get to making medium poles (or if you run our of medium and want to use small in a pinch).  Sub-stations come later - mostly used when you need to power a block of densely packed equipment or solar panels. 

I've seen some blueprints will put a combinator with a signal of what's expected on the belt. That requires more research and items; but there might be a simliar approach we can use if we map what is expected.  For sme…

## 34. smelter-input-side (in-game)

![smelter-input-side](2026-11-26_1749_34_smelter-input-side.webp)

- **When:** Thu 2026-11-26 17:49, after sa-2 session 3
- **Shows:** sa-2 wide view: smelter columns, some with red warning icons, a long belt past the crash site to iron drills with yellow warning icons.
- **Note sent with it:** checking in game - they got a lot of things right, and a few things wrong - mostly around the connections


* mixed ore on the smelter belts - the input expects coal on one line, copper on the other and the splitters dump onto one line
* the copper mine - they used big poles which are great for long distance haul but not for powering machines
* iron to smelter array - they have almost connected up the bottom part of the smelter, but the belts are setup to bring iron in from the top.  


So this is really more of the "free-hand building mistakes"  we saw before.   

I think power poles is because there isn't enough guidance on when to use which pole type.  Big poles for long lines, medium poles for almost anything else.  The small poles aren't really used once you get to making medium poles (or if you run our of medium and want to use small in a pinch).  Sub-stations come later - mostly used when you need to power a block of densely packed equipment or solar panels. 

I've seen some blueprints will put a combinator with a signal of what's expected on the belt. That requires more research and items; but there might be a simliar approach we can use if we map what is expected.  For sme…
