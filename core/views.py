"""core uses function-based views: it only has small shared pages."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def home(request):
    # Placeholder landing page after login. Later it will send each person to
    # their screen: owner home, trainer view, member logging, or "waiting for
    # approval" (PRD section 3).
    return render(request, "core/home.html")
