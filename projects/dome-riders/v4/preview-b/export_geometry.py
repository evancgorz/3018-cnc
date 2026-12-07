import sys,json
from pathlib import Path
import FreeCAD as App
import Part
sys.path.insert(0, sys.argv[1])
from freecad_runner import face
out=Path(sys.argv[2]); plan=json.loads((out/'plan.json').read_text())
for i,stage in enumerate(plan['stages'],1):
 doc=App.newDocument('Geometry'+str(i)); model=doc.addObject('Part::Feature','Workpiece')
 if stage['mode']=='profile': model.Shape=face(stage['regions'][0],0).extrude(App.Vector(0,0,-plan['stock_mm'][2]))
 else: model.Shape=Part.makeCompound([face(r,-stage['depth_mm']) for r in stage['regions']])
 assert model.Shape.isValid()
 Part.export([model],str(out/f'{i:02d}-geometry.step')); App.closeDocument(doc.Name)
