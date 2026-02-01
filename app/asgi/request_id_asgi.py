#app/asgi/request_id_asgi.py
import uuid

from starlette.types import ASGIApp, Receive, Scope, Send


class RequestIdASGIMiddleware:
    def __init__(self, app: ASGIApp, header_name: str = "X-Request-ID"):
        self.app = app
        self.header_name = header_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] == "http":
            headers = dict(scope.get("headers", []))
            request_id = headers.get(self.header_name.encode(), None)

            if request_id is None:
                request_id = str(uuid.uuid4()).encode()
                headers_list = list(scope["headers"])
                headers_list.append((self.header_name.encode(), request_id))
                scope["headers"] = headers_list

        await self.app(scope, receive, send)
