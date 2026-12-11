"""Temporary CPU ComfyUI server: only Iridio and a test output, no installation.

Run with COMFYUI_PATH set, using ComfyUI's Python. The queue starts paused;
POST /iridio-test/run releases it. All writable directories are temporary.
"""
import argparse
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import threading

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--port", type=int, default=8189)
options = parser.parse_args()
sys.path.insert(0, os.environ["COMFYUI_PATH"])

from comfy.cli_args import args

temporary = tempfile.TemporaryDirectory(prefix="iridio-comfyui-")
args.cpu = True
args.base_directory = temporary.name
args.disable_assets = True
args.offline = True

import comfyui_frontend_package

args.front_end_root = str(Path(comfyui_frontend_package.__file__).parent / "static")

from aiohttp import web
import torch
from PIL import Image
import folder_paths
from app.assets.manager import NoAssets
from comfy_api.latest import io
import execution
import nodes
from server import PromptServer


class TestPromptOutput(io.ComfyNode):
    RELATIVE_PYTHON_MODULE = "tests.iridio"

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="IridioTestPromptOutput", display_name="Test Prompt Output",
            category="Iridio Tests", is_output_node=True,
            inputs=[io.String.Input("prompt", force_input=True),
                    io.Int.Input("index", force_input=True),
                    io.Int.Input("total", force_input=True)],
            outputs=[io.Image.Output("image")],
        )

    @classmethod
    def execute(cls, prompt, index, total):
        image = torch.full((1, 8, 8, 3), index / 255)
        return io.NodeOutput(image, ui={"prompt": [prompt], "index": [index], "total": [total]})



class TestLatentProbe(io.ComfyNode):
    RELATIVE_PYTHON_MODULE = "tests.iridio"

    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="IridioTestLatentProbe", display_name="Test Latent Probe",
            category="Iridio Tests", is_output_node=True,
            inputs=[io.Latent.Input("latent")],
            outputs=[io.Latent.Output("latent")],
        )

    @classmethod
    def execute(cls, latent):
        samples = latent["samples"]
        # The first probe simulates a sampled latent with one nonzero frame.
        sampled = {**latent, "samples": samples.unsqueeze(2) + 1} if samples.ndim == 4 else latent
        return io.NodeOutput(sampled, ui={"shape": list(samples.shape), "mean": [samples.mean().item()]})


async def main():
    server = PromptServer(asyncio.get_running_loop(), NoAssets(args))
    assert await nodes.load_custom_node(str(Path(__file__).resolve().parents[1]))
    nodes.NODE_CLASS_MAPPINGS["IridioTestPromptOutput"] = TestPromptOutput
    nodes.NODE_CLASS_MAPPINGS["IridioTestLatentProbe"] = TestLatentProbe
    gate = threading.Event()
    steps = [None]
    image_folder = Path(folder_paths.get_input_directory()) / 'iridio-images'
    image_folder.mkdir(parents=True, exist_ok=True)
    image_names = [f'fixture_{i:03d}.png' for i in range(1, 51)]
    for i, name in enumerate(image_names, 1):
        Image.new('RGBA', (8 + i % 3, 9 + i % 2), (i, 0, 0, 128)).save(image_folder / name)

    @server.routes.get('/iridio-test/images')
    async def image_fixture(request):
        return web.json_response({'folder': str(image_folder.resolve()), 'names': image_names})

    @server.routes.post("/iridio-test/run")
    async def run_queue(request):
        steps[0] = int(request.query['count']) if 'count' in request.query else None
        gate.set()
        return web.json_response({"running": True})

    def worker():
        executor = execution.PromptExecutor(
            server, cache_type=execution.CacheType.CLASSIC,
            cache_args={"ram": 0, "ram_inactive": 0},
        )
        while True:
            gate.wait()
            task = server.prompt_queue.get(timeout=0.1)
            if task is None:
                continue
            item, item_id = task
            run = executor.execute(item[2], item[1], item[3], item[4])
            if run is None:  # Older ComfyUI versions store the result on the executor.
                run = executor
            status = execution.PromptQueue.ExecutionStatus(
                status_str="success" if run.success else "error",
                completed=run.success, messages=run.status_messages,
            )
            server.prompt_queue.task_done(item_id, run.history_result, status,
                                          process_item=lambda item: item[:5])
            server.send_sync("executing", {"node": None, "prompt_id": item[1]}, server.client_id)
            if steps[0] is not None:
                steps[0] -= 1
                if steps[0] == 0:
                    gate.clear()

    server.add_routes()
    await server.setup()
    threading.Thread(target=worker, daemon=True).start()
    await server.start("127.0.0.1", options.port)
    print(f"Iridio test server: http://127.0.0.1:{options.port} (queue paused)", flush=True)
    try:
        await server.publish_loop()
    finally:
        await server.client_session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    finally:
        temporary.cleanup()
