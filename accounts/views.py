"""
accounts uses class-based views: Django's login, logout and password reset
are already class-based, so signup follows the same style.
"""

from django.contrib.auth import login
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import FormView

from .forms import SignupForm


class SignupView(FormView):
    template_name = "accounts/signup.html"
    form_class = SignupForm
    success_url = reverse_lazy("core:home")

    def dispatch(self, request, *args, **kwargs):
        # A logged-in person has no reason to sign up again.
        if request.user.is_authenticated:
            return redirect(self.success_url)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        user = form.save()
        # Log the new person straight in, so they don't type the password twice.
        login(self.request, user)
        # TODO(Dec 14, gyms): signing up through a gym invite link also records
        # consent and creates a pending GymRole. That will go in a service
        # function that wraps this in one transaction.
        return super().form_valid(form)
