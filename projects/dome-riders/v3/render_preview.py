"""Reuse the depth-aware renderer for V3's actual native FreeCAD paths."""

import argparse
import importlib.util
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview", type=Path)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("dome_depth_preview", HERE.parent / "v2/render_cut_preview.py")
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    renderer.PREVIEW = args.preview.resolve()
    renderer.DESIGN_LABEL = "Dome Riders V3"
    renderer.main()
