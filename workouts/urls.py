from django.urls import path

from . import views

app_name = "workouts"

urlpatterns = [
    # Member (M1-M7)
    path("log/", views.today, name="today"),
    path("log/workout/", views.workout, name="workout"),
    path("log/past/", views.past, name="past"),
    path("log/sync/", views.sync, name="sync"),
    path("log/history/", views.history, name="history"),
    path("log/sessions/<int:pk>/", views.session_detail, name="session"),
    path("log/sessions/<int:pk>/edit/", views.session_edit, name="session_edit"),
    path("log/sessions/<int:pk>/delete/", views.session_delete, name="session_delete"),
    path("log/sessions/<int:pk>/save-day/", views.session_save_day, name="session_save_day"),
    path("log/progress/", views.progress, name="progress"),
    path("log/score/", views.score, name="score"),
    path("log/score/rank/", views.rank_reveal, name="rank"),
    path("log/score/view/", views.score_view, name="score_view"),
    path("log/score/forget-weight/", views.score_forget_weight, name="score_forget_weight"),
    path("log/leaderboard/", views.leaderboard, name="leaderboard"),
    path("log/leaderboard/leave/", views.leaderboard_leave, name="leaderboard_leave"),
    path("log/my-gym/", views.my_gym, name="my_gym"),
    path("log/program/", views.program, name="program"),
    path("log/exercises/", views.exercise_guide, name="exercise_guide"),
    # Trainer, for one client (T6-T8)
    path("train/clients/<int:user_id>/sessions/<int:pk>/", views.client_session, name="client_session"),
    path("train/clients/<int:user_id>/sessions/<int:pk>/react/", views.client_react, name="client_react"),
    path("train/clients/<int:user_id>/progress/", views.client_progress, name="client_progress"),
    path("train/clients/<int:user_id>/log/", views.client_workout, name="client_workout"),
    path("train/clients/<int:user_id>/log/sync/", views.client_sync, name="client_sync"),
]
