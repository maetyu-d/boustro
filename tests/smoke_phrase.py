"""Play both four-beat previews while the source keeps emitting."""

import time
from boustro.audition import Audition, capture_head, phrase_events
from boustro.files import EXAMPLES, load
from boustro.server import Server, Transport


def main():
    e = load(EXAMPLES / "melody.json")
    e.tempo = 240
    server = Server(e.bindings, EXAMPLES, managed=True)
    audition = Audition()
    try:
        transport = Transport(e, server)
        transport.start()
        deadline = time.monotonic() + 20

        def pump():
            assert time.monotonic() < deadline
            transport.pump()
            time.sleep(0.004)

        while e.now < 4:
            pump()
        phrase = capture_head(e, 0, 0, 4, e.tick)
        for mirror in (False, True):
            before = e.counter
            audition.start(
                e.bindings, EXAMPLES, e.tempo, phrase_events(phrase, mirror), 4
            )
            while not audition.future.done():
                pump()
            audition.future.result()
            assert e.counter > before and not server.errors
        print(
            "Both four-beat auditions completed while the source continued generating notes"
        )
    finally:
        audition.close()
        server.close()


if __name__ == "__main__":
    main()
