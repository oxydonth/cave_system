"""tests/server/listening.py: the sockets that listen, against the list (work package 53)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("listening", HERE / "listening.py")
assert _spec is not None
assert _spec.loader is not None
listening = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(listening)

SS = """\
tcp LISTEN 0 4096 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=600,fd=3))
tcp LISTEN 0 4096 127.0.0.1:1883 0.0.0.0:* users:(("docker-proxy",pid=9,fd=7))
udp UNCONN 0 0 0.0.0.0:44123 0.0.0.0:* users:(("python3",pid=7,fd=30))
udp UNCONN 0 0 0.0.0.0%enp1s0:68 0.0.0.0:* users:(("systemd-network",pid=5,fd=20))
"""
LIST = """\
# a comment
tcp 0.0.0.0:22   sshd
tcp 127.0.0.1:1883 docker-proxy  # the broker
udp 0.0.0.0:ephemeral python3
udp 0.0.0.0%enp1s0:68 systemd-network
"""


def differences(ss_output: str) -> list[str]:
    return listening.differences(listening.sockets(ss_output), listening.expected(LIST))


def test_the_sockets_of_the_list_pass():
    assert differences(SS) == []


def test_a_socket_that_listens_where_it_should_not_is_reported():
    assert differences(SS.replace("127.0.0.1:1883", "0.0.0.0:1883")) == [
        "unexpected: tcp 0.0.0.0:1883 docker-proxy",
        "missing: tcp 127.0.0.1:1883 docker-proxy",
    ]


def test_a_new_listener_is_reported_and_another_ephemeral_udp_port_is_not():
    more = SS + (
        'tcp LISTEN 0 511 0.0.0.0:8080 0.0.0.0:* users:(("node",pid=8,fd=1))\n'
        'udp UNCONN 0 0 0.0.0.0:51000 0.0.0.0:* users:(("python3",pid=7,fd=31))\n'
    )
    assert differences(more) == ["unexpected: tcp 0.0.0.0:8080 node"]


def test_the_repository_s_list_is_readable():
    text = (HERE / "listening.txt").read_text(encoding="utf-8")
    assert "tcp 0.0.0.0:8123 python3" in listening.expected(text)
