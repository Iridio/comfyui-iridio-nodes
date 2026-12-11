import {app} from '../../scripts/app.js';
import {
    activeDimensions, aspectChanged, initialState, megapixels, ONE_PASS, TWO_PASSES,
    refinementLabel, refiningPresets, resolveExport, switchProfile, validatePair,
} from './latent_resolution_controls.js';

const NODE_ID = 'IridioLatentResolution';
const STATE_KEY = 'iridioLatentResolution';
const INPUTS = ['profile', 'pass_mode', 'width', 'height', 'refine_width', 'refine_height'];
let catalogueRequest;

function loadCatalogue() {
    catalogueRequest ??= fetch(new URL('./latent_resolution_profiles.json', import.meta.url))
        .then(response => {
            if (!response.ok) throw new Error('Could not load Iridio resolution presets.');
            return response.json();
        }).catch(error => {
            catalogueRequest = undefined;
            throw error;
        });
    return catalogueRequest;
}

function element(tag, className = '', text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
}

function button(label, active, onClick) {
    const control = element('button', '', label);
    control.type = 'button';
    control.setAttribute('aria-pressed', String(active));
    control.addEventListener('click', onClick);
    return control;
}

function select(label, onChange) {
    const control = element('select');
    control.setAttribute('aria-label', label);
    control.addEventListener('change', () => onChange(control.value));
    return control;
}

function setOptions(control, options, value) {
    control.replaceChildren(...options.map(([id, label]) => {
        const option = element('option', '', label);
        option.value = id;
        return option;
    }));
    control.value = value;
}

function numericFields(stage, values, onInput) {
    const fields = element('div', 'iridio-lr-fields');
    for (const [index, axis] of ['Width', 'Height'].entries()) {
        const label = element('label', '', axis);
        const field = element('input');
        field.type = 'text';
        field.inputMode = 'numeric';
        field.value = values[index];
        field.setAttribute('aria-label', `${stage} ${axis}`);
        field.addEventListener('input', () => onInput(index, field.value));
        label.append(field);
        fields.append(label);
    }
    return fields;
}

function addStylesheet() {
    if (document.getElementById('iridio-latent-resolution-style')) return;
    const style = element('link');
    style.id = 'iridio-latent-resolution-style';
    style.rel = 'stylesheet';
    style.href = new URL('./latent_resolution.css', import.meta.url).href;
    document.head.append(style);
}

function install(node, catalogue) {
    const widgets = Object.fromEntries(INPUTS.map(name => [name, node.widgets?.find(widget => widget.name === name)]));
    if (Object.values(widgets).some(widget => !widget)) return;

    addStylesheet();
    for (const widget of Object.values(widgets)) widget.hidden = true;

    const panel = element('div', 'iridio-lr');
    const panelWidget = node.addDOMWidget('iridio_latent_resolution', 'iridio_latent_resolution', panel, {
        serialize: false,
        getMinHeight: () => panel.scrollHeight,
        getMaxHeight: () => panel.scrollHeight,
    });

    const readState = () => initialState(catalogue,
        Object.fromEntries(INPUTS.map(name => [name, widgets[name].value])),
        node.properties?.[STATE_KEY]);
    let state = readState();

    function fitPanel() {
        node.setSize([Math.max(360, node.size[0]), node.computeSize()[1]]);
        node.setDirtyCanvas(true, true);
    }

    function sync(generation, refining) {
        const [width, height] = generation;
        const [refine_width, refine_height] = state.passes === TWO_PASSES ? refining : generation;
        const values = {profile: state.profile, pass_mode: state.passes, width, height, refine_width, refine_height};
        for (const name of INPUTS) widgets[name].value = values[name];
        node.properties ??= {};
        node.properties[STATE_KEY] = state;
    }

    function render() {
        const profile = catalogue.profiles[state.profile];
        const row = profile.aspects[state.aspect];
        const profileSelect = select('Model profile', value => {
            switchProfile(catalogue, state, value);
            render();
        });
        setOptions(profileSelect, Object.keys(catalogue.profiles).map(name => [name, name]), state.profile);

        const passControls = element('div', 'iridio-lr-segment');
        passControls.append(...[ONE_PASS, TWO_PASSES].map(mode =>
            button(mode, state.passes === mode, () => {
                if (state.passes === mode) return;
                state.passes = mode;
                render();
            })));

        const ratios = element('div', 'iridio-lr-ratios');
        for (const [ratio, presets] of Object.entries(profile.aspects)) {
            const tile = button(ratio, state.generationMode === 'Preset' && state.aspect === ratio, () => {
                if (state.generationMode === 'Preset' && state.aspect === ratio) return;
                state.generationMode = 'Preset';
                state.aspect = ratio;
                state.generationPreset = presets.generationDefault;
                state.refiningPreset = presets.refiningDefault;
                render();
            });
            const [a, b] = ratio.split(':').map(Number);
            const silhouette = element('span', 'iridio-lr-shape');
            silhouette.style.width = `${25 * a / Math.max(a, b)}px`;
            silhouette.style.height = `${25 * b / Math.max(a, b)}px`;
            silhouette.setAttribute('aria-hidden', 'true');
            tile.prepend(silhouette);
            ratios.append(tile);
        }

        const custom = button('Custom', state.generationMode === 'Custom', () => {
            if (state.generationMode === 'Custom') return;
            state.generationMode = 'Custom';
            render();
        });
        const generation = element('div', 'iridio-lr-row');
        const generationMetric = element('output', 'iridio-lr-metric');
        generationMetric.setAttribute('aria-label', 'Generation megapixels');
        if (state.generationMode === 'Custom') {
            generation.append(numericFields('Generation', state.customGeneration, (i, value) => {
                state.customGeneration[i] = value;
                refresh();
            }));
        } else {
            const size = select('Generation resolution', value => {
                state.generationPreset = row.generation.find(pair => pair.join('×') === value);
                refresh();
            });
            setOptions(size, row.generation.map(pair => [
                pair.join('×'), `${pair.join(' × ')} · ${megapixels(pair)}`,
            ]), state.generationPreset.join('×'));
            generation.append(size);
        }
        generation.append(generationMetric);

        const refineHeading = element('div', 'iridio-lr-row');
        const refineControls = element('div', 'iridio-lr-segment iridio-lr-refine-toggle');
        refineControls.append(...['Preset', 'Custom'].map(mode =>
            button(mode, state.refiningMode === mode, () => {
                if (state.refiningMode === mode) return;
                state.refiningMode = mode;
                render();
            })));
        refineHeading.append(element('strong', '', 'Refining'), refineControls);
        const refineSelect = select('Refining resolution', value => {
            state.refiningPreset = value.split('×').map(Number);
            refresh();
        });
        const refineMetric = element('output', 'iridio-lr-metric iridio-lr-refine-metric');
        refineMetric.setAttribute('aria-label', 'Refining scale and megapixels');
        const exportTarget = element('div', 'iridio-lr-export iridio-lr-row');
        const exportSize = element('span');
        exportTarget.append(element('span', '', 'Instagram Feed'), exportSize);
        const validation = element('div', 'iridio-lr-validation');
        validation.setAttribute('role', 'status');

        panel.replaceChildren(profileSelect, passControls, ratios, custom,
            element('strong', '', 'Generation'), generation);
        if (state.passes === TWO_PASSES) {
            const refineFields = state.refiningMode === 'Preset'
                ? refineSelect
                : numericFields('Refining', state.customRefining, (i, value) => {
                    state.customRefining[i] = value;
                    refresh();
                });
            panel.append(refineHeading, refineFields, refineMetric);
        }
        panel.append(exportTarget, validation);
        refresh();

        function refresh() {
            const {generation, refining} = activeDimensions(catalogue, state);
            const twoPasses = state.passes === TWO_PASSES;
            const generationError = validatePair(catalogue, state.profile, generation);
            const refiningError = twoPasses && !generationError
                ? validatePair(catalogue, state.profile, refining, 'Refine ')
                : '';
            const noRefinePreset = twoPasses && state.refiningMode === 'Preset'
                && !generationError && refining[0] === 0;
            generationMetric.value = generationError ? '' : megapixels(generation);
            refineMetric.value = twoPasses && !generationError && !refiningError
                ? refinementLabel(generation, refining) : '';

            if (twoPasses && state.refiningMode === 'Preset') {
                const choices = refiningPresets(catalogue, profile, generation);
                const options = choices.map(pair => [pair.join('×'),
                    `${pair.join(' × ')} · ${refinementLabel(generation, pair)}`]);
                setOptions(refineSelect, options.length ? options : [['', 'No compatible preset']],
                    options.length ? refining.join('×') : '');
                refineSelect.disabled = !options.length;
                // Keep the effective selection if another generation size also supports it.
                if (options.length) state.refiningPreset = refining;
            }

            const target = generationError || refiningError
                ? undefined : resolveExport(catalogue, twoPasses ? refining : generation);
            exportTarget.hidden = !target;
            exportSize.textContent = target?.join(' × ') ?? '';
            validation.textContent = generationError || (noRefinePreset
                ? 'No larger refining preset fits. Choose Custom to enter dimensions.'
                : refiningError) || (twoPasses && aspectChanged(generation, refining)
                ? 'The aspect ratio changes. Upscale Latent with crop disabled will stretch the image.'
                : '');
            validation.hidden = !validation.textContent;
            sync(generation, refining);
            fitPanel();
        }
    }

    const onConfigure = node.onConfigure;
    node.onConfigure = function (...args) {
        onConfigure?.apply(this, args);
        state = readState();
        render();
    };
    // Size again after the DOM widget is attached and its styles have loaded.
    const style = document.getElementById('iridio-latent-resolution-style');
    style.addEventListener('load', () => {
        if (node.widgets?.includes(panelWidget) && node.graph) fitPanel();
    }, {once: true});
    render();
}

app.registerExtension({
    name: 'Iridio.LatentResolution',
    async nodeCreated(node) {
        if (node.comfyClass !== NODE_ID) return;
        try {
            install(node, await loadCatalogue());
        } catch (error) {
            console.error('Iridio Latent Resolution could not initialize.', error);
        }
    },
});
