"""
Django admin is how the gym and its owner are created before the pilot
(PRD section 3, step 1): add the owner as a User, then add a Gym with an
"owner" role for them set to Active.
"""

from django.contrib import admin

from .models import Gym, GymRole


class GymRoleInline(admin.TabularInline):
    model = GymRole
    extra = 1
    autocomplete_fields = ["user"]
    fields = ("user", "role", "status", "created_at", "started_at", "ended_at")
    readonly_fields = ("created_at", "started_at", "ended_at")


@admin.register(Gym)
class GymAdmin(admin.ModelAdmin):
    list_display = ("name", "invite_enabled", "created_at")
    search_fields = ("name",)
    inlines = [GymRoleInline]


@admin.register(GymRole)
class GymRoleAdmin(admin.ModelAdmin):
    list_display = ("user", "gym", "role", "status", "created_at", "started_at", "ended_at")
    list_filter = ("gym", "role", "status")
    search_fields = ("user__email", "user__name")
    autocomplete_fields = ["user"]
