"""Command-line wrapper around Hunyuan3D-2mini (shape only) with the same argv as TripoSR's run.py.

    python hunyuan_run.py <front.png> --output-dir <dir> --model-save-format glb

Run it with the engine's own interpreter and the engine folder as the working directory (that is where `hy3dgen` lives).
Shape only: the texture pipeline needs ~16 GB VRAM, more than a 12 GB card has."""
import argparse
import os
import sys

sys.path.insert(0, os.getcwd())
if os.path.isdir(os.path.join(os.getcwd(), "models")):          # weights live in the engine folder: <engine>/models/tencent/Hunyuan3D-2mini
    os.environ.setdefault("HY3DGEN_MODELS", os.path.join(os.getcwd(), "models"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--model-save-format", default="glb")
    ap.add_argument("--model", default=os.environ.get("CADFABRIC_HUNYUAN_MODEL", "tencent/Hunyuan3D-2mini"))
    ap.add_argument("--subfolder", default=os.environ.get("CADFABRIC_HUNYUAN_SUBFOLDER", "hunyuan3d-dit-v2-mini-turbo"))
    ap.add_argument("--steps", type=int, default=int(os.environ.get("CADFABRIC_HUNYUAN_STEPS", "5")))
    a = ap.parse_args()

    from PIL import Image
    from hy3dgen.rembg import BackgroundRemover
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline

    image = Image.open(a.image).convert("RGBA")
    if image.getchannel("A").getextrema()[0] == 255:          # no transparency yet -> cut the background out
        image = BackgroundRemover()(image.convert("RGB"))
    pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(a.model, subfolder=a.subfolder, use_safetensors=True, device="cuda")
    mesh = pipe(image=image, num_inference_steps=a.steps, octree_resolution=380, num_chunks=20000, generator=None)[0]
    out = os.path.join(a.output_dir, "0")
    os.makedirs(out, exist_ok=True)
    mesh.export(os.path.join(out, "mesh." + ("obj" if a.model_save_format == "obj" else "glb")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
