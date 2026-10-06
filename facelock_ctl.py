#!/usr/bin/env python3
"""Prepare facelock commands for the desktop user.

Listing, enrolling, and removing faces need root. This file stays the
logged-in user and starts those commands through pkexec with an argument
list. Nothing here is run as root, and nothing is passed through a shell.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")
MODEL_RE = re.compile(r"^[1-9][0-9]{0,9}$")
MODEL_ID_MAX = 4294967295


class FacelockError(Exception):
    """A request this plugin will not send to facelock."""


def local_users(passwd_text):
    """Return human accounts from a getent/passwd listing."""
    users = []
    for line in passwd_text.splitlines():
        parts = line.split(":")
        if len(parts) < 7:
            continue
        name, _shadow, uid_text, _gid, _gecos, _home, shell = parts[:7]
        if not USER_RE.fullmatch(name):
            continue
        try:
            uid = int(uid_text)
        except ValueError:
            continue
        if uid < 1000 or uid >= 65534:
            continue
        shell_name = Path(shell).name
        if shell_name in ("nologin", "false"):
            continue
        users.append({"name": name, "uid": uid})
    users.sort(key=lambda user: user["name"])
    return users


def check_user(user):
    if not isinstance(user, str) or USER_RE.fullmatch(user) is None:
        raise FacelockError("That is not a local account name")


def check_label(label):
    if not isinstance(label, str) or LABEL_RE.fullmatch(label) is None:
        raise FacelockError(
            "Use a label of letters, numbers, spaces, dots, hyphens, and underscores"
        )


def check_model_id(model_id):
    text = str(model_id)
    if MODEL_RE.fullmatch(text) is None or int(text) > MODEL_ID_MAX:
        raise FacelockError("That model id is not a face facelock stored")
    return text


def require_facelock():
    if shutil.which("facelock") is None:
        raise FacelockError("facelock is not installed")


def require_pkexec():
    require_facelock()
    if shutil.which("pkexec") is None:
        raise FacelockError("pkexec is not installed")


def enrolled_argv(user):
    check_user(user)
    require_facelock()
    return ["facelock", "is-enrolled", "--user", user, "--json"]


def list_argv(user):
    check_user(user)
    require_pkexec()
    return ["pkexec", "facelock", "list", "--user", user, "--json"]


def enroll_argv(user, label):
    check_user(user)
    check_label(label)
    require_pkexec()
    return [
        "pkexec",
        "facelock",
        "enroll",
        "--user",
        user,
        "--label",
        label,
        "--skip-setup-check",
    ]


def remove_argv(user, model_id):
    check_user(user)
    model = check_model_id(model_id)
    require_pkexec()
    return ["pkexec", "facelock", "remove", model, "--user", user, "--yes"]


def parse_models(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise FacelockError("facelock did not return a face list") from error
    if not isinstance(data, list):
        raise FacelockError("facelock did not return a face list")
    models = []
    for item in data:
        if not isinstance(item, dict) or "id" not in item:
            raise FacelockError("facelock returned a face without an id")
        model_id = check_model_id(item["id"])
        label = item.get("label")
        if label is None:
            label = ""
        if not isinstance(label, str):
            raise FacelockError("facelock returned a face label that is not text")
        created = item.get("created_at") or 0
        try:
            created = int(created)
        except (TypeError, ValueError) as error:
            raise FacelockError("facelock returned a face without a time") from error
        models.append({
            "id": int(model_id),
            "label": label,
            "user": str(item.get("user") or ""),
            "created_at": created,
        })
    return models


def parse_enrollment(text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise FacelockError("facelock did not return enrollment") from error
    if not isinstance(data, dict):
        raise FacelockError("facelock did not return enrollment")
    try:
        count = int(data.get("models") or 0)
    except (TypeError, ValueError) as error:
        raise FacelockError("facelock did not return an enrollment count") from error
    if count < 0:
        raise FacelockError("facelock did not return an enrollment count")
    updated = data.get("updated")
    if updated is not None and not isinstance(updated, str):
        updated = None
    return {
        "enrolled": bool(data.get("enrolled")),
        "models": count,
        "updated": updated,
    }


def label_replaces(label, models):
    return any(isinstance(model, dict) and model.get("label") == label for model in models)


def read_passwd():
    try:
        result = subprocess.run(
            ["getent", "passwd"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        result = None
    if result is not None and result.returncode == 0:
        return result.stdout
    return Path("/etc/passwd").read_text(encoding="utf-8", errors="replace")


def current_user():
    name = os.environ.get("USER") or ""
    if USER_RE.fullmatch(name):
        return name
    return ""


def emit(payload):
    print(json.dumps(payload), flush=True)


def fail(message):
    emit({"ok": False, "error": message})
    return 1


def run_json(argv):
    result = subprocess.run(argv, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        if result.returncode in (126, 127) and not detail:
            detail = "The password prompt was dismissed"
        raise FacelockError(detail or "facelock could not finish")
    return result.stdout


def stream_command(argv, popen=subprocess.Popen):
    """Forward facelock's own lines, then one done event."""
    try:
        proc = popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    except OSError as error:
        emit({"event": "done", "ok": False, "exit": 127, "error": str(error)})
        return 127
    if proc.stdout is not None:
        for line in proc.stdout:
            emit({"event": "log", "text": line.rstrip("\n")})
    code = proc.wait()
    error = ""
    if code != 0:
        error = "The password prompt was dismissed" if code in (126, 127) else "facelock could not finish"
    emit({"event": "done", "ok": code == 0, "exit": code, "error": error})
    return code


def command_users():
    emit({
        "ok": True,
        "current": current_user(),
        "facelock": shutil.which("facelock") is not None,
        "users": local_users(read_passwd()),
    })
    return 0


def enrollment_result(returncode, stdout, stderr):
    """is-enrolled exits 1 when the account has no face. The JSON is still the answer."""
    if returncode not in (0, 1):
        detail = (stderr or stdout or "").strip()
        raise FacelockError(detail or "facelock could not read enrollment")
    payload = parse_enrollment(stdout)
    payload["ok"] = True
    return payload


def command_enrolled(user):
    check_user(user)
    argv = enrolled_argv(user)
    result = subprocess.run(argv, check=False, capture_output=True, text=True)
    payload = enrollment_result(result.returncode, result.stdout, result.stderr)
    payload["user"] = user
    emit(payload)
    return 0


def command_list(user):
    text = run_json(list_argv(user))
    emit({"ok": True, "user": user, "models": parse_models(text)})
    return 0


def command_enroll(user, label):
    argv = enroll_argv(user, label)
    return stream_command(argv)


def command_remove(user, model_id):
    argv = remove_argv(user, model_id)
    text = run_json(argv)
    message = text.strip()
    emit({"ok": True, "user": user, "id": int(check_model_id(model_id)), "message": message})
    return 0


def main(argv):
    try:
        if not argv or argv[0] in ("-h", "--help"):
            print(
                "usage: facelock_ctl.py users | enrolled USER | list USER | "
                "enroll USER LABEL | remove USER ID",
                file=sys.stderr,
            )
            return 0 if argv and argv[0] in ("-h", "--help") else 2
        command = argv[0]
        if command == "users":
            if len(argv) != 1:
                raise FacelockError("users takes no arguments")
            return command_users()
        if command == "enrolled" and len(argv) == 2:
            return command_enrolled(argv[1])
        if command == "list" and len(argv) == 2:
            return command_list(argv[1])
        if command == "enroll" and len(argv) == 3:
            return command_enroll(argv[1], argv[2])
        if command == "remove" and len(argv) == 3:
            return command_remove(argv[1], argv[2])
        raise FacelockError("Usage: users, enrolled USER, list USER, enroll USER LABEL, remove USER ID")
    except FacelockError as error:
        return fail(str(error))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
