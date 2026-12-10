"""ASGI entry point for both project-root and server-local startup."""

if __package__:
    from .claims_api.application import app
else:
    from claims_api.application import app

__all__ = ["app"]
