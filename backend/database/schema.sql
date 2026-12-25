CREATE TABLE IF NOT EXISTS materials (
                                         id INTEGER PRIMARY KEY,
                                         name TEXT NOT NULL,
                                         grade TEXT NOT NULL,
                                         density_kg_m3 REAL NOT NULL CHECK (density_kg_m3 > 0),
    UNIQUE (name, grade)
    );

CREATE TABLE IF NOT EXISTS suppliers (
                                         id INTEGER PRIMARY KEY,
                                         name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS material_purchases (
                                                  id INTEGER PRIMARY KEY,
                                                  material_id INTEGER NOT NULL,
                                                  supplier_id INTEGER NOT NULL,

                                                  quantity_grams INTEGER NOT NULL
                                                  CHECK (quantity_grams > 0),
    cost_usd_cents INTEGER NOT NULL
    CHECK (cost_usd_cents >= 0),

    purchase_date TEXT NOT NULL,
    invoice_reference TEXT,

    FOREIGN KEY (material_id) REFERENCES materials(id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
    );