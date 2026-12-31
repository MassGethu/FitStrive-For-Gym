"""
The consent wording shown at signup, by version.

Never edit the wording of a version people have already agreed to. To change
it, add a new template under the next free number and point CURRENT_VERSION
(members) or TRAINER_VERSION at it: every Consent row says which version that
person saw. Members and trainers share one list of numbers, so a number alone
says which wording it was.
"""

# 2 (Dec 24) adds the opt-in leaderboard. People who agreed to version 1 aren't
# asked again: they agree on the leaderboard's own join screen, if they join.
CURRENT_VERSION = 2
# 3 (Dec 31) is the first wording for trainers, who join through their own link.
TRAINER_VERSION = 3

TEMPLATES = {
    1: "accounts/consent/v1.html",
    2: "accounts/consent/v2.html",
    3: "accounts/consent/v3_trainer.html",
}


def version_for(role) -> int:
    """`role` is a GymRole.Role; those are plain strings, so accounts needn't import gyms."""
    return TRAINER_VERSION if role == "trainer" else CURRENT_VERSION


def template_for(role) -> str:
    return TEMPLATES[version_for(role)]
