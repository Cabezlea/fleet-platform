from django.contrib import admin
from django.urls import path

from backend.fleet.review import desk

urlpatterns = [
    path("review/", desk, name="review-desk"),
    path("review/<int:pk>/", desk, name="bid-review"),
    path("", admin.site.urls),
]
