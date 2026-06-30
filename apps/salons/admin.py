from django.contrib import admin

from .models import Salon, SalonProfile


class SalonProfileInline(admin.TabularInline):
    model = SalonProfile
    extra = 0
    readonly_fields = ("source", "name", "phone", "rating", "scraped_at", "scrape_error")
    can_delete = False


@admin.register(Salon)
class SalonAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "normalized_phone", "profile_count", "updated_at")
    list_filter = ("city",)
    search_fields = ("name", "normalized_phone", "address")
    inlines = [SalonProfileInline]

    @admin.display(description="Profiles")
    def profile_count(self, obj):
        return obj.profiles.count()


@admin.register(SalonProfile)
class SalonProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "source", "phone", "rating", "scraped_at", "salon")
    list_filter = ("source",)
    search_fields = ("name", "phone", "address")
    readonly_fields = ("raw_payload", "scraped_at")
