import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';

const catalogue = JSON.parse(await readFile(new URL('../web/latent_resolution_profiles.json', import.meta.url)));
const source = await readFile(new URL('../web/latent_resolution_controls.js', import.meta.url), 'utf8');
const {
    activeDimensions, initialState, megapixels, refinementLabel, refiningPresets,
    resolveExport, switchProfile, validatePair,
} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));

test('renders default metrics and ratios from exact dimensions', () => {
    assert.equal(megapixels([912, 1216]), '1.11 MP');
    assert.equal(refinementLabel([912, 1216], [1152, 1536]), '≈1.26× · 1.77 MP');
    assert.equal(refinementLabel([896, 1120], [1120, 1280]), 'W ×1.25 · H ×1.14 · 1.43 MP');
    assert.deepEqual(resolveExport(catalogue, [1152, 1536]), [1080, 1440]);
    assert.deepEqual(resolveExport(catalogue, [1088, 1360]), [1080, 1350]);
    assert.equal(resolveExport(catalogue, [1008, 1792]), undefined);
});

test('keeps three distinct larger refining choices for every shipped generation preset', () => {
    for (const profile of Object.values(catalogue.profiles)) {
        for (const [ratio, presets] of Object.entries(profile.aspects)) {
            for (const size of presets.generation) {
                const choices = refiningPresets(catalogue, profile, size);
                const [a, b] = ratio.split(':').map(Number);
                assert.equal(choices.length, 3, ratio);
                assert.equal(new Set(choices.map(String)).size, 3);
                assert.deepEqual(choices, [...choices].sort((left, right) => left[0] - right[0]));
                assert.ok(choices.every(([w,h]) => w > size[0] && h > size[1] && w * b === h * a
                    && w % 16 === 0 && h % 16 === 0));
            }
        }
    }
});

test('custom bounds and input validation remain explicit', () => {
    const profile = catalogue.profiles['Krea 2 Raw'];
    assert.equal(validatePair(catalogue, 'Krea 2 Raw', ['', '1216']), 'Width must be a whole number between 64 and 16384.');
    for (const [name, settings] of Object.entries(catalogue.profiles)) {
        assert.equal(validatePair(catalogue, name, ['1080', '1440']), '');
        assert.equal(validatePair(catalogue, name, ['1080', '1350'], 'Refine '),
            `Refine Height must be a multiple of 8 for ${name}.`);
        assert.deepEqual(refiningPresets(catalogue, settings, [2008, 2008]),
            [[2016, 2016], [2032, 2032], [2048, 2048]]);
    }
    assert.deepEqual(refiningPresets(catalogue, profile, [16368, 16368]), [[16384, 16384]]);
    assert.deepEqual(refiningPresets(catalogue, profile, [16384, 16384]), []);
});

test('profile changes refresh presets and keep independent custom drafts', () => {
    const state = initialState(catalogue, {});
    assert.deepEqual(activeDimensions(catalogue, state), {generation: [912, 1216], refining: [1152, 1536]});
    switchProfile(catalogue, state, 'Krea 2 Turbo');
    assert.equal(state.aspect, '3:4');
    assert.deepEqual(activeDimensions(catalogue, state).generation, [1056, 1408]);
    const custom = {
        ...state, generationMode: 'Custom', refiningMode: 'Custom',
        customGeneration: ['896', '1120'], customRefining: ['1216', '1520'],
    };
    switchProfile(catalogue, custom, 'Krea 2 Raw');
    assert.deepEqual(activeDimensions(catalogue, custom), {generation: [896, 1120], refining: [1216, 1520]});
    assert.notEqual(initialState(catalogue, {}, custom).customGeneration, custom.customGeneration);
});

test('keeps exact API refining inputs when a workflow has no Iridio browser state', () => {
    const state = initialState(catalogue, {
        profile: 'Krea 2 Raw', pass_mode: '2 passes',
        width: 912, height: 1216, refine_width: 1008, refine_height: 1344,
    });
    assert.equal(state.refiningMode, 'Custom');
    assert.deepEqual(activeDimensions(catalogue, state).refining, [1008, 1344]);
});
