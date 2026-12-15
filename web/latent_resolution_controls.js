export const ONE_PASS = '1 pass';
export const TWO_PASSES = '2 passes';

const sameSize = (a, b) => a?.[0] === b?.[0] && a?.[1] === b?.[1];
const sameAspect = ([w, h], [x, y]) => w * y === h * x;

function gcd(a, b) {
    while (b) [a, b] = [b, a % b];
    return a;
}

export function asPixels(value) {
    return /^\d+$/.test(String(value)) && Number.isSafeInteger(Number(value)) ? Number(value) : 0;
}

export function validatePair(catalogue, profileName, pair, prefix = '') {
    const {grid} = catalogue.profiles[profileName];
    for (const [index, axis] of ['Width', 'Height'].entries()) {
        const value = asPixels(pair[index]);
        if (value < catalogue.minSize || value > catalogue.maxSize) {
            return `${prefix}${axis} must be a whole number between ${catalogue.minSize} and ${catalogue.maxSize}.`;
        }
        if (value % grid) return `${prefix}${axis} must be a multiple of ${grid} for ${profileName}.`;
    }
    return '';
}

export function megapixels([width, height]) {
    return `${(width * height / 1_000_000).toFixed(2)} MP`;
}

export function refinementLabel(generation, refining) {
    const x = refining[0] / generation[0];
    const y = refining[1] / generation[1];
    const factor = sameAspect(generation, refining)
        ? `≈${x.toFixed(2)}×`
        : `W ×${x.toFixed(2)} · H ×${y.toFixed(2)}`;
    return `${factor} · ${megapixels(refining)}`;
}

export function resolveExport(catalogue, pair) {
    return pair.every(n => n > 0) ? Object.values(catalogue.exports).find(target => sameAspect(target, pair)) : undefined;
}

function aspectFor(profile, pair) {
    if (!pair.every(n => Number.isSafeInteger(n) && n > 0)) return undefined;
    return Object.keys(profile.aspects).find(ratio => sameAspect(pair, ratio.split(':').map(Number)));
}

export function refiningPresets(catalogue, profile, generation) {
    if (!generation.every(n => n >= catalogue.minSize && n <= catalogue.maxSize && n % profile.grid === 0)) return [];

    const [width, height] = generation;
    const aspect = aspectFor(profile, generation);
    const candidates = (profile.aspects[aspect]?.refining ?? []).filter(([w, h]) =>
        w > width && h > height && w <= catalogue.maxSize && h <= catalogue.maxSize);

    // Scale the reduced aspect ratio to the next preset grid point above Custom.
    const scale = gcd(width, height);
    const stepWidth = (width / scale) * profile.presetGrid;
    const stepHeight = (height / scale) * profile.presetGrid;
    const next = Math.floor(scale / profile.presetGrid) + 1;
    for (let w = next * stepWidth, h = next * stepHeight;
        candidates.length < 3 && w <= catalogue.maxSize && h <= catalogue.maxSize;
        w += stepWidth, h += stepHeight) {
        if (!candidates.some(pair => sameSize(pair, [w, h]))) candidates.push([w, h]);
    }
    return candidates.sort((a, b) => a[0] - b[0]);
}

function savedPair(pair, fallback) {
    return Array.isArray(pair) && pair.length === 2 ? pair.map(String) : fallback.map(String);
}

export function initialState(catalogue, values, saved = {}) {
    const profileName = [saved.profile, values.profile, catalogue.defaultProfile]
        .find(name => Object.hasOwn(catalogue.profiles, name));
    const profile = catalogue.profiles[profileName];
    const nativeSize = [values.width, values.height].map(asPixels);
    const nativeRefine = [values.refine_width, values.refine_height].map(asPixels);
    const aspect = Object.hasOwn(profile.aspects, saved.aspect)
        ? saved.aspect
        : aspectFor(profile, nativeSize) ?? catalogue.defaultAspect;
    const row = profile.aspects[aspect];
    const generationPreset = row.generation.find(pair => sameSize(pair, saved.generationPreset ?? nativeSize))
        ?? row.generationDefault;
    const refiningPreset = Array.isArray(saved.refiningPreset) && saved.refiningPreset.length === 2
        ? [...saved.refiningPreset]
        : nativeRefine.every(Boolean) ? nativeRefine : row.refiningDefault;
    const passes = (saved.passes ?? values.pass_mode) === TWO_PASSES ? TWO_PASSES : ONE_PASS;
    const generationMode = saved.generationMode ?? (nativeSize.every(Boolean) && !sameSize(nativeSize, generationPreset)
        ? 'Custom' : 'Preset');
    const customGeneration = savedPair(saved.customGeneration, nativeSize.every(Boolean) ? nativeSize : generationPreset);
    const generation = generationMode === 'Custom' ? customGeneration.map(asPixels) : generationPreset;
    const customNativeRefine = passes === TWO_PASSES && nativeRefine.every(Boolean)
        && !refiningPresets(catalogue, profile, generation).some(pair => sameSize(pair, nativeRefine));
    return {
        profile: profileName,
        passes,
        aspect,
        generationMode,
        refiningMode: saved.refiningMode ?? (customNativeRefine ? 'Custom' : 'Preset'),
        generationPreset,
        refiningPreset,
        customGeneration,
        customRefining: savedPair(saved.customRefining, nativeRefine.every(Boolean) ? nativeRefine : refiningPreset),
    };
}

export function switchProfile(catalogue, state, profile) {
    state.profile = profile;
    const row = catalogue.profiles[profile].aspects[state.aspect];
    state.generationPreset = row.generationDefault;
    state.refiningPreset = row.refiningDefault;
}

export function activeDimensions(catalogue, state) {
    const profile = catalogue.profiles[state.profile];
    const generation = state.generationMode === 'Custom' ? state.customGeneration.map(asPixels) : state.generationPreset;
    const choices = refiningPresets(catalogue, profile, generation);
    const preferred = profile.aspects[aspectFor(profile, generation)]?.refiningDefault;
    const refining = state.refiningMode === 'Custom'
        ? state.customRefining.map(asPixels)
        : choices.find(pair => sameSize(pair, state.refiningPreset))
            ?? choices.find(pair => sameSize(pair, preferred)) ?? choices[0] ?? [0, 0];
    return {generation, refining};
}

export function aspectChanged(generation, refining) {
    return generation.every(Boolean) && refining.every(Boolean) && !sameAspect(generation, refining);
}
