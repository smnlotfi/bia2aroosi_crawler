from django.contrib import admin

from .models import CrawlJob, RawSalonLink, SalonMatch


class RawSalonLinkInline(admin.TabularInline):
    model = RawSalonLink
    extra = 0
    readonly_fields = ("profile_url", "list_name", "source", "is_scraped", "discovered_at")
    can_delete = False
    show_change_link = True
    max_num = 0


class SalonMatchInline(admin.TabularInline):
    model = SalonMatch
    extra = 0
    readonly_fields = ("bia2aroosi_link", "nobatan_link", "score", "review_status", "created_at")
    can_delete = False
    max_num = 0


@admin.register(CrawlJob)
class CrawlJobAdmin(admin.ModelAdmin):
    list_display = (
        "city_slug",
        "status",
        "link_count",
        "scraped_count",
        "match_count",
        "created_at",
    )
    list_filter = ("status", "city_slug")
    readonly_fields = ("id", "created_at", "updated_at", "error_message")
    inlines = [RawSalonLinkInline, SalonMatchInline]
    actions = ["trigger_crawl"]

    @admin.display(description="Links")
    def link_count(self, obj):
        return obj.raw_links.count()

    @admin.display(description="Scraped")
    def scraped_count(self, obj):
        return obj.raw_links.filter(is_scraped=True).count()

    @admin.display(description="Matches")
    def match_count(self, obj):
        return obj.matches.count()

    @admin.action(description="Start / restart crawl for selected jobs")
    def trigger_crawl(self, request, queryset):
        from apps.crawling.tasks import discover_links_task

        for job in queryset:
            discover_links_task.delay(str(job.id))
        self.message_user(request, f"Queued {queryset.count()} crawl job(s).")


@admin.register(RawSalonLink)
class RawSalonLinkAdmin(admin.ModelAdmin):
    list_display = ("list_name", "source", "profile_url", "is_scraped", "crawl_job", "discovered_at")
    list_filter = ("source", "is_scraped", "crawl_job__city_slug")
    search_fields = ("list_name", "profile_url")
    readonly_fields = ("discovered_at",)


@admin.register(SalonMatch)
class SalonMatchAdmin(admin.ModelAdmin):
    list_display = ("bia2aroosi_link", "nobatan_link", "score", "review_status", "crawl_job")
    list_filter = ("review_status", "crawl_job__city_slug")
    readonly_fields = ("score_breakdown", "created_at")
