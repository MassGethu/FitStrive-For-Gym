from django.urls import path

from . import views

app_name = "training"


def editor_urls(kind, base=None):
    """The same editor pages for templates, programs and own plans; `kind` says which."""
    base = base or f"train/{kind}s/<int:pk>/"
    # Members tick several exercises at once; trainers add one with its targets.
    pick = views.own_pick if kind == views.OWN else views.item_pick
    k = {"kind": kind}
    return [
        path(base, views.plan_edit, k, name=kind),
        path(base + "days/add/", views.day_add, k, name=f"{kind}_day_add"),
        path(base + "days/<int:day_id>/", views.day_edit, k, name=f"{kind}_day"),
        path(base + "days/<int:day_id>/move/", views.day_move, k, name=f"{kind}_day_move"),
        path(base + "days/<int:day_id>/add/", pick, k, name=f"{kind}_item_pick"),
        path(base + "days/<int:day_id>/add/<int:exercise_id>/", views.item_add, k, name=f"{kind}_item_add"),
        path(base + "items/<int:item_id>/", views.item_edit, k, name=f"{kind}_item"),
        path(base + "items/<int:item_id>/move/", views.item_move, k, name=f"{kind}_item_move"),
    ]


# Trainer pages, then the member's own-plan pages. No gym id in these URLs: the gym comes from the logged-in
# trainer, and every id is looked up through the permission helpers.
urlpatterns = [
    path("train/", views.clients, name="clients"),
    path("train/clients/<int:user_id>/", views.client_detail, name="client"),
    path("train/clients/<int:user_id>/assign/", views.assign, name="assign"),
    path("train/templates/", views.templates, name="templates"),
    path("train/templates/<int:pk>/delete/", views.template_delete, name="template_delete"),
    path("train/starters/", views.starter_list, name="starters"),
    path("train/starters/<slug:slug>/", views.starter_detail, name="starter"),
    path("train/exercises/", views.exercises, name="exercises"),
    *editor_urls(views.TEMPLATE),
    *editor_urls(views.PROGRAM),
    # Members: their own plan (M10-M12)
    path("log/plan/new/", views.own_new, name="own_new"),
    path("log/plan/new/<slug:slug>/", views.own_starter, name="own_starter"),
    path("log/plan/<int:pk>/use/", views.own_restore, name="own_restore"),
    *editor_urls(views.OWN, base="log/plan/<int:pk>/"),
]
