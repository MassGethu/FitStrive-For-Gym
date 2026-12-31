"""Business logic for people's accounts (kept out of views, see AGENTS.md)."""

import datetime

from django.utils import timezone

from . import consent
from .models import Consent

# PRD section 2: members under 18 "need a parent's consent, or they sit out the
# pilot". We chose "sit out": India's DPDP Act requires *verifiable* parental
# consent for anyone under 18, and a box the member ticks is not that.
MINIMUM_AGE = 18


def age_on(date_of_birth: datetime.date, today: datetime.date | None = None) -> int:
    today = today or timezone.localdate()
    had_birthday = (today.month, today.day) >= (date_of_birth.month, date_of_birth.day)
    return today.year - date_of_birth.year - (0 if had_birthday else 1)


def is_old_enough(user) -> bool:
    """False only when we know the person is under 18. An unknown birth date
    (possible for trainers created by invite) is checked by the owner in person."""
    if user.date_of_birth is None:
        return True
    return age_on(user.date_of_birth) >= MINIMUM_AGE


def record_consent(user, version=consent.CURRENT_VERSION) -> Consent:
    """Store that `user` agreed to this version of the consent wording, now."""
    return Consent.objects.create(user=user, version=version)
