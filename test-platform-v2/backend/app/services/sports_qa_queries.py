"""Reviewed Test5 read query endpoints, never saves/audits/updates."""

from urllib.parse import urlsplit

READ_POST_URLS = frozenset(
    {
        "https://camel-test5.elelive.cn:443/camel-service/ee/news/list_visible",
        "https://camel-test5.elelive.cn:443/camel-service/ee/search/query",
        "https://camel-test5.elelive.cn:443/camel-service/ee/search/hot",
        "https://camel-test5.elelive.cn:443/camel-service/ee/search/recommend",
        "https://camel-test5.elelive.cn:443/camel-service/ee/sports_live/player/stat",
    }
)


def query_target(url: str) -> str:
    value = urlsplit(url)
    return f"{value.scheme}://{value.hostname}:{value.port or 443}{value.path}"
