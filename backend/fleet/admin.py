from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from .models import Customer, Unit, WorkOrder, Part, Labor

admin.site.index_title = "Fleet operations and purchasing"


def history(unit, exclude=None):
    orders = unit.orders.exclude(pk=exclude).prefetch_related("parts", "labor")
    rows = format_html_join("", "<tr><td><a href='{}'>{}</a></td><td>{}</td><td>{}</td>"
        "<td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>", (
        (reverse("admin:fleet_workorder_change", args=[order.pk]), order.reference,
         order.opened, order.get_status_display(), order.repair_code,
         ", ".join(f"{p.description} × {p.quantity:g} {p.unit}" for p in order.parts.all()) or "—",
         order.hours if order.labor.all() else "—", cost_label(order))
        for order in orders))
    if not rows:
        return "No other work orders recorded."
    return format_html("<table><thead><tr><th>Order</th><th>Opened</th><th>Status</th>"
                       "<th>Repair code</th><th>Parts</th><th>Hours</th><th>Recorded direct cost</th>"
                       "</tr></thead><tbody>{}</tbody></table>", rows)


def cost_label(order):
    cost = order.direct_cost
    return f"${cost:,.2f}" if cost is not None else "No costs recorded"


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    search_fields = ("name", "contact", "email")
    list_display = ("name", "contact", "phone", "email")


@admin.register(Unit)
class UnitAdmin(admin.ModelAdmin):
    autocomplete_fields = ("customer",)
    search_fields = ("number", "vin", "customer__name", "make", "model")
    list_display = ("number", "customer", "kind", "vin", "make", "model")
    list_filter = ("kind",)
    list_select_related = ("customer",)

    def get_readonly_fields(self, request, obj=None):
        if not obj:
            return ()
        fields = ["service_history"] if request.user.has_perm("fleet.view_workorder") else []
        if obj.orders.exists():
            fields.append("customer")
        return fields

    def service_history(self, obj):
        return history(obj)


class PartInline(admin.TabularInline):
    model = Part
    extra = 0


class LaborInline(admin.TabularInline):
    model = Labor
    extra = 0
    verbose_name_plural = "Labor entries"


@admin.register(WorkOrder)
class WorkOrderAdmin(admin.ModelAdmin):
    autocomplete_fields = ("unit",)
    raw_id_fields = ("plate_estimate",)
    search_fields = ("reference", "unit__number", "unit__customer__name", "unit__vin", "repair_code", "complaint")
    list_display = ("reference", "unit", "opened", "status", "repair_code", "repeat_flag", "direct_cost_display", "review_link")
    list_filter = ("status", "opened")
    list_select_related = ("unit__customer",)
    inlines = [PartInline, LaborInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("parts", "labor")

    def has_change_permission(self, request, obj=None):
        if obj and (obj.events.exists() or obj.reviews.exists()):
            return False
        return super().has_change_permission(request, obj)

    def get_readonly_fields(self, request, obj=None):
        return ("unit", "repeat_flag", "direct_cost_display", "other_orders") if obj else ()

    @admin.display(description="Prior completed matches")
    def repeat_flag(self, obj):
        count = obj.previous_repairs
        return f"Review repeat ({count})" if count else "—"

    @admin.display(description="Recorded parts + labor")
    def direct_cost_display(self, obj):
        return cost_label(obj)

    @admin.display(description="Bid review")
    def review_link(self, obj):
        return format_html('<a href="{}">Review bid</a>', reverse("bid-review", args=[obj.pk]))

    def other_orders(self, obj):
        return history(obj.unit, obj.pk)
