from apps.export.canonical import CanonicalSupplier


def validate_canonical(canonical: CanonicalSupplier) -> list[str]:
    errors: list[str] = []
    if not canonical.display_name:
        errors.append(f"{canonical.source_salon_id}: missing display_name")
    if not canonical.slug:
        errors.append(f"{canonical.source_salon_id}: missing slug")
    if not canonical.phones:
        errors.append(f"{canonical.source_salon_id}: no valid phone")
    if len(canonical.phones) > 5:
        errors.append(f"{canonical.source_salon_id}: too many phones")
    if len(canonical.image_urls) > 30:
        errors.append(f"{canonical.source_salon_id}: too many gallery images")
    return errors


def validate_fixture_records(records: list[dict], media_root) -> list[str]:
    errors: list[str] = []
    file_pks: dict[int, str] = {}
    for record in records:
        if record["model"] == "files.file":
            file_pks[record["pk"]] = record["fields"]["storage_key"]

    for pk, storage_key in file_pks.items():
        path = media_root / storage_key
        if not path.exists():
            errors.append(f"files.file pk={pk}: missing media file {storage_key}")
    return errors
