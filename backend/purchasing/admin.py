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
        if obj and (obj.plateestimate_set.exists() or obj.cadestimate_set.exists()):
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
                "description": "Net material only. Excludes waste, machining, labor and markup. Overlapping solids count separately."})]
        return [(None, {"fields": self.get_readonly_fields(request, obj)})]

    def get_readonly_fields(self, request, obj=None):
        return tuple(f.name for f in self.model._meta.fields if not f.primary_key) if obj else ()

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
