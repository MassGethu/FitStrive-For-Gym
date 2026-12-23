"""
The consent wording shown at signup, by version.

Never edit the wording of a version people have already agreed to. To change
it, add a new template, add it below, and raise CURRENT_VERSION: every Consent
row says which version that person saw.
"""

# 2 (Dec 24) adds the opt-in leaderboard. People who agreed to version 1 aren't
# asked again: they agree on the leaderboard's own join screen, if they join.
CURRENT_VERSION = 2

TEMPLATES = {
    1: "accounts/consent/v1.html",
    2: "accounts/consent/v2.html",
}


def current_template():
    return TEMPLATES[CURRENT_VERSION]
