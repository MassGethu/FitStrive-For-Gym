from django.urls import path

from . import views

app_name = "workouts"

urlpatterns = [
    path("log/", views.today, name="today"),
    path("log/workout/", views.workout, name="workout"),
    path("log/sync/", views.sync, name="sync"),
    path("log/sessions/<int:pk>/", views.session_detail, name="session"),
]
