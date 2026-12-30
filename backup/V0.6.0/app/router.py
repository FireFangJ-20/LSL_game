"""HTTP 路由核心：统一处理版本校验、登录鉴权与请求上下文。

开发新接口时只需要：
  1. 写一个处理函数 handler(ctx) -> dict 或 (status, dict)
  2. 调用 router.add(method, path, handler, auth=True/False)
默认所有接口都会自动执行版本校验；auth=True 时自动校验 Bearer Token 并把用户名放入 ctx.username。
"""

import hmac
import json

from .config import VERSION, VERSION_CODE
from .errors import ApiError


class RequestContext:
    """传给接口处理函数的请求上下文（与具体 HTTP 服务器实现解耦）。"""

    def __init__(self, method, path, query, headers, raw_body=b"", client_ip=""):
        self.method = method
        self.path = path
        self.query = query or {}
        self.headers = headers or {}       # 已统一转为小写键
        self.raw_body = raw_body
        self.client_ip = client_ip         # TCP 对端 IP（用于 IP 维度限流，不信任请求头）
        self.username = ""                 # auth=True 时由 Router 注入
        self.token = ""                    # auth=True 时由 Router 注入
        self._json_cache = None

    def json(self):
        """解析 JSON 对象请求体；格式错误时抛出 400 ApiError。"""
        if self._json_cache is not None:
            return self._json_cache
        if not self.raw_body:
            raise ApiError(400, "EMPTY_BODY", "请求内容不能为空")
        try:
            data = json.loads(self.raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "BAD_JSON", "请求内容不是合法的 JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "BAD_JSON", "请求内容格式不正确")
        self._json_cache = data
        return data

    def header(self, name, default=""):
        return self.headers.get(name.lower(), default)


class Route:
    def __init__(self, method, path, handler, auth=False, version=True):
        self.method = method
        self.path = path
        self.handler = handler
        self.auth = bool(auth)
        self.version = bool(version)


class Router:
    def __init__(self, sessions, on_auth=None):
        self.sessions = sessions
        self.on_auth = on_auth
        self._routes = {}

    def add(self, method, path, handler, *, auth=False, version=True):
        """注册接口。

        method:  "GET" / "POST"
        path:    完整路径，如 "/api/market/state"
        handler: 处理函数，接收 RequestContext，返回 dict 或 (status, dict)
        auth:    是否要求登录（Authorization: Bearer <token>）
        version: 是否执行版本校验（默认 True；只有 /api/health 设为 False）
        """
        key = (method.upper(), path)
        if key in self._routes:
            raise ValueError("duplicate route: {} {}".format(*key))
        self._routes[key] = Route(key[0], path, handler, auth=auth, version=version)

    def routes(self):
        return sorted(self._routes.values(), key=lambda r: (r.path, r.method))

    def dispatch(self, method, path, query=None, headers=None, raw_body=b"", client_ip=""):
        method = method.upper()
        route = self._routes.get((method, path))
        if route is None:
            raise ApiError(404, "NOT_FOUND", "接口不存在")

        norm_headers = {str(k).lower(): v for k, v in (headers or {}).items()}
        ctx = RequestContext(method, path, query, norm_headers, raw_body, client_ip=client_ip)

        if route.version:
            self._check_version(ctx)
        if route.auth:
            token = self._extract_token(ctx)
            username = self.sessions.username_for(token)
            if not username:
                raise ApiError(401, "UNAUTHORIZED", "登录已过期，请重新登录")
            ctx.token = token
            ctx.username = username
            if self.on_auth is not None:
                self.on_auth(username)

        result = route.handler(ctx)
        if isinstance(result, tuple):
            return result
        return 200, result

    # ---------- 内部校验 ----------
    @staticmethod
    def _extract_token(ctx):
        header = ctx.header("authorization")
        if not header.startswith("Bearer "):
            return ""
        return header[7:].strip()

    @staticmethod
    def _check_version(ctx):
        version = str(ctx.header("x-lsl-version") or "").strip()
        code = str(ctx.header("x-lsl-code") or "").strip()
        ok = version == VERSION and hmac.compare_digest(code.encode("utf-8"), VERSION_CODE.encode("utf-8"))
        if not ok:
            raise ApiError(
                426,
                "VERSION_OUTDATED",
                "客户端版本校验失败，请更新到 {} 后重新进入".format(VERSION),
                extra={"requiredVersion": VERSION, "clientVersion": version},
            )
