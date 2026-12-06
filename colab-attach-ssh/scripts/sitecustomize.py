"""Suppress the WebSocket Origin header for every colab CLI process.

The Colab runtime proxy rejects a WebSocket upgrade that carries an `Origin`
header with `403 {"message":"Forbidden"}`. The same upgrade without `Origin`
returns `101` and speaks SSH. websocket-client adds an `Origin` by default and
`colab ssh` never disables it.

site.py imports `sitecustomize` in every interpreter that has this directory on
PYTHONPATH, which covers the `colab ssh --proxy-mode` child process that
`colab ssh` spawns as its ProxyCommand:

    PYTHONPATH=/path/to/colab-attach-ssh/scripts \\
      python -m colab_cli.cli ssh -s NAME --identity /path/to/key -- 'hostname'
"""

try:
    import websocket

    _orig_connect = websocket.WebSocket.connect

    def _connect(self, url, **options):
        options["suppress_origin"] = True
        return _orig_connect(self, url, **options)

    websocket.WebSocket.connect = _connect
except Exception:  # Never break interpreter startup.
    pass
