from django.urls import path

from . import views

app_name = "gyms"

urlpatterns = [
    # Members
    path("join/<str:code>/", views.join, name="join"),
    path("join/<str:code>/consent/", views.join_consent, name="join_consent"),
    # Owner. No gym id in these URLs: the gym comes from the logged-in owner.
    path("gym/approvals/", views.approvals, name="approvals"),
    path("gym/approvals/<int:role_id>/approve/", views.approve, name="approve"),
    path("gym/approvals/<int:role_id>/reject/", views.reject, name="reject"),
    path("gym/invite/", views.invite, name="invite"),
    path("gym/invite/toggle/", views.invite_toggle, name="invite_toggle"),
    path("gym/invite/regenerate/", views.invite_regenerate, name="invite_regenerate"),
    path("gym/trainers/", views.trainers, name="trainers"),
]
