"""Emails sent by the gyms app. Only trainer invites for now."""

from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def send_trainer_invite(request, invite, gym):
    """
    A new trainer gets a link to set their password. It reuses Django's
    password-reset tokens: the link works once, expires after
    PASSWORD_RESET_TIMEOUT (1 day), and stops working once a password is set.
    Someone with an account already gets a plain "you've been added" email.
    """
    user = invite.user
    context = {"user": user, "gym": gym}
    if invite.needs_password:
        path = reverse(
            "accounts:invite_set_password",
            kwargs={
                "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
                "token": default_token_generator.make_token(user),
            },
        )
        context["link"] = request.build_absolute_uri(path)
        template = "gyms/emails/trainer_invite_new.txt"
    else:
        context["link"] = request.build_absolute_uri(reverse("accounts:login"))
        template = "gyms/emails/trainer_invite_existing.txt"

    send_mail(
        subject=f"You're a trainer at {gym.name} on FitStrive",
        message=render_to_string(template, context),
        from_email=None,  # uses DEFAULT_FROM_EMAIL
        recipient_list=[user.email],
    )
