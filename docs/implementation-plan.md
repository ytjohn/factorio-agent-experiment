# Factorio 2.1 rescue and three-agent support

Approved scope: preserve the mod identity and remote interface style; update to 0.1.4 / Factorio 2.1; support three independent persistent characters; ship a local test ZIP. Spindle/chat are deferred.

1. Preserve original 0.1.3 as a Git baseline. Verify installation and clean archive loading.
2. Add headless scenario regression tests for repeated creation, batch creation, recipe enumeration/configuration, machine inventories, pipe observations, walking, mining, crafting, placement, deletion and save/reload.
3. Observe failing tests, then update inventory enums, recipe categories, pipe neighbours, product probabilities; allocate monotonic IDs from storage, with legacy-save fallback; implement batch creation without resetting existing agents by default. Correct deletion returns and failed-path cleanup.
4. Test release ZIP directly with base and Space Age. Reload a save containing three agents and verify interfaces and IDs.
5. Package ZIP, source, test instructions and provenance. No Factorio binaries distributed.
