"""统一响应格式。

所有接口成功时都返回 {"ok": True, ...}；
失败响应由 HTTP 层统一生成 {"ok": False, "code": ..., "message": ...}。
"""


def ok(**fields):
    payload = {"ok": True}
    payload.update(fields)
    return payload
