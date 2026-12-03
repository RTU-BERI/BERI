"""Safe errors shared by HTTP and internal document consumers."""


class DocumentError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)
