import math
import unittest
from pricing import analytics, european


class ModelTests(unittest.TestCase):
    def test_standard_case(self):
        args = (100, 100, 365, .2, .05, 0)
        call, put = (european(*args, kind) for kind in ("call", "put"))
        self.assertAlmostEqual(call["price"], 10.45058357)
        self.assertAlmostEqual(put["price"], 5.57352602)
        self.assertAlmostEqual(call["delta"], .63683065)
        self.assertAlmostEqual(call["gamma"], .01876202)

    def test_put_call_parity(self):
        args = (125, 96, 70, .45, -.01, .03)
        c, p = (european(*args, k) for k in ("call","put"))
        self.assertAlmostEqual(c["price"]-p["price"],
            125*math.exp(-.03*70/365)-96*math.exp(.01*70/365))

    def test_sensitivities(self):
        for kind in ("call","put"):
            def f(s=92, d=61, v=.3, r=.05):
                return european(s, 95, d, v, r, .016, kind)
            g = f()
            for key, arg, at, factor in (("vega","v",.3,.01),("theta","d",61,-1),
                                         ("delta","s",92,1),("rho","r",.05,.01),
                                         ("gamma","s",92,1)):
                h = .00001
                target = "delta" if key=="gamma" else "price"
                a = f(**{arg: at+h})[target]
                b = f(**{arg: at-h})[target]
                self.assertAlmostEqual(g[key], factor*(a-b)/(2*h), places=6)

    def test_degenerate(self):
        self.assertEqual(european(110,100,0,.2,.03,0,"call")["price"],10)
        self.assertIsNone(european(110,100,1,0,.03,0,"put")["gamma"])
        for query in ({"days":"nan"},{"strike":0},{"kind":"other"},{"vol":-2}):
            with self.assertRaises(ValueError):
                analytics("TCX",180,query)
