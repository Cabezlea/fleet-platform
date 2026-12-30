import hashlib
import json
import subprocess
import sys
from decimal import Decimal, DecimalException, ROUND_HALF_UP
from pathlib import Path
from tempfile import TemporaryDirectory

from django import forms
from django.core.validators import FileExtensionValidator

from .models import CadEstimate


def inspect_upload(upload):
    if upload.size > 25 * 1024 * 1024:
        raise forms.ValidationError("Select a STEP file up to 25 MiB.")
    digest = hashlib.sha256()
    with TemporaryDirectory() as directory:
        path = Path(directory) / "part.step"
        with path.open("wb") as output:
            for chunk in upload.chunks():
                digest.update(chunk)
                output.write(chunk)
        try:
            result = subprocess.run(
                [sys.executable, "-m", "backend.geometry.measure_upload", str(path)],
                cwd=Path(__file__).resolve().parents[2], timeout=30, check=True,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
            count, volume, area = json.loads(result.stdout.splitlines()[-1])
        except subprocess.TimeoutExpired:
            raise forms.ValidationError("Processing took over 30 seconds. Try a smaller export.")
        except (subprocess.CalledProcessError, ValueError, IndexError):
            raise forms.ValidationError("Could not measure this file. Check the CAD installation and export closed solids only.")
    return digest.hexdigest(), count, volume, area


class CadEstimateForm(forms.ModelForm):
    step_file = forms.FileField(label="STEP file", max_length=255,
        validators=[FileExtensionValidator(["step", "stp"])],
        widget=forms.FileInput(attrs={"accept": ".step,.stp"}),
        help_text="Trusted files up to 25 MiB. Only measurements, filename and file fingerprint are saved.")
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
