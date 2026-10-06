#!/usr/bin/env python3
"""Checks for the facelock plugin that do not touch the camera or pkexec."""

import io
import json
import unittest
from contextlib import redirect_stdout

import facelock_ctl


PASSWD = """
root:x:0:0:root:/root:/usr/bin/bash
brian:x:1000:1000:Brian:/home/brian:/usr/bin/bash
nobody:x:65534:65534:nobody:/:/usr/bin/nologin
svc:x:999:999:service:/:/usr/bin/nologin
guest:x:1001:1001:Guest:/home/guest:/usr/sbin/nologin
ada:x:1002:1002:Ada:/home/ada:/bin/bash
bad name:x:1003:1003:nope:/home/nope:/bin/bash
"""


class UserTests(unittest.TestCase):
    def test_keeps_login_accounts_in_the_human_range(self):
        names = [user["name"] for user in facelock_ctl.local_users(PASSWD)]
        self.assertEqual(names, ["ada", "brian"])

    def test_rejects_a_name_that_could_change_the_command(self):
        for name in ("brian;id", "brian && id", "../brian", "brian\n", "", "Brian"):
            with self.assertRaises(facelock_ctl.FacelockError):
                facelock_ctl.check_user(name)

    def test_label_allows_a_short_description(self):
        facelock_ctl.check_label("2026-10-06-eyewear")
        facelock_ctl.check_label("no glasses")

    def test_label_rejects_shell_and_control_text(self):
        for label in ("", " glasses", "a;rm", "a\nb", "a/b", "a" * 65, "-glasses"):
            with self.assertRaises(facelock_ctl.FacelockError):
                facelock_ctl.check_label(label)


class ArgvTests(unittest.TestCase):
    def setUp(self):
        self._which = facelock_ctl.shutil.which
        facelock_ctl.shutil.which = lambda name: "/usr/bin/" + name

    def tearDown(self):
        facelock_ctl.shutil.which = self._which

    def test_enroll_is_one_argument_list(self):
        argv = facelock_ctl.enroll_argv("brian", "no glasses")
        self.assertEqual(argv[:2], ["pkexec", "facelock"])
        self.assertIn("--label", argv)
        self.assertEqual(argv[argv.index("--label") + 1], "no glasses")
        self.assertNotIn("bash", argv)
        self.assertNotIn("-c", argv)

    def test_remove_uses_the_numeric_id_only(self):
        argv = facelock_ctl.remove_argv("ada", "12")
        self.assertEqual(argv, [
            "pkexec", "facelock", "remove", "12", "--user", "ada", "--yes",
        ])

    def test_list_and_enrolled_name_the_user_once(self):
        self.assertEqual(
            facelock_ctl.list_argv("brian"),
            ["pkexec", "facelock", "list", "--user", "brian", "--json"],
        )
        self.assertEqual(
            facelock_ctl.enrolled_argv("brian")[0],
            "facelock",
        )

    def test_model_id_must_be_an_unsigned_decimal(self):
        for model_id in ("0", "-1", "1;id", "1.5", "4294967296", "0x10"):
            with self.assertRaises(facelock_ctl.FacelockError):
                facelock_ctl.remove_argv("brian", model_id)


class ParseTests(unittest.TestCase):
    def test_models_keep_id_label_and_time(self):
        text = json.dumps([{
            "id": 2,
            "label": "2026-10-06-eyewear",
            "user": "brian",
            "created_at": 1791290512,
            "embedder_model": "w600k_r50.onnx",
            "device_id": "0bda:585b",
        }])
        models = facelock_ctl.parse_models(text)
        self.assertEqual(models, [{
            "id": 2,
            "label": "2026-10-06-eyewear",
            "user": "brian",
            "created_at": 1791290512,
        }])

    def test_a_repeated_label_is_a_replacement(self):
        models = [{"id": 1, "label": "office"}]
        self.assertTrue(facelock_ctl.label_replaces("office", models))
        self.assertFalse(facelock_ctl.label_replaces("glasses", models))

    def test_enrollment_count(self):
        parsed = facelock_ctl.parse_enrollment('{"enrolled":true,"models":2,"updated":"2026-10-06T12:41:52Z"}')
        self.assertEqual(parsed["models"], 2)
        self.assertTrue(parsed["enrolled"])

    def test_not_enrolled_is_success_with_a_zero_count(self):
        payload = facelock_ctl.enrollment_result(
            1,
            '{"enrolled":false,"models":0,"updated":null}',
            "",
        )
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["enrolled"])
        self.assertEqual(payload["models"], 0)

    def test_a_broken_enrollment_query_is_an_error(self):
        with self.assertRaises(facelock_ctl.FacelockError):
            facelock_ctl.enrollment_result(2, "", "bad user")

    def test_bad_list_is_an_error(self):
        with self.assertRaises(facelock_ctl.FacelockError):
            facelock_ctl.parse_models('{"ok":true}')


class StreamTests(unittest.TestCase):
    def test_camera_lines_are_forwarded_before_done(self):
        class Proc:
            stdout = io.StringIO("Look at the camera.\nFace enrolled successfully!\n")
            def wait(self):
                return 0

        lines = []
        real_emit = facelock_ctl.emit
        facelock_ctl.emit = lines.append
        try:
            code = facelock_ctl.stream_command(["pkexec", "facelock", "enroll"], popen=lambda *args, **kwargs: Proc())
        finally:
            facelock_ctl.emit = real_emit
        self.assertEqual(code, 0)
        self.assertEqual(lines[0]["event"], "log")
        self.assertIn("camera", lines[0]["text"])
        self.assertEqual(lines[-1]["ok"], True)


class CommandTests(unittest.TestCase):
    def test_unknown_command_is_json(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = facelock_ctl.main(["enroll", "brian"])
        self.assertEqual(code, 1)
        payload = json.loads(buffer.getvalue())
        self.assertFalse(payload["ok"])
        self.assertNotIn("pkexec", payload["error"])
