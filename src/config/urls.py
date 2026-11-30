from asgiref.sync import sync_to_async
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import TemplateView
from ninja.openapi.docs import Redoc
from strawberry.django.views import AsyncGraphQLView

from config.api import apis
from config.graph import schema as graph_schema
from infrastructure.common.adminlive import anything_live, live_script
from infrastructure.common.identity import session_csrf_failure


def api_docs(request: HttpRequest) -> HttpResponse:
    """Render Swagger with all registered API versions in its selector."""
    default_api = next(iter(apis.values()))
    return default_api.docs.render_page(request, default_api)


def api_redoc(request: HttpRequest, version: str = "") -> HttpResponse:
    """Render one registered version of the same schema with ReDoc.

    The reading half of the pair, as Django Ninja ships it. ReDoc renders the
    single document it is handed and has no selector to switch it, so the version
    is in the path; without one it opens on the same document `/api/docs` does.
    """
    version = version or next(iter(apis))
    if version not in apis:
        raise Http404(f"No API version {version!r} is registered.")
    return Redoc().render_page(request, apis[version])


urlpatterns = [
    path("", TemplateView.as_view(template_name="landing/index.html"), name="landing"),
    path("admin/", admin.site.urls),
    path("api/docs", api_docs, name="api-docs"),
    path("api/redoc", api_redoc, name="api-redoc"),
    # Ahead of the version includes: each version's own router owns everything
    # under its prefix, and would answer this path with its 404 rather than one
    # naming the version that is missing.
    path("api/<str:version>/redoc", api_redoc, name="api-version-redoc"),
    *(path(f"api/{version}/", api.urls) for version, api in apis.items()),
]

# The admin's live corner -- the bell, its count and its toasts -- as a script
# with this deployment's socket paths rendered into it. Mounted here rather than
# by either app that feeds it, for the reason `config/sockets.py` gives: which
# apps are installed is the project's question. Absent, and never requested,
# when nothing is publishing a socket for it to open.
# Ahead of `admin/`, not after it: the admin's own include ends in a catch-all
# that answers anything under its prefix it does not recognise with a 404, so a
# route appended below would resolve, reverse, and still never be served.
if anything_live():
    urlpatterns.insert(0, path("admin/live.js", live_script, name="admin-live-script"))

# Uploaded files, served by Django only while DEBUG is on. In production a web
# server or an object store serves MEDIA_URL, and Django is never asked -- which
# is why `static()` returns nothing at all when DEBUG is off rather than needing
# a condition here.
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# One endpoint, not one per version: a GraphQL schema is versioned by deprecating
# fields rather than by forking the document, so there is nothing here for a
# version prefix to select between.
#
# Asynchronous, because the content app reads asynchronously and one schema
# cannot be half of each. Every synchronous service reaches it through
# `infrastructure.common.graph.errors.resolver`, which crosses over for them.
#
# Exempt from the blanket CSRF middleware, which would refuse every bearer
# client for want of a cookie it has no reason to hold, and checked instead
# only when the session cookie is the credential -- the same rule REST applies.
if settings.GRAPHQL_ENABLED:
    _graphql_view = AsyncGraphQLView.as_view(
        schema=graph_schema,
        # The in-browser editor, or nothing: a production deployment
        # that leaves it on is publishing a schema browser.
        graphql_ide="graphiql" if settings.GRAPHQL_GRAPHIQL else None,
    )

    @csrf_exempt
    async def graphql_view(request: HttpRequest) -> HttpResponse:
        # Reading the session user touches the database, which the event loop
        # may not do directly.
        refusal = await sync_to_async(session_csrf_failure)(request)
        if refusal is not None:
            return refusal
        return await _graphql_view(request)

    urlpatterns.append(path("graphql", graphql_view, name="graphql"))
