"""统一业务异常类型。"""


class ApiError(Exception):
    """可安全返回给客户端的业务错误。

    status:  HTTP 状态码
    code:    机器可读的错误码，例如 USERNAME_TAKEN
    message: 面向用户的中文提示
    extra:   需要合并进响应 JSON 的额外字段（例如 requiredVersion）
    """

    def __init__(self, status, code, message, extra=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = extra or {}


class DataFileError(Exception):
    """admin.json 缺失或结构异常时抛出。"""
