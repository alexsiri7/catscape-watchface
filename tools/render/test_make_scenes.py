"""Unit tests for the WFF expression compiler and scene checks in make_scenes.py (run: python3 -m unittest
discover -s tools/render).
"""
import unittest

import make_scenes


def inputs(**overrides):
    v = {"HOUR_0_23": 12, "WEATHER.IS_AVAILABLE": True, "WEATHER.IS_ERROR": False, "WEATHER.IS_DAY": True,
         "WEATHER.HOURS.1.IS_AVAILABLE": True, "WEATHER.HOURS.1.IS_DAY": True, "WEATHER.CONDITION": 1}
    v.update(overrides)
    return v


class ToPython(unittest.TestCase):
    def test_to_python_rejects_non_scene_expressions(self):
        cases = [
            ("", "unsupported characters"),
            ("[HOUR_0_23] + 1", "unsupported characters"),
            ("![WEATHER.IS_DAY]", "unsupported operator"),
            ("[HOUR_0_23] >=", "invalid expression"),
            ("[A].X", "unsupported syntax Attribute"),
            ("V", "unsupported name V"),
            ("[A] == 1.5", "unsupported constant 1.5"),
        ]
        for expr, phrase in cases:
            with self.subTest(expr=expr):
                with self.assertRaises(SystemExit) as raised:
                    make_scenes.to_python(expr)
                self.assertIn(phrase, raised.exception.code)

        code = make_scenes.to_python("([WEATHER.IS_AVAILABLE] && !([WEATHER.IS_ERROR])) && [HOUR_0_23] >= 6")
        self.assertTrue(make_scenes.taken(code, set(), inputs(**{"HOUR_0_23": 12}), False))
        self.assertFalse(make_scenes.taken(code, set(), inputs(**{"HOUR_0_23": 3}), False))


class TakenStrict(unittest.TestCase):
    def test_taken_strict_rejects_unavailable_sources(self):
        code = make_scenes.to_python("[WEATHER.CONDITION] == 6")
        v = inputs(**{"WEATHER.CONDITION": 6, "WEATHER.IS_AVAILABLE": False})
        self.assertTrue(make_scenes.taken(code, {"WEATHER.CONDITION"}, v, False))
        self.assertFalse(make_scenes.taken(code, {"WEATHER.CONDITION"}, v, True))

        code = make_scenes.to_python("!([WEATHER.IS_AVAILABLE])")
        self.assertTrue(make_scenes.taken(code, {"WEATHER.IS_AVAILABLE"}, v, True))

        code = make_scenes.to_python("[WEATHER.HOURS.1.IS_DAY]")
        v = inputs(**{"WEATHER.HOURS.1.IS_AVAILABLE": False})
        self.assertFalse(make_scenes.taken(code, {"WEATHER.HOURS.1.IS_DAY"}, v, True))
        self.assertTrue(make_scenes.taken(code, {"WEATHER.HOURS.1.IS_DAY"}, v, False))


class UmbrellaErrors(unittest.TestCase):
    @staticmethod
    def drawn(umbrella, weather, moments=[]):
        return {"umbrella": umbrella, "weather": weather, "moments": moments}

    def test_umbrella_errors_from_hand_built_scenes(self):
        with self.subTest("rain with umbrella shown"):
            v = inputs(**{"WEATHER.CONDITION": 6})
            scenes = set()
            errs = make_scenes.umbrella_errors(v, self.drawn(["umbrella"], ["wx_rain"], ["m_day_wet_mew"]), scenes)
            self.assertEqual(errs, [])
            self.assertEqual(scenes, {("day", "rain")})

        with self.subTest("rain with umbrella hidden"):
            v = inputs(**{"WEATHER.CONDITION": 6})
            scenes = set()
            errs = make_scenes.umbrella_errors(v, self.drawn([], ["wx_rain"]), scenes)
            self.assertEqual(len(errs), 2)
            self.assertTrue(any("umbrella missing" in e for e in errs))
            self.assertTrue(any("rain clipped to the canopy" in e for e in errs))
            self.assertEqual(scenes, set())

        with self.subTest("clear with umbrella shown"):
            v = inputs(**{"WEATHER.CONDITION": 1})
            scenes = set()
            errs = make_scenes.umbrella_errors(v, self.drawn(["umbrella"], [], ["m_day_wet_mew"]), scenes)
            self.assertEqual(len(errs), 1)
            self.assertIn("umbrella shown", errs[0])
            self.assertEqual(scenes, {("day", "clear")})

        with self.subTest("rain with dry moments"):
            v = inputs(**{"WEATHER.CONDITION": 6})
            scenes = set()
            errs = make_scenes.umbrella_errors(v, self.drawn(["umbrella"], ["wx_rain"], ["m_day_mew"]), scenes)
            self.assertEqual(len(errs), 1)
            self.assertIn("moments", errs[0])
            self.assertIn("umbrella shown", errs[0])

        with self.subTest("clear with wet moments"):
            v = inputs(**{"WEATHER.CONDITION": 1})
            scenes = set()
            errs = make_scenes.umbrella_errors(v, self.drawn([], [], ["m_day_wet_mew"]), scenes)
            self.assertEqual(len(errs), 1)
            self.assertIn("umbrella hidden", errs[0])

        with self.subTest("rain but weather unavailable"):
            v = inputs(**{"WEATHER.CONDITION": 6, "WEATHER.IS_AVAILABLE": False})
            scenes = set()
            errs = make_scenes.umbrella_errors(v, self.drawn([], [], ["m_day_mew"]), scenes)
            self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
