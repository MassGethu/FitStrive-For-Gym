"""
Admin for support work: fixing a mistake the owner can't fix on their own
pages. Owners use their own pages, not the admin.
"""

from django.contrib import admin

from .models import Membership, MembershipPlan, NudgeTap, Payment


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin):
    list_display = ("name", "gym", "duration_days", "price", "archived")
    list_filter = ("gym", "archived")


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "gym", "plan", "start_date", "end_date", "price")
    list_filter = ("gym",)
    search_fields = ("user__name", "user__email", "user__phone")
    autocomplete_fields = ("user",)
    inlines = [PaymentInline]


@admin.register(NudgeTap)
class NudgeTapAdmin(admin.ModelAdmin):
    """Read-only: these are the S3 counts (PRD section 1)."""

    list_display = ("membership", "tapped_by", "tapped_at")
    readonly_fields = ("membership", "tapped_by", "tapped_at")

    def has_add_permission(self, request):
        return False
