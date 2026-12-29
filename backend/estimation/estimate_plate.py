import argparse
import math

from backend.database.material_repository import (
    get_material_pricing
)

from backend.estimation.estimator import (
    calculate_volume,
    calculate_mass,
    calculate_material_cost
)


def main():
    parser = argparse.ArgumentParser(
        description="Calculate plate material costs"
    )

    parser.add_argument("--material-id", type=int, required=True)
    parser.add_argument("--length-mm", type=float, required=True)
    parser.add_argument("--width-mm", type=float, required=True)
    parser.add_argument("--thickness-mm", type=float, required=True)

    args = parser.parse_args()

    dimensions = (
        args.length_mm,
        args.width_mm,
        args.thickness_mm
    )

    if any(not math.isfinite(d) or d <= 0 for d in dimensions):
        parser.error("Dimensions must be positive and finite")

    material = get_material_pricing(args.material_id)

    volume_mm3 = calculate_volume(
        args.length_mm,
        args.width_mm,
        args.thickness_mm
    )

    mass_kg = calculate_mass(
        volume_mm3,
        material.density_kg_m3
    )

    material_cost = calculate_material_cost(
        mass_kg,
        material.price_per_kg
    )

    print(f"Material: {material.name} {material.grade}")
    print(f"Density: {material.density_kg_m3} kg/m³")
    print(f"Price per kg: ${material.price_per_kg:.2f}")
    print(f"Volume: {volume_mm3} mm³")
    print(f"Mass: {mass_kg:.4f} kg")
    print(f"Material cost: ${material_cost:.2f}")


if __name__ == "__main__":
    main()