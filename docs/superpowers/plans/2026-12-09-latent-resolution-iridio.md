# Latent Resolution (Iridio) Implementation Plan

> **For agentic workers:** Use `superpowers:executing-plans` for inline execution or `superpowers:subagent-driven-development` if delegated execution is chosen. Steps use checkboxes for tracking.

**Goal** — Add a ComfyUI node that selects model-specific generation dimensions and optionally supplies exact dimensions to a second latent pass.

**Architecture** — A ComfyUI V3 node validates dimensions and emits the initial latent plus integer outputs. A node-local browser widget renders the approved UI, writes to serializable inputs and reads the same preset catalogue as Python. The existing `Upscale Latent` handles resizing between samplers.

**Tech stack** — Python 3.10+, ComfyUI V3, browser JavaScript and the existing Python and Node.js test tooling. The repository currently declares ComfyUI 0.45.2+ and frontend 1.58.5 as its verified baseline.

**Design reference** — [English mockup updated for the 3:4 default](</Users/alessandro/.codex/generated_images/01a25bcd-6c42-7562-b52d-f2c9094ec734/exec-2cf39662-4163-4676-b8a5-1805de5cc609.png>). The corresponding interaction requirements are captured below so implementation can proceed from this document.

## Global constraints

- Display name `Latent Resolution (Iridio)`, node ID `IridioLatentResolution`, category `Iridio Nodes`.
- All UI labels, tooltips and validation messages in English. Use the existing Iridio accent `#90F208` and rounded, proportional silhouettes for `1:1`, `4:5`, `3:4`, `2:3`, `9:16` and `16:9`.
- The default for a new node is `Krea 2 Raw`, `1 pass`, `3:4`, `912 × 1216` (`1.11 MP`). Selecting this 3:4 preset shows the `1080 × 1440` Instagram Feed target. A restored workflow uses its saved state.
- Generation has aspect buttons and `Custom`. Under `2 passes`, Refining independently offers `Preset` and `Custom`. The four custom controls are directly editable numeric fields with optional stepper arrows. Preset menus select a pair of dimensions.
- Every shipped aspect has four Generation presets and three Refining presets for each Generation preset on profiles that support two passes. Order both menus from smaller to larger and show MP in every option. Show the computed scale in every Refining option. Keep `Custom` independent of the preset counts.
- Show pixel dimensions and decimal megapixels per image, rounded to two decimals. Refining also shows the actual per-side factor, about `1.26×` for `912 × 1216 → 1152 × 1536`. Show separate width and height factors when they differ, with a warning that using `crop=disabled` stretches the latent.
- Treat Instagram sizes as export targets. Show `Instagram Feed` with `1080 × 1440` for `3:4`, the tallest portrait ratio supported for organic photo uploads in the app, and `1080 × 1350` for `4:5`, also supported. For Custom, derive the label from the actual output aspect ratio of the selected last pass. Use only a matching target. [Instagram photo resolution](https://help.instagram.com/1631821640426723) · [3:4 photo support and width limit](https://petapixel.com/2025/05/29/instagram-finally-adds-support-for-34-aspect-ratio-photos/)
- Preserve output names and order across modes. Model-independent frontend styling follows the project's existing theme conventions. No new dependencies, global graph serialization hooks or sampling logic.

## Contracts and implementation decisions

| Area | Planned contract |
|---|---|
| Serializable inputs | `profile`, `pass_mode`, `width`, `height`, `refine_width`, `refine_height`. Save preset/Custom mode, selected ratio and drafts through node-local workflow state. Numeric inputs in submitted API prompts carry the exact effective dimensions. |
| Outputs, in order | `LATENT`, `Width`, `Height`, `Refine Width`, `Refine Height`. The latter four are integers. The latent is for Generation and has batch size 1. |
| One pass | Hide Refining controls and dim their output labels. Internally return the generation dimensions on the refine outputs so a connected native resize keeps the same target size. Existing downstream samplers still execute according to the graph. The toggle controls dimensions and UI. |
| Two passes | Default Refining to a compatible preset, `1152 × 1536` for the default Raw 3:4 generation. Keep each Custom draft per stage when switching modes. Send both refine integers to the native resize and let the graph select interpolation. |
| Custom validation | Accept typed whole-pixel values as drafts. Validate positive integers, supported size bounds and each profile's grid before execution. Show the offending field and the profile requirement, such as `Width must be a multiple of 16 for Krea 2 Raw.` Keep the typed value visible and reject invalid execution. |
| Ratio changes | A model switch preserves the selected aspect where a preset exists and loads the new profile's recommended size for that aspect. Custom dimensions stay visible and are revalidated. When Generation changes aspect, a refining preset follows it. A refining Custom pair stays as entered and reports separate factors if needed. |
| Profile catalogue | Keep separate Raw and Turbo recommendations where their size ranges differ, with shared settings for their 16-pixel grid. Treat the attached workflow as a source of candidate presets. Group additional models only when they share both presets and verified latent behavior. Proposed next candidates are SDXL, FLUX.1 and Qwen Image, with each profile qualified before it appears in the menu. |

## Preset menus for all six aspects

The Krea 2 Raw candidates below all preserve their stated aspect exactly and align both sides to the 16-pixel grid. Bold values mark the initial selection for each aspect. Only `3:4` is the new-node default. The other profile catalogues use the same menu counts with their own dimensions and bounds. These are size choices for verification with the model.

| Aspect | Four Generation presets | Three Refining presets from the default Generation size |
|---|---|---|
| 1:1 | 896 × 896, 960 × 960, **1040 × 1040**, 1216 × 1216 | 1152 × 1152, **1280 × 1280**, 1440 × 1440 |
| 4:5 | 768 × 960, **832 × 1040**, 896 × 1120, 1024 × 1280 | **1088 × 1360**, 1152 × 1440, 1216 × 1520 |
| 3:4 | 768 × 1024, 864 × 1152, **912 × 1216**, 1056 × 1408 | 1104 × 1472, **1152 × 1536**, 1296 × 1728 |
| 2:3 | 704 × 1056, 768 × 1152, **832 × 1248**, 960 × 1440 | 896 × 1344, **960 × 1440**, 1024 × 1536 |
| 9:16 | 432 × 768, 576 × 1024, **720 × 1280**, 864 × 1536 | 864 × 1536, **1008 × 1792**, 1152 × 2048 |
| 16:9 | 768 × 432, 1024 × 576, **1280 × 720**, 1536 × 864 | 1536 × 864, **1792 × 1008**, 2048 × 1152 |

When Generation changes, retain the refining candidates that are larger on both axes and valid for that profile. Fill any empty slots with the next larger sizes on the same aspect and model grid, then sort by size. Keep the existing Refining selection if it is still offered. Otherwise use the marked default if available, or the smallest valid option. Verify the resulting options for every shipped Generation preset and keep all three within the profile's supported bounds before shipping it. A manually entered Generation size or aspect may leave fewer exact matches within those bounds. In that case show the valid matches and leave Refining `Custom` available.

## Review focus

- Native `Upscale Latent` in the installed ComfyUI converts width and height to latent cells with `÷8`. A 16-pixel preset grid alone says nothing about a model's latent scale. Profiles with a different scale, such as FLUX.2, need a separately verified resize path before receiving two-pass support.
- The attachment starts from native `Empty Latent Image` for Krea 2 Raw. Use that as the starting implementation and verify the actual Krea sampler, reshape and native resize path before claiming compatibility.
- Validate the same dimensions in the browser and in Python. Off-grid values, partially edited fields and stale state must never queue a different resolution from the one displayed.
- Check that saved workflows and queued API jobs are independent of later edits, preserve each node's state and retain stable connections through mode changes.
- Keep claims about resolution compatibility distinct from performance and visible detail. Benchmarking the two Clownshark variants is a separate quality exercise.

## Task 1 — Profile catalogue and backend

**Files** — Create `latent_resolution.py`, `web/latent_resolution_profiles.json` and `tests/test_latent_resolution.py`. Modify `__init__.py` to register the new V3 class.

**Interfaces** — `resolve_dimensions(profile, pass_mode, width, height, refine_width, refine_height)` returns four validated pixel integers. V3 `validate_inputs` and `execute` share that validation. The catalogue exposes per-profile stable IDs, grid, supported resize path and ordered per-aspect defaults and presets. It ships with the web files and is read from the same package by Python.

- [ ] Add failing tests for the default outputs, both valid Custom pairs from the mockup, ignored refine drafts in `1 pass`, unknown model/mode, bad integer input, values outside the supported bounds and off-grid Instagram targets `1080 × 1440` and `1080 × 1350` under Krea 2. Add catalogue tests for four distinct Generation presets per aspect, three distinct and strictly larger Refining options for each of those presets, and grid, bounds and aspect for every pair.
- [ ] Implement Raw and Turbo as the first profiles to verify. Start with the Raw candidates above and record the source and verification for every shipped recommendation. Qualify any additional candidate selected for this delivery against model guidance, the core latent constructor and the sampler path.
- [ ] Implement V3 registration and output generation. Delegate to the matching core empty-latent constructor and preserve its metadata. Return the selected generation dimensions alongside that latent.
- [ ] Run `python3 -m unittest discover -s tests -p test_latent_resolution.py` with ComfyUI's Python and core import path. Expect all contract cases to pass. Check that the release package retains the catalogue under `web/`.

## Task 2 — Approved node UI and workflow state

**Files** — Create `web/latent_resolution.js` and `tests/latent_resolution.test.mjs`. Reuse the Iridio V3 extension registration and DOM-widget pattern.

**Interfaces** — The browser consumes the shared catalogue and standard serialized inputs. Pure display calculations take generation and optional refining integer pairs and return MP, axis factors and aspect compatibility. Scope initialization and persistence to the current node instance.

- [ ] Add failing JS assertions that `912 × 1216` displays `1.11 MP`; `912 × 1216 → 1152 × 1536` displays `≈1.26× · 1.77 MP` with a `1080 × 1440` export target; and `896 × 1120 → 1120 × 1280` displays independent factors `W ×1.25 · H ×1.14` and a stretch warning. Cover a temporarily blank field, typed off-grid input, separate Custom drafts for each stage and preset switching across profiles.
- [ ] Verify menu counts, ascending order, MP labels and the refreshed scale factors after choosing each Generation tier. At a Custom size near the upper bound, verify that the UI shows only the valid Refining candidates and still offers `Custom`.
- [ ] Build the node layout from the approved mockup, including its independent Refining switch and inline numeric fields. Update sizes, factors and MP when either stage changes. Serialize an invalid active draft so standard queue validation rejects it instead of submitting the last valid value. For presets with approximate aspect, show the nominal aspect with `≈` and the actual dimensions.
- [ ] Save and reopen a workflow in each mode. Verify model, pass mode, aspect choice, custom values and outgoing wires. Verify duplication creates independent state and reconnecting a dimension output retains the documented value.
- [ ] Run `node --test tests/latent_resolution.test.mjs` and inspect the actual ComfyUI node at normal and reduced canvas zoom. Check keyboard entry, focus and readable validation messages.

## Task 3 — Connected workflow verification and README

**Files** — Extend `tests/comfyui_server.py` only if a test output sink is needed. Add `tests/verify_latent_resolution.py` and update `README.md`.

- [ ] Use the existing isolated CPU server to confirm registration through `/object_info` and queue exact dimensions headlessly. Verify a nonzero synthetic latent reaches the native `Upscale Latent` using the refine outputs and the expected spatial shape. Cover one pass, the 3:4 default with two passes, and the 4:5 preset with two passes. Queue invalid input and verify ComfyUI reports an error without executing the graph. Repeat the valid default case from the UI.
- [ ] On a test ComfyUI instance where the model is already available, verify the real Krea 2 Raw graph with one pass and with `first Clownshark → Upscale Latent → second Clownshark → VAE Decode`. In two passes verify the observed decoded frame matches the refining dimensions. Record the model and frontend versions and distinguish the actual sampler checks from synthetic shape checks. Verify any advertised Turbo or additional profile using its supported graph.
- [ ] Document normal connections, `crop=disabled` for matching ratios, Custom validation, the meaning of the one-pass toggle, and Instagram resize after decode. Use `912 × 1216 → 1152 × 1536 → 1080 × 1440` as the main example.
- [ ] Run the Python and JS regression suites and `git diff --check`. Record what was exercised, any unverified configurations and the list of qualified profiles. Installation and release are separate from implementation acceptance.
