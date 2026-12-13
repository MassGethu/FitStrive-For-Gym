"""
Login, logout, password reset and the trainer "set your password" page reuse
Django's built-in views; we only give them our own templates and the email
login form. Signup happens through a gym's invite link (gyms.views.join).
"""

from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from .forms import EmailLoginForm
from .views import ProfileView

app_name = "accounts"

urlpatterns = [
    # PRD section 7: the person views and edits their own profile.
    path("profile/", ProfileView.as_view(), name="profile"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            authentication_form=EmailLoginForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    # Django 5 only allows logout by POST (a form button), so a link someone
    # sends you can't log you out.
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Password reset, PRD section 3: "Password reset is by email." Four steps:
    # ask for email -> "check your inbox" -> link sets new password -> done.
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="accounts/password_reset_form.html",
            email_template_name="accounts/emails/password_reset.txt",
            subject_template_name="accounts/emails/password_reset_subject.txt",
            success_url=reverse_lazy("accounts:password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "password-reset/sent/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            success_url=reverse_lazy("accounts:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
    # Trainer invites (PRD section 3, step 2). Same token check as a password
    # reset, but worded as "set your password", and it logs the trainer in.
    path(
        "invite/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/invite_set_password.html",
            post_reset_login=True,
            success_url=reverse_lazy("core:home"),
        ),
        name="invite_set_password",
    ),
]
