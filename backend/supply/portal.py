"""The public-facing view receives a deliberately restricted set of fields."""

from django import forms
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.conf import settings
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from backend.fleet.operations import orders, state, perform
from .models import PortalAccess


class CustomerSignIn(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if (
            user.is_staff
            or user.is_superuser
            or not PortalAccess.objects.filter(user=user, enabled=True).exists()
        ):
            raise ValidationError("Use an active customer portal account.")


class CustomerLogin(LoginView):
    authentication_form = CustomerSignIn
    template_name = "supply/login.html"
    next_page = "/portal/"

    def get_success_url(self):
        return self.next_page


class CustomerLogout(LogoutView):
    next_page = "/portal/login/"


class Reply(forms.Form):
    decision = forms.ChoiceField(
        choices=[
            ("", "Select a response"),
            ("approved", "Approve entire scope"),
            ("declined", "Decline"),
        ]
    )
    evidence = forms.CharField(label="PO or decision note", max_length=220)
    confirmed = forms.BooleanField(
        label="I am authorized to respond for this customer and have reviewed this scope and price."
    )


@never_cache
@login_required(login_url="/portal/login/")
@require_http_methods(["GET", "POST"])
def portal(request, pk=None):
    if request.user.is_staff or request.user.is_superuser:
        raise PermissionDenied
    with transaction.atomic():
        access = (
            PortalAccess.objects.select_for_update().filter(user=request.user, enabled=True).first()
        )
        if not access:
            raise PermissionDenied
        jobs = orders().filter(unit__customer_id=access.customer_id, status="pending")
        if pk:
            jobs = jobs.select_for_update().filter(pk=pk)
        elif request.method == "POST":
            raise Http404
        proposals = []
        for job in jobs:
            current = state(job)
            if current.stage != "pending" or not current.offer or current.expired:
                continue
            offer = current.offer
            proposals.append(
                dict(
                    pk=job.pk,
                    number=offer.data["reference"],
                    unit=offer.data["unit"],
                    scope=offer.note,
                    price=offer.amount,
                    revision=current.latest.number,
                    token=offer.pk,
                )
            )
        if pk and not proposals:
            raise Http404
        reply = Reply(request.POST if request.method == "POST" else None)
        if pk and request.method == "POST":
            if request.POST.get("token") != str(offer.pk):
                return render(request, "supply/portal.html", dict(stale=True), status=409)
            if reply.is_valid():
                data = reply.cleaned_data
                data["contact"] = "Portal user " + request.user.get_username()
                data["evidence"] = f"Proposal {offer.sequence} · " + data["evidence"]
                try:
                    with transaction.atomic():
                        perform(current, request.user, "decision", data)
                    from django.contrib import messages

                    messages.success(request, "Response recorded.")
                    return redirect("/portal/")
                except ValidationError as error:
                    reply.add_error(None, " ".join(error.messages))
    return render(
        request,
        "supply/portal.html",
        dict(
            company=settings.SHOP_NAME,
            customer=access.customer.name,
            proposals=proposals,
            detail=pk,
            form=reply,
        ),
    )
