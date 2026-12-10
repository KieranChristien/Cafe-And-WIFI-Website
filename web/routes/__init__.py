from flask import Flask


def register_blueprints(app: Flask) -> None:
    """Register all application blueprints."""

    from web.routes.listing import listing
    from web.routes.main import main

    app.register_blueprint(listing)
    app.register_blueprint(main)