from django.urls import path

from . import views
from .models import GymRole

app_name = "gyms"

# The trainer link uses the same views as the member link; only the role differs.
TRAINER = {"role": GymRole.Role.TRAINER}

urlpatterns = [
    # Joining: the member link, then the trainer link
    path("join/<str:code>/", views.join, name="join"),
    path("join/<str:code>/consent/", views.join_consent, name="join_consent"),
    path("join/trainer/<str:code>/", views.join, TRAINER, name="trainer_join"),
    path("join/trainer/<str:code>/consent/", views.join_consent, TRAINER, name="trainer_join_consent"),
    # Owner. No gym id in these URLs: the gym comes from the logged-in owner.
    path("gym/approvals/", views.approvals, name="approvals"),
    path("gym/approvals/<int:role_id>/approve/", views.approve, name="approve"),
    path("gym/approvals/<int:role_id>/approve-trainer/", views.approve_trainer, name="approve_trainer"),
    path("gym/approvals/<int:role_id>/reject/", views.reject, name="reject"),
    path("gym/invite/", views.invite, name="invite"),
    path("gym/invite/toggle/", views.invite_toggle, name="invite_toggle"),
    path("gym/invite/regenerate/", views.invite_regenerate, name="invite_regenerate"),
    path("gym/trainers/", views.trainers, name="trainers"),
    path("gym/trainers/link/toggle/", views.invite_toggle, TRAINER, name="trainer_invite_toggle"),
    path("gym/trainers/link/regenerate/", views.invite_regenerate, TRAINER, name="trainer_invite_regenerate"),
    path("gym/trainers/<int:role_id>/remove/", views.trainer_remove, name="trainer_remove"),
]
