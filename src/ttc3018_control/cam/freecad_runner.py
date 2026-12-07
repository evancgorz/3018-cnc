"""FreeCAD-side entry point. Run with the Python bundled with FreeCAD 1.1."""

import json
from pathlib import Path
import sys

import FreeCAD as App
import Part
from Path.Dressup import Tags
from Path.Main import Job
from Path.Op import PocketShape, Profile, Vcarve
from Path.Tool.toolbit import ToolBit


def wire(points, z):
    return Part.makePolygon([App.Vector(x, y, z) for x, y in points])


def face(region, z):
    return Part.Face([wire(region["outer"], z), *(wire(loop, z) for loop in region["holes"])])


def configure(op, tc, stage, clearance):
    op.ToolController = tc
    for name, value in {
        "StartDepth": 0, "FinalDepth": -stage["depth_mm"], "StepDown": stage["stepdown_mm"],
        "SafeHeight": clearance, "ClearanceHeight": clearance,
    }.items():
        op.setExpression(name, None)
        setattr(op, name, value)


def paths(doc, plan, stage):
    mode = stage["mode"]
    depth = stage["depth_mm"]
    model = doc.addObject("Part::Feature", "Workpiece")
    if mode == "profile":
        model.Shape = face(stage["regions"][0], 0).extrude(App.Vector(0, 0, -plan["stock_mm"][2]))
    else:
        z = -depth if mode in ("pocket", "v-pocket") else 0
        model.Shape = Part.makeCompound([face(region, z) for region in stage["regions"]])
    job = Job.Create("Job", [model])
    tc = job.Tools.Group[0]
    if mode == "vcarve":
        tc.Tool = ToolBit.from_shape_id("v-bit.fcstd").attach_to_doc(doc=doc)
        tc.Tool.CuttingEdgeAngle = stage["angle_deg"]
        tc.Tool.TipDiameter = stage["tip_mm"]
    tc.Tool.Diameter = stage.get("planning_diameter_mm", stage["diameter_mm"])
    tc.HorizFeed = f"{stage['feed_mm_min']} mm/min"
    tc.VertFeed = f"{stage['plunge_mm_min']} mm/min"
    clone = job.Model.Group[0]
    clearance = plan["preview_clearance_mm"]
    if mode == "profile":
        # Separate inner and outer contour jobs. Holding tags apply only to the outer contour.
        outer = Profile.Create("OuterProfile", parentJob=job)
        top = [f"Face{i}" for i, face in enumerate(clone.Shape.Faces, 1)
               if abs(face.BoundBox.ZMin) < 1e-8 and abs(face.BoundBox.ZMax) < 1e-8]
        if len(top) != 1:
            raise ValueError("Profile model must have one horizontal top face")
        outer.Base = [(clone, top)]
        outer.OffsetExtra = stage.get("profile_allowance_mm", 0)
        configure(outer, tc, stage, clearance)
        outer.Proxy.execute(outer)
        if stage.get("tabs"):
            tag = Tags.Create(outer)
            tag.Width = stage["tabs"]["width_mm"]
            tag.Height = stage["tabs"]["height_above_final_mm"]
            tag.Positions = [App.Vector(x, y, -depth) for x, y in stage["tabs"]["points"]]
            tag.Proxy.execute(tag)
            if len(tag.Positions) != len(stage["tabs"]["points"]):
                raise RuntimeError("FreeCAD did not retain all requested tabs")
            return model, [tag]
        return model, [outer]
    if mode in ("pocket", "v-pocket"):
        faces = [f"Face{i}" for i in range(1, len(clone.Shape.Faces) + 1)]
        batches = ([name] for name in faces) if mode == "v-pocket" else (faces,)
        operations = []
        for batch in batches:
            op = PocketShape.Create("Pocket", parentJob=job)
            op.Base = [(clone, batch)]
            configure(op, tc, stage, clearance)
            for key, property_name in (
                ("pattern", "ClearingPattern"), ("angle_deg", "ZigZagAngle"),
                ("stepover_percent", "StepOver"), ("min_travel", "MinTravel"),
                ("keep_tool_down", "KeepToolDown"),
            ):
                if key in stage.get("pocket", {}):
                    op.setExpression(property_name, None)
                    setattr(op, property_name, stage["pocket"][key])
            op.Proxy.execute(op)
            operations.append(op)
        return model, operations
    elif mode == "vcarve":
        op = Vcarve.Create("VCarve", parentJob=job)
        op.BaseShapes = [clone]
    else:
        raise ValueError(f"Unsupported FreeCAD operation {mode}")
    configure(op, tc, stage, clearance)
    op.Proxy.execute(op)
    return model, [op]


def main():
    plan = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    output = Path(sys.argv[2])
    results = []
    for index, stage in enumerate(plan["stages"], 1):
        print(f"Generating stage {index}: {stage['name']}", flush=True)
        doc = App.newDocument(f"Stage{index}")
        try:
            model, operations = paths(doc, plan, stage)
            if not model.Shape.isValid():
                raise ValueError(f"Invalid FreeCAD model for {stage['name']}")
            commands = [[command.Name, dict(command.Parameters)]
                        for op in operations for command in op.Path.Commands]
            # FreeCAD stores velocity quantities in mm/s. JSON path evidence uses mm/min.
            for _, parameters in commands:
                if "F" in parameters:
                    parameters["F"] *= 60
            if not any(name in ("G1", "G2", "G3") for name, _ in commands):
                raise ValueError(f"No native CAM path for {stage['name']}")
            Part.export([model], str(output / f"{index:02d}-geometry.step"))
            results.append({"name": stage["name"], "commands": commands})
        finally:
            App.closeDocument(doc.Name)
    (output / "freecad-paths.json").write_text(
        json.dumps({"freecad_version": App.Version(), "stages": results}, allow_nan=False),
        encoding="utf-8",
    )


def post(plan_path, path_file, output):
    import Path as CamPath
    from Path.Post.scripts import grbl_post

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    native = json.loads(path_file.read_text(encoding="utf-8"))
    if native["freecad_version"] != App.Version():
        raise ValueError("Use the same FreeCAD version that produced the preview")
    clearance = plan["preview_clearance_mm"]
    for index, (stage, record) in enumerate(zip(plan["stages"], native["stages"], strict=True), 1):
        doc = App.newDocument(f"Post{index}")
        try:
            obj = doc.addObject("Path::Feature", "ApprovedPath")
            commands = []
            for name, parameters in record["commands"]:
                if name.startswith("("):
                    continue
                if name == "G0":
                    parameters.pop("F", None)
                if name in ("G2", "G3") and parameters.get("K") == 0:
                    parameters.pop("K")
                if "F" in parameters:
                    parameters["F"] /= 60
                if parameters:
                    commands.append(CamPath.Command(name, parameters))
            obj.Path = CamPath.Path(commands)
            pre = rf"G21 G90 G17 G94 G54\nG0 Z{clearance}\nM3 S{stage['spindle_rpm']}"
            end = rf"G0 Z{clearance}\nM5\nM2"
            options = f'--no-header --no-comments --no-show-editor --precision 8 --preamble "{pre}" --postamble "{end}"'
            gcode = grbl_post.export([obj], "-", options)
            if not gcode:
                raise ValueError(f"FreeCAD GRBL post failed for stage {index}")
            (output / f"{index:02d}.nc").write_bytes(gcode.encode("ascii"))
        finally:
            App.closeDocument(doc.Name)


if __name__ == "__main__":
    if sys.argv[1] == "post":
        post(*(Path(value) for value in sys.argv[2:]))
    else:
        main()
