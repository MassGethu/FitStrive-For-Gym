"""
The app's navigation, worked out once per page for base.html.

Laptops show all of it as a sidebar. Phones get a bar of tabs at the bottom
(the most used pages) and the same sidebar as a drawer behind "Menu". This only
decides *which* links a person gets, never what they may see: every page still
checks permission itself.
"""

from django.urls import reverse

from core.permissions import active_roles
from gyms.models import GymRole
from gyms.services import pending_requests


# Phone tabs: each role's most used pages, in order: (page, icon in tab_icon.html, short name).
TABS = {
    GymRole.Role.OWNER: (
        ("gyms:approvals", "approvals", "Approvals"),
        ("memberships:members", "people", "Members"),
        ("memberships:expiring", "expiring", "Expiring"),
    ),
    GymRole.Role.TRAINER: (
        ("training:clients", "people", "Clients"),
        ("training:templates", "list", "Templates"),
        ("training:exercises", "library", "Exercises"),
    ),
    GymRole.Role.MEMBER: (
        ("workouts:today", "today", "Today"),
        ("workouts:progress", "progress", "Progress"),
        ("workouts:history", "history", "History"),
    ),
}
TAB_COUNT = 3  # plus Home and Menu: five is the most that fits a small phone


def _tabs(held, links) -> list:
    """Home, then the first page of each role held, then their second, until the bar is full."""
    by_url = {link["url"]: link for link in links}
    ranked = [tab for row in zip(*(TABS[role] for role in TABS if role in held)) for tab in row]
    tabs = []
    for url_name, icon, name in [("core:home", "home", "Home"), *ranked[:TAB_COUNT]]:
        link = by_url[reverse(url_name)]
        link.update(icon=icon, tab=name)
        tabs.append(link)
    return tabs


def _link(label, url_name, badge=None, also=()):
    """`also`: other URL prefixes that belong to this link (a workout page is under History)."""
    return {"label": label, "url": reverse(url_name), "badge": badge, "also": also}


def nav(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}

    # One query for the roles. The owner's gym is picked the same way as
    # core.permissions.owned_gym (earliest active owner role), without asking
    # the database again.
    roles = list(active_roles(user))
    owner_roles = sorted(
        (r for r in roles if r.role == GymRole.Role.OWNER), key=lambda r: (r.started_at, r.pk)
    )
    owner_gym = owner_roles[0].gym if owner_roles else None

    sections = []
    if owner_gym:
        pending = pending_requests(owner_gym).count()
        sections.append({
            "title": owner_gym.name,
            "links": [
                _link("Overview", "core:home"),
                _link("Approvals", "gyms:approvals", badge=pending or None),
                _link("Expiring", "memberships:expiring"),
                _link("Members", "memberships:members"),
                _link("Plans", "memberships:plans"),
                _link("Trainers", "gyms:trainers"),
                _link("Invite link", "gyms:invite"),
            ],
        })
    if any(r.role == GymRole.Role.TRAINER for r in roles):
        sections.append({
            "title": "Training",
            "links": [
                _link("Clients", "training:clients"),
                _link("Templates", "training:templates", also=("/train/starters/",)),
                _link("Exercise library", "training:exercises"),
            ],
        })
    if any(r.role == GymRole.Role.MEMBER for r in roles):
        sections.append({
            "title": "Your training",
            "links": [
                _link("Today", "workouts:today"),
                _link("History", "workouts:history", also=("/log/sessions/",)),
                _link("Progress", "workouts:progress"),
                _link("FitScore", "workouts:score"),
                _link("Leaderboard", "workouts:leaderboard"),
                _link("My program", "workouts:program", also=("/log/plan/",)),
                _link("Exercise guide", "workouts:exercise_guide"),
                _link("My gym", "workouts:my_gym"),
            ],
        })
    if sections and not owner_gym:
        # Owners reach home through "Overview"; everyone else gets a Home link.
        sections[0]["links"].insert(0, _link("Home", "core:home"))

    # Mark the one link for the current page: the longest URL that the path
    # starts with, so /gym/members/7/ lights up "Members". Home ("/") must
    # match exactly, or it would match every page.
    path = request.path
    best, best_len = None, 0
    for section in sections:
        for link in section["links"]:
            for url in (link["url"], *link["also"]):
                hit = path == url if url == "/" else path.startswith(url)
                if hit and (best is None or len(url) > best_len):
                    best, best_len = link, len(url)
    if best:
        best["current"] = True

    # The same link objects, so the tab for the current page is already marked.
    links = [link for section in sections for link in section["links"]]
    tabs = _tabs({r.role for r in roles}, links) if links else []
    return {"nav_sections": sections, "nav_tabs": tabs, "nav_in_menu": best is not None and best not in tabs}
