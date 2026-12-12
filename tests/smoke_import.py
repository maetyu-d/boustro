"""Audition an imported compiled instrument through the real audio server."""

from fractions import Fraction
from unittest.mock import patch
from boustro.audition import Audition
from boustro.server import Server
from boustro.instruments import imported_binding
from boustro.files import new_project, EXAMPLES
from boustro.core import Engine


def main():
    e = new_project()
    b = imported_binding(
        e,
        EXAMPLES / "synthdefs/boustroTone.scsyndef",
        "lead",
        "freq",
        "midi",
        "gated",
        "gate",
        "level=amp",
    )
    e = Engine(dict(e.project, bindings=[*e.project["bindings"], b]))
    event = e.event(e.heads[0], "lead", 60, {"level": Fraction(1, 10)})
    audition = Audition()
    with patch("boustro.audition.Server", side_effect=Server) as create:
        instances = []

        def observe(*args, **kwargs):
            s = Server(*args, **kwargs)
            instances.append(s)
            return s

        create.side_effect = observe
        try:
            audition.start(e.bindings, EXAMPLES, e.tempo, [event], 1)
            audition.future.result(timeout=20)
            s = instances[0]
            assert set(s.starts) & set(s.ends) and not s.errors
            print("Imported lead audition received server start and end notifications")
        finally:
            audition.close()


if __name__ == "__main__":
    main()
