#!/usr/bin/env python3
"""X11 helper agent for eta-right-click."""

import json
import select
import socket
import sys
import time

from Xlib.display import Display
from Xlib.error import ConnectionClosedError

SERVICE_SOCKET = "/run/etap/eta-right-click/service.sock"
RECONNECT_DELAY = 1
MAX_MESSAGE_SIZE = 4096

_display = None
_root = None


def _get_root():
    """Return the X root window, opening the display connection on first use."""
    global _display, _root

    if _root is None:
        _display = Display()
        _root = _display.screen().root

    return _root


def _search_window(window, parent_x, parent_y, x, y):
    """Fallback search: return the top-most class window containing (x, y)."""
    geometry = window.get_geometry()
    origin_x = parent_x + geometry.x + geometry.border_width
    origin_y = parent_y + geometry.y + geometry.border_width
    left = abs(origin_x)
    top = abs(origin_y)
    inside = (left <= x <= left + geometry.width and
              top <= y <= top + geometry.height)

    # Children cannot extend beyond this window, so prune the whole subtree.
    if not inside and origin_x >= 0 and origin_y >= 0:
        return None
    if window.get_attributes().map_state == 0:
        return None

    # Top-most window last in the stacking order, so search it first.
    for child in reversed(window.query_tree().children):
        found = _search_window(child, origin_x, origin_y, x, y)
        if found:
            return found

    if not inside:
        return None

    wm_class = window.get_wm_class()
    if not wm_class:
        return None

    return {
        "class": wm_class,
        "x": left,
        "y": top,
        "w": geometry.width,
        "h": geometry.height,
    }


def get_window(x, y):
    """Return WM_CLASS and geometry of the window at (x, y), or None."""
    root = _get_root()

    # TranslateCoords tells us which child contains the point, so we can walk
    # straight down to the deepest window instead of scanning the whole tree.
    window = root
    while True:
        child = window.translate_coords(root, x, y).child
        if not child:
            break
        window = child
    deepest = window

    # The deepest window is often a toolkit child without WM_CLASS; walk up
    # until we reach the client window that owns it.
    while window:
        wm_class = window.get_wm_class()
        if wm_class:
            geometry = window.get_geometry()
            position = window.translate_coords(root, 0, 0)
            return {
                "class": wm_class,
                "x": abs(position.x),
                "y": abs(position.y),
                "w": geometry.width,
                "h": geometry.height,
            }
        # The root window reports 0 as its parent, ending the walk.
        window = window.query_tree().parent

    if deepest is not root:
        return _search_window(root, 0, 0, x, y)
    return None


def _serve_connection(sock):
    """Answer window queries from the service until the socket closes."""
    buffer = b""
    display = _get_root().display

    while True:
        readable, _, _ = select.select([sock, display.fileno()], [], [])

        if display.fileno() in readable:
            try:
                while display.pending_events():
                    display.next_event()
            except Exception:
                sys.exit(0)

        if sock in readable:
            data = sock.recv(1024)
            if not data:
                return
            buffer += data

            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)

                try:
                    request = json.loads(line.decode("utf-8", errors="ignore"))
                    if not isinstance(request, dict) or request.get("name") != "window":
                        raise ValueError("unknown request")
                    x, y, max_x, max_y = (
                        int(request[key]) for key in ("x", "y", "w", "h")
                    )
                    if max_x <= 0 or max_y <= 0:
                        raise ValueError("invalid range")

                    # Scale the device coordinates to screen pixels.
                    screen = _get_root().get_geometry()
                    pixel_x = int((x * screen.width) / max_x)
                    pixel_y = int((y * screen.height) / max_y)
                    pixel_x = max(0, min(pixel_x, screen.width - 1))
                    pixel_y = max(0, min(pixel_y, screen.height - 1))
                    window = get_window(pixel_x, pixel_y)
                except (KeyError, TypeError, ValueError):
                    # Malformed request: reply with "no window".
                    response = None
                except ConnectionClosedError:
                    sys.exit(0)
                except Exception:
                    # Check if X11 connection is still alive; exit if closed.
                    try:
                        _get_root().display.sync()
                    except Exception:
                        sys.exit(0)
                    response = None
                else:
                    if window:
                        wm_class = window.get("class") or []
                        response = {
                            "class": [str(item) for item in wm_class if item],
                            "x": window.get("x"),
                            "y": window.get("y"),
                            "w": window.get("w"),
                            "h": window.get("h"),
                        }
                    else:
                        response = None

                sock.sendall((json.dumps(response) + "\n").encode("utf-8"))

            if len(buffer) > MAX_MESSAGE_SIZE:
                return


def serve():
    """Keep the agent connected to the service, reconnecting when needed."""
    try:
        _get_root()
    except Exception:
        sys.exit(1)

    while True:
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.connect(SERVICE_SOCKET)
                sock.sendall(b"agent\n")
                _serve_connection(sock)
        except Exception:
            try:
                _get_root().display.sync()
            except Exception:
                sys.exit(0)
        time.sleep(RECONNECT_DELAY)


if __name__ == "__main__":
    if len(sys.argv) > 2:
        print(get_window(int(sys.argv[1]), int(sys.argv[2])))
    else:
        serve()

