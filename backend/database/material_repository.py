from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal

from backend.database.connection import get_connection


@dataclass(frozen=True)
class MaterialPricing:
    id: int
    name: str
    grade: str
    density_kg_m3: float
    price_per_kg: Decimal


def get_material_pricing(material_id: int) -> MaterialPricing:
    query = """
        SELECT
            m.id,
            m.name,
            m.grade,
            m.density_kg_m3,
            SUM(p.quantity_grams),
            SUM(p.cost_usd_cents)
        FROM materials m
        LEFT JOIN material_purchases p
            ON m.id = p.material_id
        WHERE m.id = ?
        GROUP BY
            m.id,
            m.name,
            m.grade,
            m.density_kg_m3
    """

    with closing(get_connection()) as connection:
        result = connection.execute(
            query, (material_id,)
        ).fetchone()

    if result is None:
        raise ValueError("Material does not exist")

    id, name, grade, density, total_grams, total_cents = result

    if total_grams is None or total_grams <= 0:
        raise ValueError("No purchase history for this material")

    total_kg = Decimal(total_grams) / Decimal(1000)
    total_usd = Decimal(total_cents) / Decimal(100)

    price_per_kg = total_usd / total_kg

    return MaterialPricing(
        id=id,
        name=name,
        grade=grade,
        density_kg_m3=density,
        price_per_kg=price_per_kg
    )