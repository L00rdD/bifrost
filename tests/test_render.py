import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = "MQTT_USER=u\nMQTT_PASS=p\nHB_USERNAME=0E:12:34:56:78:9A\nHB_PIN=123-45-678\n"


class RenderTest(unittest.TestCase):
    def render(self, env=ENV, outlets=True):
        """Runs render.py in a copy of the project; returns (exit code, output, config or None)."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            shutil.copy(ROOT / "render.py", tmp)
            (tmp / "homebridge").mkdir()
            shutil.copy(ROOT / "homebridge/config.template.json", tmp / "homebridge")
            (tmp / ".env").write_text(env)
            if outlets:
                shutil.copy(ROOT / "tests/outlets.toml", tmp / "outlets.toml")
            r = subprocess.run([sys.executable, "-I", str(tmp / "render.py")], capture_output=True, text=True)
            out = tmp / "homebridge/config.json"
            return r.returncode, r.stdout + r.stderr, json.loads(out.read_text()) if out.exists() else None

    def test_one_accessory_per_outlet_by_name_only(self):
        code, _, config = self.render()
        self.assertEqual(code, 0)
        self.assertEqual(config["bridge"]["pin"], "123-45-678")
        fan = config["accessories"][1]
        self.assertEqual(fan["name"], "Fan")
        self.assertEqual(fan["topics"], {"setOn": "bifrost/outlet/fan/set", "getOn": "bifrost/outlet/fan/state"})
        self.assertNotIn("3333", json.dumps(config))  # the codes stay with the hub

    def test_cover_is_one_accessory_with_the_dashboard_buttons(self):
        _, out, config = self.render()
        self.assertIn("2 outlet(s), 1 cover(s), 1 projector(s)", out)
        screen = config["accessories"][2]
        self.assertEqual((screen["type"], screen["name"]), ("custom", "Screen"))
        buttons = {s["name"]: s for s in screen["services"]}
        self.assertEqual(list(buttons), ["Screen Fermer", "Screen Stop", "Screen Ouvrir", "Screen Monter", "Screen Descendre",
                                         "Screen Est enroulé", "Screen Est ouvert"])
        self.assertTrue(all(s["type"] == "switch" for s in screen["services"]))
        # in the tile, each under its own name rather than the accessory's
        self.assertEqual([s["nameOverride"] for s in screen["services"]],
                         ["Fermer", "Stop", "Ouvrir", "Monter", "Descendre", "Est enroulé", "Est ouvert"])
        self.assertNotIn("5553", json.dumps(config))

    def test_pushed_buttons_come_back_off_sending_nothing(self):
        buttons = {s["name"]: s for s in self.render()[2]["accessories"][2]["services"]}
        for name, topic, value in [("Fermer", "set", "CLOSE"), ("Stop", "set", "STOP"), ("Ouvrir", "set", "OPEN"),
                                   ("Est enroulé", "declare", "0"), ("Est ouvert", "declare", "100")]:
            b = buttons[f"Screen {name}"]
            self.assertEqual((b["topics"], b["onValue"], b["turnOffAfterms"]),
                             ({"setOn": f"bifrost/cover/screen/{topic}"}, value, 1000))
            self.assertNotIn("offValue", b)

    def test_up_and_down_stay_on_while_the_screen_moves_that_way(self):
        buttons = {s["name"]: s for s in self.render()[2]["accessories"][2]["services"]}
        for name, key, moving in [("Monter", "UP", "DECREASING"), ("Descendre", "DOWN", "INCREASING")]:
            b = buttons[f"Screen {name}"]
            self.assertEqual((b["onValue"], b["offValue"], b["topics"]["setOn"]), (key, "STOP", "bifrost/cover/screen/press"))
            self.assertNotIn("turnOffAfterms", b)
            get = b["topics"]["getOn"]
            self.assertEqual(get["topic"], "bifrost/cover/screen/state")
            self.assertEqual(get["apply"], f"return message == '{moving}' ? '{key}' : 'STOP';")

    def test_projector_is_a_television_with_its_apps(self):
        _, out, config = self.render()
        self.assertIn("1 projector(s)", out)
        tv = config["accessories"][3]
        self.assertEqual((tv["type"], tv["name"], tv["onValue"]), ("television", "Projector", "ON"))
        self.assertEqual(tv["inputs"][:2], [{"name": "Home", "value": "home"}, {"name": "Netflix", "value": "com.netflix.ninja"}])
        self.assertEqual(tv["topics"]["setRemoteKey"], "bifrost/projector/projector/key")
        self.assertEqual(len(tv["remoteKeyValues"]), 16)
        # the volume buttons send 0 and 1 of the same list
        self.assertEqual(tv["remoteKeyValues"][:2], ["VOLUME_UP", "VOLUME_DOWN"])
        self.assertNotIn("10.0.0.9", json.dumps(config))  # the projector's address stays with the hub

    def test_names_end_with_a_letter_for_homekit(self):
        _, _, config = self.render()
        self.assertEqual(config["accessories"][3]["inputs"][2], {"name": "Disney Plus", "value": "com.disney.disneyplus"})

    def test_bridge_only_on_the_pi_wifi(self):
        # on every interface, the docker networks' addresses went out with its name and the iPhone lost it
        _, _, config = self.render()
        self.assertEqual(config["bridge"]["bind"], ["wlan0"])

    def test_missing_env_values(self):
        code, out, config = self.render(env="MQTT_USER=u\n")
        self.assertNotEqual(code, 0)
        self.assertIn("MQTT_PASS", out)
        self.assertIsNone(config)

    def test_missing_outlets_file(self):
        code, out, _ = self.render(outlets=False)
        self.assertNotEqual(code, 0)
        self.assertIn("outlets.toml.example", out)


if __name__ == "__main__":
    unittest.main()
