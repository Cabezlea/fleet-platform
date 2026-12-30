"""Standalone process. Reject interference instead of merging distinct parts."""
import json
import sys
from dataclasses import asdict
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from .step_reader import load_solids, _measure


def inspect(path):
    measured = []
    previous = []
    for solid in load_solids(path):
        properties = _measure(solid)
        box = Bnd_Box()
        BRepBndLib.Add_s(solid, box)
        for index, (other, other_box) in enumerate(previous, 1):
            if box.IsOut(other_box):
                continue
            common = BRepAlgoAPI_Common(solid, other)
            if not common.IsDone() or common.Shape().IsNull():
                raise ValueError("Unable to verify interference")
            volume = GProp_GProps()
            BRepGProp.VolumeProperties_s(common.Shape(), volume)
            if abs(volume.Mass()) > 1e-6:
                return {"collision": [index, len(previous) + 1]}
        previous.append((solid, box))
        measured.append(asdict(properties))
    return {"bodies": measured}


if __name__ == "__main__":
    print(json.dumps(inspect(sys.argv[1]), allow_nan=False))
