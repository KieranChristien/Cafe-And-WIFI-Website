import cloudinary
from flask import Flask
from flask_bootstrap import Bootstrap

from web.config import load_config
from web.extensions import db, migrate, limiter


# --------------------------------------------------
# Application factory
# --------------------------------------------------

def create_app() -> Flask:
    app = Flask(__name__)

    # --------------------------------------------------
    # Application configuration
    # --------------------------------------------------

    app.config.update(load_config())

    # --------------------------------------------------
    # Cloudinary configuration
    # --------------------------------------------------

    if app.config["CLOUDINARY_ENABLED"]:
        cloudinary.config(
            cloud_name=app.config["CLOUDINARY_NAME"],
            api_key=app.config["CLOUDINARY_KEY"],
            api_secret=app.config["CLOUDINARY_SECRET"],
            secure=True,
        )

    # --------------------------------------------------
    # Extensions
    # --------------------------------------------------

    Bootstrap(app)

    db.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)

    # --------------------------------------------------
    # Register models
    # --------------------------------------------------

    import web.models  # noqa: F401

    # --------------------------------------------------
    # Register blueprints
    # --------------------------------------------------

    from web.routes import register_blueprints

    register_blueprints(app)

    # --------------------------------------------------
    # Register errors handlers
    # --------------------------------------------------

    from web.error_handlers import register_error_handlers

    register_error_handlers(app)

    return app
