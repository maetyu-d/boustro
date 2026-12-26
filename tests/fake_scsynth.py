"""A stand-in for scsynth on a local UDP port, so the connection can be tested without sound.

It answers the commands boustro's handshake needs, records everything it receives and can
be told to stop answering, refuse a command or leave released voices sounding.
"""

import socket
import struct
import threading

from boustro.server import decode, message

RATE, BLOCK = 48000, 64


def unpack(data):
    """Every message in a packet, as (timetag or None, address, arguments)."""
    if not data.startswith(b"#bundle\0"):
        return [(None, *decode(data))]
    tag = struct.unpack_from(">Q", data, 8)[0]
    found, i = [], 16
    while i < len(data):
        size = struct.unpack_from(">I", data, i)[0]
        found += [(tag, *m[1:]) for m in unpack(data[i + 4:i + 4 + size])]
        i += 4 + size
    return found


class FakeScsynth:
    def __init__(self, client=0, logins=1):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.02)
        self.port = self.sock.getsockname()[1]
        self.client, self.logins = client, logins
        self.received = []  # (timetag, address, arguments), in arrival order
        self.nodes = set()
        self.silent = False  # Stop answering, as a crashed or unplugged server would.
        self.refuse = {}  # address -> reason, answered with /fail
        self.keep_released = False  # Released voices never end, as with a missing doneAction.
        self.load = 0.0, 0.0  # Average and peak percent reported by /status.
        self.lock = threading.Lock()
        self.running = True
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def close(self):
        self.running = False
        self.thread.join()
        self.sock.close()

    def addresses(self, address=None):
        with self.lock:
            return [m for m in self.received if address is None or m[1] == address]

    def serve(self):
        while self.running:
            try:
                data, sender = self.sock.recvfrom(65535)
            except (TimeoutError, socket.timeout):
                continue
            for tag, address, args in unpack(data):
                with self.lock:
                    self.received.append((tag, address, args))
                if not self.silent:
                    for reply in self.answer(address, args):
                        self.sock.sendto(reply, sender)

    def answer(self, address, args):
        if address in self.refuse:
            return [message("/fail", address, self.refuse[address])]
        if address == "/status":
            return [message("/status.reply", 1, 0, len(self.nodes), 1, 0, *self.load, float(RATE), float(RATE))]
        if address == "/notify":
            return [message("/done", "/notify", self.client, self.logins)]
        if address in ("/d_recv", "/d_load", "/b_alloc", "/b_free"):
            return [message("/done", address)]
        if address == "/sync":
            return [message("/synced", args[0])]
        if address == "/s_new":
            name, node = args[0], args[1]
            if name.startswith("boustroTimingInfo"):
                # Block size, control buses, sample rate, audio buses, hardware channels, buffers.
                return [message("/boustro/timing", node, 0, float(BLOCK), 16384.0, float(RATE), 1024.0, 4.0, 1024.0)]
            self.nodes.add(node)
            return [message("/n_go", node, 0, -1, -1, 0)]
        if address == "/n_set" and args[0] in self.nodes:
            if "gate" in args[1:] and float(args[args.index("gate") + 1]) <= 0 and not self.keep_released:
                self.nodes.discard(args[0])
                return [message("/n_end", args[0], 0, -1, -1, 0)]
            return []
        if address in ("/n_set", "/n_free") and args[0] not in self.nodes and address != "/n_free":
            return [message("/fail", address, "Node %d not found" % args[0])]
        if address == "/n_free" and args[0] in self.nodes:
            self.nodes.discard(args[0])
            return [message("/n_end", args[0], 0, -1, -1, 0)]
        return []
