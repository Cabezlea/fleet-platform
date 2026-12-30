"""Run native CAD parsing outside the Django process."""
import json
import math
import sys
from .step_reader import read_step


def measure(path):
    bodies = read_step(path)
    return [len(bodies), math.fsum(b.volume_mm3 for b in bodies),
            math.fsum(b.surface_area_mm2 for b in bodies)]


if __name__ == "__main__":
    print(json.dumps(measure(sys.argv[1]), allow_nan=False))
