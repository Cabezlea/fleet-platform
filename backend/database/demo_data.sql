PRAGMA foreign_keys = ON;

BEGIN TRANSACTION;

INSERT INTO materials (name, grade, density_kg_m3)
VALUES
    ('Carbon steel', 'A36', 7850),
    ('Alloy steel', 'A514', 7850),
    ('Aluminum', '6061', 2700),
    ('Stainless steel', '304', 8000)
ON CONFLICT (name, grade) DO NOTHING;


INSERT INTO suppliers (name)
VALUES
    ('Demo Supplier A'),
    ('Demo Supplier B')
ON CONFLICT (name) DO NOTHING;


WITH demo_purchases (
                     grade,
                     supplier_name,
                     quantity_grams,
                     cost_usd_cents,
                     purchase_date,
                     invoice_reference
    ) AS (
    VALUES
        ('A36', 'Demo Supplier A', 100000, 22000,
         '2026-12-01', 'DEMO-001'),

        ('A36', 'Demo Supplier B', 50000, 13000,
         '2026-12-10', 'DEMO-002'),

        ('A36', 'Demo Supplier A', 200000, 42000,
         '2026-12-20', 'DEMO-003'),

        ('A514', 'Demo Supplier A', 100000, 32000,
         '2026-12-20', 'DEMO-004')
)

INSERT INTO material_purchases (
    material_id,
    supplier_id,
    quantity_grams,
    cost_usd_cents,
    purchase_date,
    invoice_reference
)
SELECT
    m.id,
    s.id,
    d.quantity_grams,
    d.cost_usd_cents,
    d.purchase_date,
    d.invoice_reference
FROM demo_purchases d
         JOIN materials m ON m.grade = d.grade
         JOIN suppliers s ON s.name = d.supplier_name
WHERE NOT EXISTS (
    SELECT 1
    FROM material_purchases p
    WHERE p.supplier_id = s.id
      AND p.invoice_reference = d.invoice_reference
);

COMMIT;