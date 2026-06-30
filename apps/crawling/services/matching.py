import phonenumbers
from rapidfuzz import fuzz

from apps.core.text_utils import normalize_text
from apps.crawling.models import CrawlJob, RawSalonLink, SalonMatch, Source
from apps.salons.models import SalonProfile

AUTO_MATCH_THRESHOLD = 0.85
REVIEW_THRESHOLD = 0.55


def normalize_phone(raw: str, region="IR") -> str | None:
    if not raw:
        return None
    try:
        num = phonenumbers.parse(raw, region)
        if phonenumbers.is_valid_number(num):
            return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        pass
    return None


def _link_profile_data(link: RawSalonLink) -> dict:
    """Use scraped SalonProfile data when available (approach 2)."""
    try:
        profile = link.profile
        return {
            "name": profile.name or link.list_name,
            "phone": profile.phone or "",
            "address": profile.address or "",
        }
    except SalonProfile.DoesNotExist:
        return {"name": link.list_name, "phone": "", "address": ""}


def score_pair(a: dict, b: dict) -> tuple[float, dict]:
    breakdown = {}

    name_score = (
        fuzz.token_sort_ratio(
            normalize_text(a.get("name", "")),
            normalize_text(b.get("name", "")),
        )
        / 100
    )
    breakdown["name"] = round(name_score, 3)

    phone_a = normalize_phone(a.get("phone", ""))
    phone_b = normalize_phone(b.get("phone", ""))
    phone_score = 1.0 if phone_a and phone_a == phone_b else 0.0
    breakdown["phone"] = phone_score

    addr_score = (
        fuzz.token_set_ratio(
            normalize_text(a.get("address", "")),
            normalize_text(b.get("address", "")),
        )
        / 100
    )
    breakdown["address"] = round(addr_score, 3)

    composite = name_score * 0.30 + phone_score * 0.45 + addr_score * 0.20
    breakdown["composite_pre_geo"] = round(composite, 3)
    return composite, breakdown


def run_matching(crawl_job: CrawlJob):
    bia_links = RawSalonLink.objects.filter(
        crawl_job=crawl_job, source=Source.BIA2AROOSI
    ).select_related("profile")
    nob_links = list(
        RawSalonLink.objects.filter(
            crawl_job=crawl_job, source=Source.NOBATAN
        ).select_related("profile")
    )

    for bia in bia_links:
        bia_data = _link_profile_data(bia)
        best_score, best_match, best_breakdown = 0.0, None, {}

        for nob in nob_links:
            score, breakdown = score_pair(bia_data, _link_profile_data(nob))
            if score > best_score:
                best_score, best_match, best_breakdown = score, nob, breakdown

        if best_score >= AUTO_MATCH_THRESHOLD:
            status = SalonMatch.ReviewStatus.AUTO_MATCHED
        elif best_score >= REVIEW_THRESHOLD:
            status = SalonMatch.ReviewStatus.NEEDS_REVIEW
        else:
            status = SalonMatch.ReviewStatus.NEEDS_REVIEW

        SalonMatch.objects.update_or_create(
            bia2aroosi_link=bia,
            defaults={
                "crawl_job": crawl_job,
                "nobatan_link": best_match if best_score >= REVIEW_THRESHOLD else None,
                "score": best_score,
                "score_breakdown": best_breakdown,
                "review_status": status,
            },
        )
