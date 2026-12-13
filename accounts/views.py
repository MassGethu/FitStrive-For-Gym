"""
accounts uses class-based views: the rest of this app is Django's own auth
views, which are classes, so the profile page follows them.
"""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse_lazy
from django.views.generic import UpdateView

from .forms import ProfileForm


class ProfileView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    """PRD section 7: view and edit your own profile. Always the logged-in person: no id in the URL."""

    form_class = ProfileForm
    template_name = "accounts/profile.html"
    success_url = reverse_lazy("accounts:profile")
    success_message = "Profile saved."

    def get_object(self, queryset=None):
        return self.request.user
