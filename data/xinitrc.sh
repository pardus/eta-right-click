#!/bin/sh
# Start the eta-right-click X11 agent for the current X session.

python3 "/usr/share/eta/eta-right-click/agent/x11.py" >/dev/null 2>&1 &
