"""Reuse the depth-aware renderer for V4's actual native FreeCAD paths."""

import argparse
import importlib.util
from pathlib import Path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview", type=Path)
    parser.add_argument("--depth-only", action="store_true")
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("dome_depth_preview", HERE.parent / "v2/render_cut_preview.py")
    renderer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(renderer)
    renderer.PREVIEW = args.preview.resolve()
    renderer.DESIGN_LABEL = "Dome Riders V4"
    if not args.depth_only:
        renderer.main()
    # Matte depth colouring keeps the shallow relief readable and avoids the
    # specular-looking aliasing of the historical copper surface renderer.
    import json
    import numpy as np
    import matplotlib.pyplot as plt
    from matplotlib.colors import LightSource
    folder = args.preview.resolve()
    plan = json.loads((folder / "plan.json").read_text())
    removed = np.load(folder / "removed-depth-mm.npy")
    x = np.arange(removed.shape[1]) * .1
    y = np.arange(removed.shape[0]) * .1
    xx, yy = np.meshgrid(x[::2], y[::2])
    depth = removed[::2, ::2]
    zz = -np.minimum(depth, 3.6)
    fraction = np.clip(depth / .6, 0, 1)[..., None]
    rgb = np.array([.87,.77,.60]) * (1-fraction) + np.array([.60,.40,.22]) * fraction
    rgb[depth >= plan['stock_mm'][2]] = [.18,.14,.10]
    light = LightSource(azdeg=300, altdeg=45).hillshade(zz, vert_exag=.7, dx=.2, dy=.2)
    rgb = np.clip(rgb * (.72 + .28*light[...,None]), 0, 1)
    fig = plt.figure(figsize=(11,9))
    ax = fig.add_subplot(projection='3d', proj_type='ortho')
    ax.plot_surface(xx,yy,zz,facecolors=rgb,rstride=1,cstride=1,linewidth=0,antialiased=False,shade=False)
    ax.set(xlabel='Work X (mm)',ylabel='Work Y (mm)',zlabel='Surface Z (mm)',zlim=(-3.75,.2),title='V4 native-path depth preview · vertical scale exaggerated')
    ax.set_box_aspect((107,116,18))
    ax.view_init(elev=60,azim=-65)
    fig.savefig(folder/'depth-preview.png',dpi=140,bbox_inches='tight')
    plt.close(fig)
