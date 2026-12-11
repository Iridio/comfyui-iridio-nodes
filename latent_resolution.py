"""Exact generation and refining dimensions for supported image profiles."""

import json
from pathlib import Path

from comfy_api.latest import io

CATALOGUE = json.loads(
    (Path(__file__).parent / "web" / "latent_resolution_profiles.json").read_text(encoding="utf-8")
)
NODE_ID = "IridioLatentResolution"
PASS_MODES = ("1 pass", "2 passes")
MIN_SIZE = CATALOGUE["minSize"]
MAX_SIZE = CATALOGUE["maxSize"]


def resolve_dimensions(profile, pass_mode, width, height, refine_width, refine_height):
    if not isinstance(profile, str) or profile not in CATALOGUE["profiles"]:
        raise ValueError("Choose a supported model profile.")
    if pass_mode not in PASS_MODES:
        raise ValueError("Choose 1 pass or 2 passes.")

    grid = CATALOGUE["profiles"][profile]["grid"]
    fields = [("Width", width), ("Height", height)]
    if pass_mode == "2 passes":
        fields.extend((("Refine Width", refine_width), ("Refine Height", refine_height)))
    for label, value in fields:
        if type(value) is not int or not MIN_SIZE <= value <= MAX_SIZE:
            raise ValueError(f"{label} must be a whole number between {MIN_SIZE} and {MAX_SIZE}.")
        if value % grid:
            raise ValueError(f"{label} must be a multiple of {grid} for {profile}.")

    if pass_mode == "1 pass":
        return width, height, width, height
    return width, height, refine_width, refine_height


class LatentResolution(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        profile = CATALOGUE["defaultProfile"]
        aspect = CATALOGUE["profiles"][profile]["aspects"][CATALOGUE["defaultAspect"]]
        width, height = aspect["generationDefault"]
        refine_width, refine_height = aspect["refiningDefault"]

        def dimension(name, default):
            return io.Int.Input(name, default=default, min=MIN_SIZE, max=MAX_SIZE,
                                socketless=True)

        return io.Schema(
            node_id=NODE_ID,
            display_name="Latent Resolution (Iridio)",
            category="Iridio Nodes",
            description="Choose generation and optional refining dimensions for Krea 2.",
            inputs=[
                io.Combo.Input("profile", options=list(CATALOGUE["profiles"]), default=profile,
                               socketless=True),
                io.Combo.Input("pass_mode", options=list(PASS_MODES), default=PASS_MODES[0],
                               socketless=True),
                dimension("width", width),
                dimension("height", height),
                dimension("refine_width", refine_width),
                dimension("refine_height", refine_height),
            ],
            outputs=[
                io.Latent.Output("latent", display_name="LATENT"),
                io.Int.Output("width", display_name="Width"),
                io.Int.Output("height", display_name="Height"),
                io.Int.Output("refine_width", display_name="Refine Width"),
                io.Int.Output("refine_height", display_name="Refine Height"),
            ],
        )

    @classmethod
    def validate_inputs(cls, profile, pass_mode, width, height, refine_width, refine_height):
        try:
            resolve_dimensions(profile, pass_mode, width, height, refine_width, refine_height)
        except ValueError as error:
            return str(error)
        return True

    @classmethod
    def execute(cls, profile, pass_mode, width, height, refine_width, refine_height):
        from nodes import EmptyLatentImage

        dimensions = resolve_dimensions(profile, pass_mode, width, height, refine_width, refine_height)
        (latent,) = EmptyLatentImage().generate(*dimensions[:2], batch_size=1)
        return io.NodeOutput(latent, *dimensions)
