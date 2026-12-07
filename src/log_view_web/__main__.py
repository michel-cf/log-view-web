import argparse

from . import create_app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the local log viewer with WebSocket support.")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument(
        "--bind-all",
        action="store_true",
        help="Listen on all network interfaces instead of localhost.",
    )
    args = parser.parse_args(argv)
    app = create_app()
    host = "0.0.0.0" if args.bind_all else "127.0.0.1"
    app.extensions["socketio"].run(app, host=host, port=args.port, allow_unsafe_werkzeug=True)


if __name__ == "__main__":
    main()
