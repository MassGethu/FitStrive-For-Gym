"""
The consent wording shown at signup, by version.

Never edit the wording of a version people have already agreed to. To change
it, add a new template, add it below, and raise CURRENT_VERSION: every Consent
row says which version that person saw.
"""

CURRENT_VERSION = 1

TEMPLATES = {
    1: "accounts/consent/v1.html",
}


def current_template():
    return TEMPLATES[CURRENT_VERSION]
