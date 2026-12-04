import argparse

from . import create_app

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the local log viewer with WebSocket support.")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    app = create_app()
    app.extensions["socketio"].run(app, host="127.0.0.1", port=args.port, allow_unsafe_werkzeug=True)
