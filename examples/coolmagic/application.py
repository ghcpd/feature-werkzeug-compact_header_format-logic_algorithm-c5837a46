"""This module provides the WSGI application.

The WSGI middlewares are applied in the `make_app` factory function that
automatically wraps the application within the require middlewares. Per
default only the `SharedDataMiddleware` is applied.
"""
from os import listdir
from os import path
from time import perf_counter

from werkzeug.exceptions import HTTPException
from werkzeug.exceptions import NotFound
from werkzeug.http import dump_options_header
from werkzeug.http import parse_accept_header
from werkzeug.middleware.shared_data import SharedDataMiddleware
from werkzeug.routing import Map
from werkzeug.routing import RequestRedirect
from werkzeug.routing import Rule

from .utils import JSONResponse
from .utils import local_manager
from .utils import Request


class CoolMagicApplication:
    """
    The application class. It's passed a directory with configuration values.
    """

    def __init__(self, config):
        self.config = config
        self._before_request_hooks = []
        self._after_request_hooks = []

        for fn in listdir(path.join(path.dirname(__file__), "views")):
            if fn.endswith(".py") and fn != "__init__.py":
                __import__(f"coolmagic.views.{fn[:-3]}")

        from coolmagic.utils import exported_views

        rules = [
            # url for shared data. this will always be unmatched
            # because either the middleware or the webserver
            # handles that request first.
            Rule("/public/<path:file>", endpoint="shared_data")
        ]
        self.views = {}
        for endpoint, (func, rule, extra) in exported_views.items():
            if rule is not None:
                rules.append(Rule(rule, endpoint=endpoint, **extra))
            self.views[endpoint] = func
        self.url_map = Map(rules)

    def before_request(self, f):
        """Register a function to be called before each request.

        The function receives the request object and may return a response
        to short-circuit normal request handling.
        """
        self._before_request_hooks.append(f)
        return f

    def after_request(self, f):
        """Register a function to be called after each request.

        The function receives the response object and must return a
        (possibly modified) response.
        """
        self._after_request_hooks.append(f)
        return f

    def _run_before_request(self, req):
        """Execute all registered before-request hooks."""
        for hook in self._before_request_hooks:
            rv = hook(req)
            if rv is not None:
                return rv
        return None

    def _run_after_request(self, resp, req):
        """Execute all registered after-request hooks."""
        for hook in self._after_request_hooks:
            resp = hook(resp, req)
        return resp

    def _wants_json(self, environ):
        """Check if the client prefers JSON over HTML based on Accept header."""
        accept = parse_accept_header(environ.get("HTTP_ACCEPT"))
        best = accept.best_match(["application/json", "text/html"])
        return best == "application/json"

    def _build_content_type(self, mimetype, params=None):
        """Build a content type header with optional parameters.

        Uses compact format when configured for bandwidth-sensitive contexts.
        """
        options = params or {}
        use_compact = self.config.get("compact_headers", False)
        return dump_options_header(mimetype, options, compact=use_compact)

    def _make_json_error(self, code, message):
        """Create a JSON error response for content negotiation."""
        return JSONResponse(
            {"error": {"code": code, "message": message}},
            status=code,
        )

    def __call__(self, environ, start_response):
        request_start = perf_counter()
        urls = self.url_map.bind_to_environ(environ)
        req = Request(environ, urls)
        use_json = self._wants_json(environ)

        # Run before-request hooks; they may short-circuit with a response
        resp = self._run_before_request(req)

        if resp is None:
            try:
                endpoint, args = urls.match(req.path)
                resp = self.views[endpoint](**args)
            except NotFound:
                if use_json:
                    resp = self._make_json_error(404, "Not Found")
                else:
                    resp = self.views["static.not_found"]()
            except (HTTPException, RequestRedirect) as e:
                if use_json and not isinstance(e, RequestRedirect):
                    resp = self._make_json_error(e.code, e.description)
                else:
                    resp = e

        # Run after-request hooks
        resp = self._run_after_request(resp, req)

        # Inject server timing header
        elapsed_ms = (perf_counter() - request_start) * 1000
        if hasattr(resp, "headers"):
            resp.headers["X-Request-Duration-Ms"] = f"{elapsed_ms:.2f}"
            resp.headers["Server-Timing"] = f"total;dur={elapsed_ms:.2f}"

        return resp(environ, start_response)


def make_app(config=None):
    """
    Factory function that creates a new `CoolmagicApplication`
    object. Optional WSGI middlewares should be applied here.
    """
    config = config or {}
    app = CoolMagicApplication(config)

    # Register default security headers via after-request hook
    if config.get("security_headers", True):

        @app.after_request
        def add_security_headers(resp, req):
            if hasattr(resp, "headers"):
                resp.headers.setdefault(
                    "X-Content-Type-Options", "nosniff"
                )
                resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
            return resp

    # static stuff
    app = SharedDataMiddleware(
        app, {"/public": path.join(path.dirname(__file__), "public")}
    )

    # clean up locals
    app = local_manager.make_middleware(app)

    return app
