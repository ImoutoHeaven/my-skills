"""Suppress the default Origin on SSH upgrades from older Colab CLIs.

Python loads this hook from PYTHONPATH in the CLI and in the interpreter
OpenSSH starts for its `colab ssh --proxy-mode` ProxyCommand.
"""

from urllib.parse import parse_qs, urlsplit


def _is_colab_ssh_upgrade(url, headers):
    # The CLI sends its SSH public key in a list of header lines.
    if not isinstance(headers, list):
        return False
    values = {}
    for line in headers:
        if isinstance(line, str):
            name, separator, value = line.partition(":")
            if separator:
                values[name.strip().lower()] = value.strip()
    if "origin" in values or not values.get("x-colab-ssh-pubkey"):
        return False

    try:
        target = urlsplit(url)
    except ValueError:
        return False
    if (
        target.scheme not in ("ws", "wss")
        or not target.hostname
        or target.path != "/colab/ssh"
    ):
        return False
    tokens = parse_qs(target.query, keep_blank_values=True).get(
        "colab-runtime-proxy-token", []
    )
    return len(tokens) == 1 and bool(tokens[0])


try:
    from websocket import _core

    _original_handshake = _core.handshake

    def _handshake(sock, url, *address, **options):
        if (
            "suppress_origin" not in options
            and "origin" not in options
            and _is_colab_ssh_upgrade(url, options.get("header"))
        ):
            options["suppress_origin"] = True
        return _original_handshake(sock, url, *address, **options)

    # connect() reuses its options on redirects, so check each upgrade here.
    _core.handshake = _handshake
except Exception:  # Never break interpreter startup.
    pass
