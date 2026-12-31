from django.contrib import admin
from django.urls import include, path

from backend.fleet.review import desk
from backend.fleet import operations

admin.site.site_url = "/app/"

urlpatterns = [
    path("app/", include("backend.console.urls")),
    path("", include("backend.supply.urls")),
    path("ops/", operations.board, name="operations"),
    path("ops/<int:pk>/", operations.job, name="job"),
    path("review/", desk, name="review-desk"),
    path("review/<int:pk>/", desk, name="bid-review"),
    path("", admin.site.urls),
]
