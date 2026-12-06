from unittest.mock import Mock

import pytest

from devmenu.hub.server import Handler, HTTPError


def make_handler():
    handler = Handler.__new__(Handler)
    handler.send_response = Mock()
    handler.send_header = Mock()
    handler.end_headers = Mock()
    handler.wfile = Mock()
    handler.close_connection = False
    handler._guard = Mock()
    return handler


@pytest.mark.parametrize(
    "failure",
    [BrokenPipeError, ConnectionResetError, ConnectionAbortedError],
)
@pytest.mark.parametrize("stage", ["headers", "body"])
@pytest.mark.parametrize("status", [200, 400])
def test_client_disconnect(failure, stage, status):
    handler = make_handler()

    if stage == "headers":
        handler.end_headers.side_effect = failure()
    else:
        handler.wfile.write.side_effect = failure()

    if status == 200:
        handler._route = Mock(side_effect=lambda: handler._json(200, {"ok": True}))
    else:
        handler._route = Mock(side_effect=HTTPError(400, "Invalid request"))

    handler._handle()

    assert handler.close_connection is True
    handler.send_response.assert_called_once_with(status)
    handler.end_headers.assert_called_once()

    if stage == "headers":
        handler.wfile.write.assert_not_called()
    else:
        handler.wfile.write.assert_called_once()


def test_unrelated_os_error_is_not_swallowed():
    handler = make_handler()
    handler.wfile.write.side_effect = OSError("Unexpected error")

    with pytest.raises(OSError, match="Unexpected error"):
        handler._send(200, b"test", "text/plain")


def test_local_os_error_returns_500():
    handler = make_handler()
    handler._route = Mock(side_effect=OSError("Local error"))

    handler._handle()

    handler.send_response.assert_called_once_with(500)
