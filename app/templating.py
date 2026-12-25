"""The HTML templates, shared by the pages (app/routers/ui.py) and their error page."""

from collections.abc import Mapping
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
templates.env.filters["money"] = lambda minor: f"{minor / 100:.2f}"


def keep_out_of_cache(page: HTMLResponse) -> HTMLResponse:
    """Without this, the back button after logging out shows the pages again from the cache."""
    page.headers["Cache-Control"] = "no-store"
    return page


_ERROR_TITLES = {404: "Page not found", 405: "Method not allowed"}


def is_page(request: Request) -> bool:
    path = request.url.path
    return path == "/ui" or path.startswith("/ui/")


def ui_error_page(
    request: Request, status_code: int, headers: Mapping[str, str] | None = None
) -> HTMLResponse:
    """A person in a browser gets a page in the site's layout, not the API's JSON."""
    title = _ERROR_TITLES.get(status_code, "Something went wrong")
    page = templates.TemplateResponse(
        request,
        "error.html",
        {"principal": None, "flash": None, "title": title},
        status_code=status_code,
        headers=headers,
    )
    return keep_out_of_cache(page)
