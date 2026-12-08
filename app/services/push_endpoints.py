from urllib.parse import urlsplit

PUSH_HOSTS = frozenset({"fcm.googleapis.com", "updates.push.services.mozilla.com"})
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com")


def is_supported_push_endpoint(endpoint: str) -> bool:
    if not isinstance(endpoint, str) or not endpoint or len(endpoint) > 4096:
        return False
    if any(character.isspace() or ord(character) < 32 for character in endpoint):
        return False

    try:
        url = urlsplit(endpoint)
        host = url.hostname
        if (
            url.scheme != "https"
            or not host
            or url.netloc.lower() not in {host, f"{host}:443"}
            or not url.path.strip("/")
            or url.fragment
        ):
            return False
    except ValueError:
        return False

    return host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES)
