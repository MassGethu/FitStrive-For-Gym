from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("gyms.urls")),
    path("", include("memberships.urls")),
    path("", include("training.urls")),
    path("", include("workouts.urls")),
    path("", include("core.urls")),
]
