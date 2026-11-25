class ServiceError(Exception):
    def __init__(self, code, message, status_code=422):
        super().__init__(code)
        self.code = code
        self.message = message
        self.status_code = status_code
