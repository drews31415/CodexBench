"""Standalone stdlib scripts mounted read-only into track B containers (DL-044 B1).

``unix_listen.py`` runs in the task container: it accepts on a unix socket in a shared volume
and, per connection, runs ``codex exec-server --listen stdio``. ``unix_pipe.py`` runs in the
client container as the relay's stdio command. Neither file imports ``aah``: task images only
guarantee a Python interpreter (3.8+).
"""

from pathlib import Path

DIRECTORY = Path(__file__).parent
