import html
import json
import os
import re
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from secrets import token_hex
from urllib.error import URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen


MAX_CROP_PHOTO_BYTES = 4 * 1024 * 1024
_API_URL = "https://commons.wikimedia.org/w/api.php"
_WIKIMEDIA_HOSTS = {"commons.wikimedia.org", "thumb.wikimedia.org", "upload.wikimedia.org"}
_IMAGE_TYPES = {
    "image/jpeg": ("jpg", lambda data: data.startswith(b"\xff\xd8\xff")),
    "image/png": ("png", lambda data: data.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/webp": (
        "webp",
        lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    ),
}


class CropPhotoLookupError(Exception):
    pass


class CropPhotoValidationError(Exception):
    pass


@dataclass(frozen=True)
class CropPhoto:
    filename: str
    attribution: str
    license: str
    source_url: str | None


def fetch_crop_photo(crop_name: str, crop_id: int, image_dir: Path) -> CropPhoto:
    query = urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": f"filetype:bitmap {crop_name} crop",
        "gsrnamespace": 6,
        "gsrlimit": 10,
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 900,
        "format": "json",
    })
    api_url = f"{_API_URL}?{query}"
    try:
        content_type, body = _read_url(
            api_url, _WIKIMEDIA_HOSTS, 2 * 1024 * 1024, timeout=5
        )
        if content_type != "application/json":
            raise CropPhotoLookupError("Wikimedia Commons returned an unexpected response.")
        result = json.loads(body)
    except (CropPhotoLookupError, json.JSONDecodeError, UnicodeDecodeError) as error:
        raise CropPhotoLookupError("Wikimedia Commons search failed.") from error

    if not isinstance(result, dict):
        raise CropPhotoLookupError("Wikimedia Commons returned invalid search results.")
    query_result = result.get("query")
    pages = query_result.get("pages") if isinstance(query_result, dict) else None
    if not isinstance(pages, dict):
        raise CropPhotoLookupError("Wikimedia Commons returned invalid search results.")
    candidates = [page for page in pages.values() if isinstance(page, dict)]
    candidates.sort(key=lambda page: (
        page.get("index") if isinstance(page.get("index"), int) else 0
    ))
    image_attempts = 0
    for page in candidates:
        image_info_list = page.get("imageinfo")
        if not isinstance(image_info_list, list) or not image_info_list:
            continue
        image_info = image_info_list[0]
        if not isinstance(image_info, dict):
            continue
        metadata = image_info.get("extmetadata")
        if not isinstance(metadata, dict):
            continue
        license_name = _metadata_text(metadata, "LicenseShortName")
        artist = _metadata_text(metadata, "Artist")
        thumbnail_url = image_info.get("thumburl", "")
        title = page.get("title")
        if (
            not _is_allowed_license(license_name)
            or not isinstance(thumbnail_url, str)
            or not thumbnail_url
            or not artist
            or not isinstance(title, str)
            or not title
        ):
            continue
        if not _is_wikimedia_url(thumbnail_url):
            continue
        if image_attempts >= 3:
            break
        image_attempts += 1

        try:
            mime_type, image_data = _read_url(
                thumbnail_url, {"thumb.wikimedia.org", "upload.wikimedia.org"},
                MAX_CROP_PHOTO_BYTES, timeout=4,
            )
        except CropPhotoLookupError:
            continue
        image_format = _IMAGE_TYPES.get(mime_type)
        if image_format is None or not image_format[1](image_data):
            continue

        filename = _save_image(image_data, image_format[0], crop_id, image_dir)
        source_url = f"https://commons.wikimedia.org/wiki/{quote(title.replace(' ', '_'), safe=':_()')}"
        return CropPhoto(filename, artist, license_name, source_url)

    raise CropPhotoLookupError("No matching image with a suitable license was found.")


def store_uploaded_crop_photo(file_storage, crop_id: int, image_dir: Path) -> CropPhoto:
    try:
        image_data = file_storage.stream.read(MAX_CROP_PHOTO_BYTES + 1)
    except OSError as error:
        raise CropPhotoValidationError("Could not read the uploaded image.") from error
    if len(image_data) > MAX_CROP_PHOTO_BYTES:
        raise CropPhotoValidationError("Image must be 4 MB or smaller.")

    image_format = _IMAGE_TYPES.get(file_storage.mimetype)
    if image_format is None or not image_format[1](image_data):
        raise CropPhotoValidationError("Upload a valid JPG, PNG, or WebP image.")

    filename = _save_image(image_data, image_format[0], crop_id, image_dir)
    return CropPhoto(filename, "Uploaded by an administrator", "Administrator-provided", None)


def remove_crop_photo(filename: str, image_dir: Path) -> None:
    if Path(filename).name != filename:
        raise ValueError("Invalid crop photo filename.")
    (image_dir / filename).unlink(missing_ok=True)


def _read_url(
    url: str,
    allowed_hosts: set[str],
    max_bytes: int,
    timeout: int = 8,
) -> tuple[str, bytes]:
    try:
        request = Request(
            url,
            headers={"User-Agent": "CropPriceAdvisory/1.0 (https://github.com/alexandratahum/crops-forecast)"},
        )
        with urlopen(request, timeout=timeout) as response:
            final_url = urlparse(response.geturl())
            if final_url.scheme != "https" or final_url.hostname not in allowed_hosts:
                raise CropPhotoLookupError("The image source redirected to an untrusted host.")
            content_type = response.headers.get_content_type()
            body = response.read(max_bytes + 1)
    except (URLError, TimeoutError, HTTPException, OSError, ValueError) as error:
        raise CropPhotoLookupError("The image source is temporarily unavailable.") from error

    if len(body) > max_bytes:
        raise CropPhotoLookupError("The image source returned a file that is too large.")
    return content_type, body


def _is_wikimedia_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and parsed.hostname in _WIKIMEDIA_HOSTS


def _is_allowed_license(license_name: str) -> bool:
    normalized = license_name.upper()
    if "NC" in normalized or "ND" in normalized:
        return False
    return normalized.startswith(("CC BY", "CC0", "PUBLIC DOMAIN", "PDM", "PD-"))


def _plain_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    without_tags = re.sub(r"<[^>]*>", " ", html.unescape(value))
    return " ".join(without_tags.split())


def _metadata_text(metadata: dict, key: str) -> str:
    entry = metadata.get(key)
    if not isinstance(entry, dict):
        return ""
    return _plain_text(entry.get("value"))


def _save_image(image_data: bytes, extension: str, crop_id: int, image_dir: Path) -> str:
    image_dir.mkdir(parents=True, exist_ok=True)
    filename = f"crop-{crop_id}-{token_hex(8)}.{extension}"
    destination = image_dir / filename
    temporary = image_dir / f".{filename}.tmp"
    try:
        with temporary.open("xb") as image_file:
            image_file.write(image_data)
        os.replace(temporary, destination)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    return filename
