from decimal import Decimal


def calculate_volume(length_mm: float, width_mm: float,
                     thickness_mm: float) -> float:
    return length_mm * width_mm * thickness_mm


def calculate_mass(volume_mm3: float,
                   density_kg_m3: float) -> float:
    volume_m3 = volume_mm3 / 10**9
    return volume_m3 * density_kg_m3


def calculate_material_cost(mass_kg: float,
                            price_per_kg: Decimal) -> Decimal:
    return Decimal(str(mass_kg)) * price_per_kg


if __name__ == "__main__":
    length_mm = 300
    width_mm = 180
    thickness_mm = 6
    density_kg_m3 = 7850
    price_per_kg = Decimal("3.20")

    volume_mm3 = calculate_volume(
        length_mm, width_mm, thickness_mm
    )

    mass_kg = calculate_mass(
        volume_mm3, density_kg_m3
    )

    material_cost = calculate_material_cost(
        mass_kg, price_per_kg
    )

    print(f"Volume: {volume_mm3} mm³")
    print(f"Mass: {mass_kg:.4f} kg")
    print(f"Material cost: ${material_cost:.2f}")