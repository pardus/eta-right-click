import threading

from gi.repository import GLib

import struct
import socket

from evdev import ecodes as e

def asynchronous(func):
    def wrapper(*args, **kwargs):
        thread = threading.Thread(target=func, args=args, kwargs=kwargs)
        thread.daemon = True
        thread.start()
        return thread
    return wrapper

def idle(func):
    def wrapper(*args, **kwargs):
        GLib.idle_add(func, *args, **kwargs)
    return wrapper



_sock = None
def _connect_sock():
    global _sock
    _sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    _sock.connect("/run/etap/eta-right-click/click.sock")

def send_ev(etype, ecode, evalue):
    if _sock is None:
        _connect_sock()
    try:
        if etype in e.ecodes:
            etype = e.ecodes[etype]
        if ecode in e.ecodes:
            ecode = e.ecodes[ecode]
        _sock.sendall(struct.pack('iii', int(etype), int(ecode), int(evalue)))
    except Exception as exc:
        print(f"eta-click socket error: {exc}")

def set_service_status(status=False):
    service = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    service.connect("/run/etap/eta-right-click/service.sock")
    if status:
        service.sendall(b'enable')
    else:
        service.sendall(b'disable')
    service.close()
