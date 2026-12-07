import pytest

from log_view_web import __main__


class FakeSocketIO:
    def __init__(self) -> None:
        self.run_args = None

    def run(self, *args, **kwargs) -> None:
        self.run_args = (args, kwargs)


@pytest.mark.parametrize(
    ("arguments", "expected_host", "expected_port"),
    [
        ([], "127.0.0.1", 5000),
        (["--bind-all", "--port", "8000"], "0.0.0.0", 8000),
    ],
)
def test_main_binds_requested_interface(
    monkeypatch, arguments, expected_host, expected_port
) -> None:
    socketio = FakeSocketIO()
    app = type("FakeApp", (), {"extensions": {"socketio": socketio}})()
    monkeypatch.setattr(__main__, "create_app", lambda: app)

    __main__.main(arguments)

    run_args, run_kwargs = socketio.run_args
    assert run_args == (app,)
    assert run_kwargs == {
        "host": expected_host,
        "port": expected_port,
        "allow_unsafe_werkzeug": True,
    }
