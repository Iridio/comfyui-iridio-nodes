"""Verify the Iridio inputs, native resize and sampled-like latents on the isolated test server."""

import argparse
import json
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    with urlopen(Request(base + path, data=data, headers=headers), timeout=10) as response:
        return json.load(response)


def wait_for_history(base, job):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        entry = request(base, "/history/" + job).get(job)
        if entry:
            assert entry["status"]["status_str"] == "success", entry["status"]
            return entry["outputs"]
        time.sleep(0.1)
    raise TimeoutError(job)


def graph(profile, mode, width, height, refine_width, refine_height):
    return {
        "1": {"class_type": "IridioLatentResolution", "inputs": {
            "profile": profile, "pass_mode": mode, "width": width, "height": height,
            "refine_width": refine_width, "refine_height": refine_height,
        }},
        "2": {"class_type": "IridioTestLatentProbe", "inputs": {"latent": ["1", 0]}},
        "3": {"class_type": "LatentUpscale", "inputs": {
            "samples": ["2", 0], "upscale_method": "bislerp", "crop": "disabled",
            "width": ["1", 3], "height": ["1", 4],
        }},
        "4": {"class_type": "IridioTestLatentProbe", "inputs": {"latent": ["3", 0]}},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8189")
    base = parser.parse_args().url
    schema = request(base, "/object_info/IridioLatentResolution")["IridioLatentResolution"]
    assert schema["output_name"] == ["LATENT", "Width", "Height", "Refine Width", "Refine Height"]
    request(base, "/iridio-test/run", {})
    for profile, mode, start, target in (
        ("Krea 2 Raw", "1 pass", (912, 1216), (912, 1216)),
        ("Krea 2 Raw", "2 passes", (912, 1216), (1152, 1536)),
        ("Krea 2 Raw", "2 passes", (832, 1040), (1088, 1360)),
        ("Krea 2 Turbo", "2 passes", (912, 1216), (1440, 1920)),
        ("Krea 2 Raw", "1 pass", (1080, 1440), (1080, 1440)),
        ("Krea 2 Turbo", "2 passes", (912, 1216), (1080, 1440)),
    ):
        result = request(base, "/prompt", {"prompt": graph(profile, mode, *start, *target)})
        output = wait_for_history(base, result["prompt_id"])
        assert output["2"]["shape"] == [1, 4, start[1] // 8, start[0] // 8], output
        assert output["4"]["shape"] == [1, 4, 1, target[1] // 8, target[0] // 8], output
        assert abs(output["4"]["mean"][0] - 1) < 1e-5, output
        print(f"PASS {profile} | {mode} | {start} → {target}")

    invalid = graph("Krea 2 Raw", "2 passes", 912, 1216, 1084, 1440)
    try:
        request(base, "/prompt", {"prompt": invalid})
    except HTTPError as error:
        failure = json.load(error)
        assert error.code == 400 and "Refine Width must be a multiple of 8" in json.dumps(failure), failure
        assert not request(base, "/queue")["queue_pending"]
        print("PASS off-grid refining target rejected before execution")
    else:
        raise AssertionError("Off-grid refining target unexpectedly accepted")


if __name__ == "__main__":
    main()
