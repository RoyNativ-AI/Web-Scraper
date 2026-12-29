from fnmatch import fnmatchcase
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

DEFAULT_PORTS = {"http": 80, "https": 443}
TRACKING = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid")
NOT_PAGES = (
    ".7z .avi .bmp .css .csv .dmg .doc .docx .exe .gif .gz .ico .jpeg .jpg .js .json .mov .mp3 .mp4 .pdf "
    ".png .ppt .pptx .rar .svg .tar .tif .tiff .wav .webm .webp .woff .woff2 .xls .xlsx .xml .zip"
)
SKIPPED_ENDINGS = tuple(NOT_PAGES.split())


def normalize(url: str, base: str = "") -> str | None:
    """One spelling for every address, so no page is read twice. None when it is not a web page."""
    try:
        parts = urlsplit(urljoin(base, url.strip()))
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").rstrip(".")
    if parts.scheme not in DEFAULT_PORTS or not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    if port and port != DEFAULT_PORTS[parts.scheme]:
        host = f"{host}:{port}"
    query = parts.query
    if any(name in query for name in TRACKING):
        pairs = parse_qsl(query, keep_blank_values=True)
        query = urlencode([(key, value) for key, value in pairs if not key.startswith(TRACKING)])
    return urlunsplit((parts.scheme, host, parts.path or "/", query, ""))


def origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _site(url: str) -> str:
    return urlsplit(url).netloc.removeprefix("www.")


def is_same_site(url: str, start_url: str) -> bool:
    """The same host, with or without www. A look-alike such as example.com.other.org is another site."""
    return _site(url) == _site(start_url)


def is_wanted(url: str, include: tuple[str, ...], exclude: tuple[str, ...]) -> bool:
    if urlsplit(url).path.lower().endswith(SKIPPED_ENDINGS):
        return False
    if any(fnmatchcase(url, pattern) for pattern in exclude):
        return False
    return not include or any(fnmatchcase(url, pattern) for pattern in include)
