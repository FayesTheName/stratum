class ApiError(Exception):
    def __init__(self, status, code, message, extra=None):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra or {}

    def body(self):
        err = {"code": self.code, "message": self.message}
        err.update(self.extra)
        return {"error": err}


def require(ctx, perm, what=None):
    if not ctx.can(perm):
        raise ApiError(403, "forbidden", "This action requires the '%s' permission%s." % (perm, (" (" + what + ")") if what else ""))
