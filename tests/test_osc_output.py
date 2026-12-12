from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import patch

from boustro.core import ControlChange, RampStart
from boustro.files import EXAMPLES, load
from boustro.osc_output import DEFAULTS, OSCOutput, Route, load_settings, save_settings, validate
from boustro.server import decode


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.engine = load(EXAMPLES/"first-steps.json")
        self.note, = self.engine.advance(audio=True)
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(self.rx.close)
        self.rx.bind(("127.0.0.1",0))
        self.rx.settimeout(1)

    def output(self, **routes):
        out = OSCOutput(*self.rx.getsockname(), DEFAULTS | routes)
        self.addCleanup(out.close)
        return out

    def receive(self):
        return decode(self.rx.recv(65535))

    def test_default_protocol(self):
        out = self.output()
        change = ControlChange(0,0,"glass","cutoff",100)
        ramp = RampStart(0,0,"glass","cutoff",100,200,2)
        out.schedule(time.monotonic(),[self.note,change,ramp],[7],self.engine,.5)
        self.assertEqual(self.receive(),("/boustro/part/stop",[7]))
        path,args = self.receive()
        self.assertEqual((path,args[:2]),("/boustro/note",[0,"glass"]))
        self.assertAlmostEqual(args[2],261.6256,places=3)
        self.assertEqual(self.receive(),("/boustro/control",[0,"glass","cutoff",100]))
        self.assertEqual(self.receive(),("/boustro/ramp",[0,"glass","cutoff",100,200,1.]))

    def test_custom_routes_and_cancel(self):
        out = self.output(note=Route("/voice","param:amp degree param:unknown instrument"),
                          part_stop=Route("/leave","head",False), stop=Route("/mute",""))
        out.schedule(time.monotonic(),[self.note],[1],self.engine,.5)
        path,args=self.receive()
        self.assertEqual(path,"/voice")
        self.assertAlmostEqual(args[0],.12,places=5)
        self.assertEqual(args[1:],[0,0,"glass"])
        out.schedule(time.monotonic()+.07,[self.note],[],self.engine,.5)
        time.sleep(.01)
        out.silence()
        self.assertEqual(self.receive(),("/mute",[]))
        out.close()
        self.rx.settimeout(.12)
        with self.assertRaises(socket.timeout):
            self.receive()

    def test_unencodable_message_does_not_block_next_note(self):
        out=self.output(note=Route("/hold","hold"))
        out.schedule(time.monotonic(),[replace(self.note,hold=Fraction(10**90)),self.note],[],self.engine,.5)
        self.assertEqual(self.receive()[0],"/hold")
        self.assertEqual(out.dropped,1)

    def test_saved_mapping_and_validation(self):
        with tempfile.TemporaryDirectory() as folder, patch("boustro.osc_output.preference_path",return_value=Path(folder)/"grid-layout.json"):
            routes=DEFAULTS | {"note":Route("/pd/hit","pitch param:accent")}
            save_settings(("localhost",9000),routes)
            self.assertEqual(load_settings(),(("localhost",9000),routes))
            for route in (Route("oops","pitch"),Route("/pd/*","pitch"),Route("/pd/hit","bogus")):
                with self.assertRaises(ValueError):
                    validate("localhost",9000,routes | {"note":route})
