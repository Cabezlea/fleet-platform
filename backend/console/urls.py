from . import engineering
from django.urls import path
from . import views

urlpatterns = [
    path("drawing/", engineering.upload),
    path("material/", engineering.material),
    path("drawing/<int:pk>/assign/", engineering.assign),
    path("drawing/<int:pk>/batch/", engineering.batch),
    path("", views.shell),
    path("health/", views.health),
    path("data/", views.data),
    path("job/<int:pk>/", views.detail),
    path("reissue/<int:pk>/", views.replacement),
    path("adjust/<int:pk>/", views.correction),
]
