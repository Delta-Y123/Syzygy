"""Per-launch permissions. Never persist grants alongside a research run."""
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit


def loopback(url):
    host = urlsplit(url).hostname
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class ConsentRequired(ValueError):
    def __init__(self, scope, destination, description):
        super().__init__(description)
        self.scope = scope
        self.destination = destination


def require(body, scope, destination, description):
    grants = body.get("grants")
    if not isinstance(grants, dict) or grants.get(scope) != destination:
        raise ConsentRequired(scope, destination, description)


@dataclass(frozen=True)
class NetworkPolicy:
    search: bool = False
    download: bool = False
    query: str = ""

    @classmethod
    def for_run(cls, body, base, search, roles):
        if not loopback(base):
            models = "、".join(f"{role} ({spec['model']})" for role, spec in roles.items())
            require(body, "model", base, f"本次运行允许以下角色向该服务发送研究材料吗？\n{models}\n"
                    "包括任务、提示、证明与依赖、文献、角色笔记、暂停摘要及论文。")
        online = body.get("online_search") is True
        query = body.get("search_query", "")
        if not isinstance(query, str) or len(query) > 500:
            raise ValueError("检索词最多 500 个字符。")
        query = query.strip()
        if online:
            route = search["base"] if search else base
            scope = "search:" + query if query else "search"
            require(body, scope, route, "允许文献模型联网检索吗？\n" + (
                f"仅提供指定检索词：{query}" if query else
                "将发送任务、研究问题、文献及阅读上下文。检索服务可将查询交给外部网站。"))
        download = body.get("download_sources") is True
        if download:
            require(body, "download", "https://arxiv.org", "允许按候选文献编号联网下载公开正文和元数据吗？")
        return cls(online, download, query)
