from django.contrib import admin
from django.urls import path

from backend.fleet.review import desk
from backend.fleet import operations

urlpatterns = [
    path("ops/", operations.board, name="operations"),
    path("ops/<int:pk>/", operations.job, name="job"),
    path("review/", desk, name="review-desk"),
    path("review/<int:pk>/", desk, name="bid-review"),
    path("", admin.site.urls),
]
