import hashlib
from decimal import Decimal, ROUND_HALF_UP
from django import forms
from django.core.validators import FileExtensionValidator
from django.http import Http404, HttpResponse
from django.urls import path, reverse
from django.utils.html import format_html
from .models import Drawing, Body, FabricationEstimate, CostLine
from .intake import analyze


from django.contrib import admin
from .models import Material, Supplier, Purchase, PlateEstimate, CadEstimate
from .cad_form import CadEstimateForm

admin.site.site_header = "Fleet Platform"
admin.site.index_title = "Purchasing and estimating"


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ("name", "grade", "density_kg_m3", "source")
    search_fields = ("name", "grade")

    def get_readonly_fields(self, request, obj=None):
        if obj and (obj.purchase_set.exists() or obj.cadestimate_set.exists()):
            return ("name", "grade")
        return ()


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ("supplier", "invoice", "line", "purchase_date", "material", "stock",
                    "quantity", "unit", "total", "unit_cost", "kg_cost")
    search_fields = ("supplier__name", "invoice", "stock", "material__grade", "material__name")
    list_filter = ("unit", "purchase_date")
    autocomplete_fields = ("supplier", "material")

    @admin.display(description="Total USD incl. freight")
    def total(self, obj):
        return f"${obj.landed_cost:,.2f}"

    @admin.display(description="USD/unit")
    def unit_cost(self, obj):
        return f"${obj.landed_cost / obj.quantity:,.4f}"

    @admin.display(description="USD/kg")
    def kg_cost(self, obj):
        return f"${obj.price_per_kg:,.4f}" if obj.price_per_kg is not None else "Mass needed"

    def get_readonly_fields(self, request, obj=None):
        if obj and (obj.plateestimate_set.exists() or obj.cadestimate_set.exists() or hasattr(obj, "lot")):
            return tuple(field.name for field in self.model._meta.fields if not field.primary_key)
        return ()


@admin.register(PlateEstimate)
class PlateEstimateAdmin(admin.ModelAdmin):
    list_display = ("created", "purchase", "__str__", "mass_kg", "price_per_kg", "material_usd")
    autocomplete_fields = ("purchase",)
    readonly_fields = ("created", "density_kg_m3", "price_per_kg", "mass_kg", "material_usd")
    fieldsets = [
        ("Rectangular plate", {"fields": ("purchase", "unit", "length", "width", "thickness", "pieces"),
                               "description": "Net material cost only. Excludes waste, cutting, labor and overhead."}),
        ("Calculated at save", {"fields": readonly_fields}),
    ]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CadEstimate)
class CadEstimateAdmin(admin.ModelAdmin):
    list_display = ("created", "filename", "material", "quantity", "body_count", "mass_kg", "material_usd")
    search_fields = ("filename", "material__grade", "purchase__invoice", "file_sha256")
    autocomplete_fields = ("material", "purchase")
    list_select_related = ("material",)

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = CadEstimateForm
        return super().get_form(request, obj, **kwargs)

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return [("Estimate from STEP", {"fields": CadEstimateForm.Meta.fields,
                "description": "Net material only. Excludes waste, machining, labor and markup. Overlapping solids are rejected."})]
        return [(None, {"fields": self.get_readonly_fields(request, obj)})]

    def get_readonly_fields(self, request, obj=None):
        return tuple(f.name for f in self.model._meta.fields if not f.primary_key) if obj else ()

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class DrawingForm(forms.ModelForm):
    upload = forms.FileField(max_length=255, validators=[FileExtensionValidator(["step", "stp"])],
        help_text="Trusted STEP files only. Original files are retained in the private database.")

    class Meta:
        model = Drawing
        fields = ("upload",)

    def clean_upload(self):
        upload = self.cleaned_data["upload"]
        self.bodies, content = analyze(upload)
        self.instance.filename = upload.name
        self.instance.content = content
        self.instance.fingerprint = hashlib.sha256(content).hexdigest()
        return upload


class BodyInline(admin.StackedInline):
    model = Body
    extra = 0
    can_delete = False
    readonly_fields = ("number", "bounding_size_mm", "centroid_mm", "volume_mm3", "surface_area_mm2", "mass_kg")
    fields = readonly_fields + ("material",)
    autocomplete_fields = ("material",)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return bool(obj and not obj.fabricationestimate_set.exists() and super().has_change_permission(request, obj))


@admin.register(Drawing)
class DrawingAdmin(admin.ModelAdmin):
    list_display = ("filename", "id", "created", "download")
    search_fields = ("filename", "fingerprint")
    readonly_fields = ("filename", "fingerprint", "created", "download")

    def get_queryset(self, request):
        return super().get_queryset(request).defer("content")

    def get_form(self, request, obj=None, **kwargs):
        if not obj:
            kwargs["form"] = DrawingForm
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        return self.readonly_fields if obj else ("upload",)

    def get_inlines(self, request, obj):
        return [BodyInline] if obj else []

    def save_model(self, request, obj, form, change):
        if not change:
            super().save_model(request, obj, form, change)
            Body.objects.bulk_create([Body(drawing=obj, number=i, **body)
                                      for i, body in enumerate(form.bodies, 1)])

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        return [path("<int:pk>/source/", self.admin_site.admin_view(self.source),
                     name="drawing_source")] + super().get_urls()

    def download(self, obj):
        return format_html('<a href="{}">Download STEP</a>', reverse("admin:drawing_source", args=[obj.pk]))

    def source(self, request, pk):
        obj = self.get_object(request, str(pk))
        if not obj or not self.has_view_permission(request, obj):
            raise Http404
        response = HttpResponse(bytes(obj.content), content_type="application/octet-stream")
        response["Content-Disposition"] = f'attachment; filename="drawing-{pk}.step"'
        return response


class LineSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        rows = [f.instance for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        total = sum(row.amount for row in rows)
        if total <= 0:
            raise forms.ValidationError("Enter batch costs exceeding any credits.")
        self.instance.total_cost = total
        if self.instance.markup_percent is not None:
            self.instance.selling_price = (total * (1 + self.instance.markup_percent / 100)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)


class CostInline(admin.StackedInline):
    model = CostLine
    formset = LineSet
    extra = 1
    autocomplete_fields = ("supplier",)
    fields = (("category", "supplier"), "specification", ("reference", "valid_until"),
              ("quantity", "unit", "rate_usd"))

    def has_add_permission(self, request, obj=None):
        return not obj and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(FabricationEstimate)
class FabricationAdmin(admin.ModelAdmin):
    list_display = ("description", "order", "created", "copies", "total_cost", "selling_price")
    search_fields = ("description", "order__reference", "lines__reference")
    inlines = (CostInline,)

    def has_add_permission(self, request):
        return super().has_add_permission(request) and request.user.has_perm("purchasing.add_costline")

    autocomplete_fields = ("order", "drawing")
    fields = ("description", "order", "drawing", "copies", "markup_percent",
              "body_snapshot", "total_cost", "selling_price", "created")
    readonly_fields = ("body_snapshot", "total_cost", "selling_price", "created")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
