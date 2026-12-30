import hashlib
import math
from .intake import analyze
from decimal import Decimal, DecimalException, ROUND_HALF_UP

from django import forms
from django.core.validators import FileExtensionValidator

from .models import CadEstimate


def inspect_upload(upload):
    bodies, content = analyze(upload)
    return (hashlib.sha256(content).hexdigest(), len(bodies),
            math.fsum(b["volume_mm3"] for b in bodies),
            math.fsum(b["surface_area_mm2"] for b in bodies))


class CadEstimateForm(forms.ModelForm):
    step_file = forms.FileField(label="STEP file", max_length=255,
        validators=[FileExtensionValidator(["step", "stp"])],
        widget=forms.FileInput(attrs={"accept": ".step,.stp"}),
        help_text="For retained files or mixed materials use STEP drawings. Only measurements, filename and file fingerprint are saved.")
    confirmed = forms.BooleanField(label="All solids use the selected material and should be counted separately.")

    class Meta:
        model = CadEstimate
        fields = ("step_file", "material", "purchase", "quantity", "confirmed")

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        material = data["material"]
        purchase = data.get("purchase")
        if not material.density_kg_m3 or material.density_kg_m3 <= 0 or not material.source.strip():
            self.add_error("material", "Record a positive density and its source in Materials first.")
        if purchase:
            if purchase.material_id != material.pk:
                self.add_error("purchase", "Choose a purchase of the selected material.")
            elif purchase.price_per_kg is None:
                self.add_error("purchase", "Record the total purchase mass first or leave purchase blank.")
        if self.errors:
            return data
        estimate = self.instance
        upload = data["step_file"]
        try:
            (estimate.file_sha256, estimate.body_count, estimate.volume_mm3,
             estimate.area_mm2) = inspect_upload(upload)
        except forms.ValidationError as error:
            self.add_error("step_file", error)
            return data
        estimate.filename = upload.name
        estimate.density_kg_m3 = material.density_kg_m3
        estimate.density_source = material.source
        try:
            mass = Decimal(str(estimate.volume_mm3)) * estimate.density_kg_m3 * data["quantity"] / Decimal("1e9")
            estimate.mass_kg = mass.quantize(Decimal("0.000000001"), rounding=ROUND_HALF_UP)
            if not 0 < estimate.mass_kg < Decimal("1e17"):
                raise forms.ValidationError("Mass outside supported precision. Check units and quantity.")
            if purchase:
                estimate.price_per_kg = purchase.price_per_kg.quantize(Decimal("1e-10"), rounding=ROUND_HALF_UP)
                estimate.material_usd = (mass * purchase.price_per_kg).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if estimate.material_usd >= Decimal("1e24"):
                    raise forms.ValidationError("Cost exceeds storage range.")
        except DecimalException:
            raise forms.ValidationError("Check dimensions, density and purchase amounts.")
        return data
