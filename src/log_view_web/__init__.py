from pathlib import Path
import os

from flask import Flask

def create_app(
    config_path: str | Path | None = None,
    database_path: str | Path | None = None,
    users_path: str | Path | None = None,
) -> Flask:
    from .auth import init_auth
    from .config import load_configuration
    from .live import init_live
    from .routes import api
    from .settings import SettingsStore

    pkg_dir = Path(__file__).resolve().parent
    bundled_dist = pkg_dir / "frontend_dist"
    dev_dist = pkg_dir.parent / "frontend" / "dist"

    frontend_dist = bundled_dist if bundled_dist.is_dir() else dev_dist
    app = Flask(
        __name__,
        static_folder=str(frontend_dist / "assets"),
        static_url_path="/assets",
    )
    app.register_blueprint(api)
    app.config["FRONTEND_DIST"] = frontend_dist
    configuration = load_configuration(config_path)
    app.config["LOG_LOCATIONS"] = configuration.locations
    app.config["LINE_BUFFER_SIZE"] = configuration.line_buffer_size
    settings = SettingsStore(Path(
        database_path if database_path is not None
        else os.environ.get("LOG_VIEW_WEB_DATABASE", str(Path("instance") / "settings.sqlite3"))
    ).resolve())
    settings.initialize()
    app.extensions["settings_store"] = settings
    init_auth(app, settings.path, users_path, configuration.auth)
    init_live(app, configuration.socketio)
    return app
