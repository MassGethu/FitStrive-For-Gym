"""
Django admin for the exercise library: mainly to swap a "how to" video that
was taken down or isn't good. Programs and templates are edited in the app.
"""

from django.contrib import admin

from .models import Exercise


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = ("name", "muscle_group", "equipment", "gym", "video_url")
    list_filter = ("muscle_group", "gym")
    search_fields = ("name",)
    fields = ("name", "muscle_group", "equipment", "gym", "video_url")

    def get_queryset(self, request):
        # Members' private exercises (M11) aren't part of the library.
        return super().get_queryset(request).filter(owner__isnull=True)

    # Starter programs (starters.py) find seeded exercises by name, so renaming
    # or deleting one here would break them. Its video can still be changed.
    def get_readonly_fields(self, request, obj=None):
        return ("name", "gym") if obj and not obj.is_custom else ()

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and (obj is None or obj.is_custom)

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)  # it would skip the check above
        return actions
