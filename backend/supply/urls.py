from .portal import portal, CustomerLogin, CustomerLogout
from django.urls import path
from . import views as v

urlpatterns = [
    path("portal/login/", CustomerLogin.as_view(), name="customer-login"),
    path("portal/logout/", CustomerLogout.as_view(), name="customer-logout"),
    path("portal/", portal, name="customer-portal"),
    path("portal/<int:pk>/", portal, name="customer-review"),
    path("stock/", v.inventory, name="inventory"),
    path("stock/ledger/", v.ledger, name="ledger"),
    path("stock/new/<slug:kind>/", v.create, name="stock-create"),
    path("stock/<int:pk>/<slug:kind>/", v.movement, name="movement"),
    path("buy/", v.buying, name="buying"),
    path("buy/<int:pk>/", v.po, name="po"),
    path("buy/<int:pk>/stop/", v.stop, name="stop-po"),
    path("buy/receive/<int:pk>/", v.receive, name="receive"),
    path("billing/", v.billing, name="billing"),
    path("billing/issue/<int:pk>/", v.invoice, name="issue-bill"),
    path("billing/<int:pk>/", v.bill, name="bill"),
    path("billing/<int:pk>/pay/", v.pay, name="pay"),
    path("performance/", v.performance, name="performance"),
]
