from django.urls import path

from . import views

app_name = "memberships"

# Owner pages. No gym id in these URLs: the gym comes from the logged-in owner,
# and every id is looked up inside that gym.
urlpatterns = [
    path("gym/plans/", views.plans, name="plans"),
    path("gym/plans/<int:plan_id>/edit/", views.plan_edit, name="plan_edit"),
    path("gym/plans/<int:plan_id>/archive/", views.plan_archive, name="plan_archive"),
    path("gym/members/", views.member_list, name="members"),
    path("gym/members/<int:user_id>/", views.member_detail, name="member"),
    path("gym/members/<int:user_id>/trainer/", views.member_trainer, name="member_trainer"),
    path("gym/members/<int:user_id>/remove/", views.member_remove, name="member_remove"),
    path("gym/members/<int:user_id>/memberships/new/", views.membership_new, name="membership_new"),
    path("gym/memberships/<int:membership_id>/", views.membership_detail, name="membership"),
    path("gym/memberships/<int:membership_id>/whatsapp/", views.nudge, name="nudge"),
    path("gym/expiring/", views.expiring, name="expiring"),
]
