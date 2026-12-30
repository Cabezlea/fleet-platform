from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from backend.estimation.estimator import (
    calculate_volume, calculate_mass, calculate_material_cost,
)

positive = MinValueValidator(Decimal("0.0001"))
cent = Decimal("0.01")


class Supplier(models.Model):
    name = models.CharField(max_length=160, unique=True, db_collation="nocase")

    def __str__(self):
        return self.name


class Material(models.Model):
    name = models.CharField(max_length=100, help_text="Material family")
    grade = models.CharField(max_length=100, help_text="Include temper or condition if specified")
    density_kg_m3 = models.DecimalField("Density (kg/m³)", max_digits=9, decimal_places=3,
                                       null=True, blank=True, validators=[positive])
    source = models.CharField(max_length=250, blank=True, help_text="Density reference or specification")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["name", "grade"], name="material_grade")]

    def clean(self):
        if self.density_kg_m3 and not self.source:
            raise ValidationError({"source": "Provide the source for this density."})

    def __str__(self):
        return f"{self.name} {self.grade}"


class Purchase(models.Model):
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)
    invoice = models.CharField(max_length=90, db_collation="nocase")
    line = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    purchase_date = models.DateField(default=timezone.localdate)
    material = models.ForeignKey(Material, on_delete=models.PROTECT)
    stock = models.CharField(max_length=240, help_text="Product form, dimensions, finish and supplier part number")
    quantity = models.DecimalField(max_digits=14, decimal_places=4, validators=[positive])
    unit = models.CharField(max_length=12, choices=[
        ("lb", "Pounds"), ("kg", "Kilograms"), ("sheet", "Sheets"), ("each", "Each"),
        ("ft", "Linear feet"), ("ft2", "Square feet"), ("coil", "Coils")])
    total_mass_kg = models.DecimalField("Total line mass (kg)", max_digits=14, decimal_places=4,
        blank=True, null=True, validators=[positive],
        help_text="Optional verified mass of ALL pieces. Leave blank for lb or kg.")
    amount = models.DecimalField("Line cost USD, excluding freight", max_digits=13,
                                 decimal_places=2, validators=[MinValueValidator(cent)])
    freight = models.DecimalField("Freight allocated to this line USD", max_digits=13,
                                  decimal_places=2, default=0, validators=[MinValueValidator(0)])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["supplier", "invoice", "line"],
                                                name="supplier_invoice_line")]
        ordering = ["-purchase_date", "-pk"]

    def clean(self):
        if self.unit in ("lb", "kg") and self.total_mass_kg is not None:
            raise ValidationError({"total_mass_kg": "Weight is already recorded in quantity."})
        if self.unit in ("sheet", "each", "coil") and self.quantity and self.quantity % 1:
            raise ValidationError({"quantity": "Enter a whole number of items."})

    @property
    def landed_cost(self):
        return self.amount + self.freight

    @property
    def price_per_kg(self):
        mass = self.total_mass_kg
        if self.unit == "lb":
            mass = self.quantity * Decimal("0.45359237")
        elif self.unit == "kg":
            mass = self.quantity
        return self.landed_cost / mass if mass else None

    def __str__(self):
        return f"{self.supplier} | {self.invoice} #{self.line} | {self.material} | {self.stock} | {self.purchase_date}"


class PlateEstimate(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT,
        help_text="Select a matching stock specification. Confirm grade and thickness before costing.")
    unit = models.CharField(max_length=2, choices=[("in", "Inches"), ("mm", "Millimeters")])
    length = models.DecimalField(max_digits=12, decimal_places=4, validators=[positive])
    width = models.DecimalField(max_digits=12, decimal_places=4, validators=[positive])
    thickness = models.DecimalField(max_digits=12, decimal_places=4, validators=[positive])
    pieces = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    created = models.DateTimeField(auto_now_add=True)
    density_kg_m3 = models.DecimalField(max_digits=9, decimal_places=3, editable=False)
    price_per_kg = models.DecimalField(max_digits=30, decimal_places=10, editable=False)
    mass_kg = models.DecimalField(max_digits=26, decimal_places=6, editable=False)
    material_usd = models.DecimalField(max_digits=26, decimal_places=2, editable=False)

    def clean(self):
        if not self.purchase_id:
            return
        try:
            purchase = self.purchase
        except Purchase.DoesNotExist:
            return
        if not purchase.material.density_kg_m3 or purchase.price_per_kg is None:
            raise ValidationError({"purchase": "A sourced density and verified line mass are required."})

    def save(self, *args, **kwargs):
        if self._state.adding:
            self.full_clean()
            self.density_kg_m3 = self.purchase.material.density_kg_m3
            self.price_per_kg = self.purchase.price_per_kg.quantize(Decimal("0.0000000001"), rounding=ROUND_HALF_UP)
            scale = Decimal("25.4") if self.unit == "in" else Decimal(1)
            dimensions = [float(value * scale) for value in (self.length, self.width, self.thickness)]
            volume = calculate_volume(*dimensions) * self.pieces
            self.mass_kg = Decimal(str(calculate_mass(volume, float(self.density_kg_m3)))).quantize(Decimal("0.000001"))
            self.material_usd = calculate_material_cost(self.mass_kg, self.price_per_kg).quantize(cent, rounding=ROUND_HALF_UP)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.pieces} × {self.length} × {self.width} × {self.thickness} {self.unit}"


class CadEstimate(models.Model):
    created = models.DateTimeField(auto_now_add=True)
    material = models.ForeignKey(Material, on_delete=models.PROTECT)
    purchase = models.ForeignKey(Purchase, on_delete=models.PROTECT, null=True, blank=True,
        help_text="Optional matching invoice line. Leave empty for a mass-only estimate.")
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)],
        help_text="Number of copies of the complete file.")
    filename = models.CharField(max_length=255, editable=False)
    file_sha256 = models.CharField(max_length=64, editable=False)
    body_count = models.PositiveIntegerField(editable=False)
    volume_mm3 = models.FloatField("Volume per file (mm³)", editable=False)
    area_mm2 = models.FloatField("Surface area per file (mm²)", editable=False)
    density_kg_m3 = models.DecimalField(max_digits=9, decimal_places=3, editable=False)
    density_source = models.CharField(max_length=250, editable=False)
    mass_kg = models.DecimalField("Total net mass (kg)", max_digits=26, decimal_places=9, editable=False)
    price_per_kg = models.DecimalField("USD/kg", max_digits=30, decimal_places=10, null=True, editable=False)
    material_usd = models.DecimalField("Net material cost (USD)", max_digits=26, decimal_places=2,
                                       null=True, editable=False)

    class Meta:
        verbose_name = "CAD estimate"
        ordering = ["-created"]

    def __str__(self):
        return f"{self.quantity} × {self.filename} — {self.material}"
