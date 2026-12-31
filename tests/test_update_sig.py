"""dictado-9zeo.5: the update file's signature (ecoscribe/update_sig.py). Every key here is made in memory for the test."""
import base64
import builtins
import json
import sys

import pytest

from ecoscribe import update_sig

if not sys.platform.startswith("linux"):  # only the Linux app checks this file; on Linux the library must be there
    pytest.importorskip("cryptography")
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat  # noqa: E402

NAME = "Ecoscribe-1.19.0-linux-x86_64.tar.gz"
WANT = {"name": NAME, "version": "1.19.0", "size": 4_000_000, "sha256": "ab" * 32}


def public(key) -> str:
    return base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


KEY, OTHER = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
KEYS = (public(KEY),)


def signed(key=KEY, **changed) -> bytes:
    return update_sig.make(key.sign, public(key), **{**WANT, **changed})


def check(data: bytes, keys=KEYS, current="1.18.0", **changed) -> dict:
    return update_sig.check(data, {**WANT, **changed}, current, keys=keys)


def refused(*a, **kw) -> str:
    with pytest.raises(update_sig.Refused) as e:
        check(*a, **kw)
    return str(e.value)


def test_a_good_file_gives_the_signed_statement():
    assert check(signed()) == {"format": 1, **WANT}


def test_the_signature_covers_the_exact_text():
    d = json.loads(signed())
    assert json.loads(d["statement"]) == {"format": 1, **WANT}
    KEY.public_key().verify(base64.b64decode(d["signature"]), d["statement"].encode())
    d["statement"] = d["statement"].replace(",", ", ", 1)  # the same facts, other bytes
    assert "signature" in refused(json.dumps(d).encode())


@pytest.mark.parametrize("changed", [
    {"name": "Ecoscribe-1.19.1-linux-x86_64.tar.gz"}, {"version": "1.20.0"}, {"size": 4_000_001}, {"sha256": "cd" * 32}])
def test_a_statement_about_another_file_is_refused(changed):
    assert "another file" in refused(signed(**changed))


def test_a_signature_made_with_a_key_the_app_does_not_have_is_refused():
    assert "key" in refused(signed(OTHER))
    d = json.loads(signed(OTHER))
    d["key"] = update_sig.key_id(public(KEY))  # naming a known key doesn't help
    assert "signature" in refused(json.dumps(d).encode())


def test_a_second_key_can_be_added():
    keys = (public(KEY), public(OTHER))
    assert check(signed(), keys=keys) and check(signed(OTHER), keys=keys)


@pytest.mark.parametrize("current", ["1.19.0", "1.20.0", "2.0.0"])
def test_a_version_that_is_not_newer_is_refused(current):
    assert "newer" in refused(signed(), current=current)


def test_the_signing_step_checks_without_a_running_version():
    assert check(signed(), current=None)


@pytest.mark.parametrize("data", [
    b"", b"not json", b"[]", b"{}", b"\xff\xfe", b"null", b'{"statement": 1, "signature": 2, "key": 3}',
    b"[" * 4000, b"x" * (update_sig.MAX_SIZE + 1)])
def test_junk_is_refused(data):
    assert refused(data)


def test_a_signed_text_that_is_no_statement_is_refused():
    for text in ("[]", "hello", json.dumps({**WANT, "format": 2}), json.dumps({"format": 1}),
                 json.dumps({**WANT, "format": True}), json.dumps({**WANT, "format": 1, "size": "4000000"})):
        data = json.dumps({"statement": text, "key": update_sig.key_id(public(KEY)),
                           "signature": base64.b64encode(KEY.sign(text.encode())).decode()}).encode()
        assert refused(data), text


def test_without_the_library_the_update_is_refused(monkeypatch):
    data, real = signed(), builtins.__import__

    def no_crypto(name, *a, **kw):
        if name.startswith("cryptography"):
            raise ImportError("not here")
        return real(name, *a, **kw)
    monkeypatch.setattr(builtins, "__import__", no_crypto)
    assert "can't check" in refused(data)


def test_the_reasons_are_plain_words():
    said = [refused(b""), refused(signed(OTHER)), refused(signed(size=5)), refused(signed(), current="9.0.0")]
    for s in said:
        assert not [w for w in ("Ed25519", "JSON", "Exception", "sha", "\u2014", "<") if w.lower() in s.lower()], s
        assert not s.endswith(".")  # it goes inside "The download stopped: ..."


def test_the_apps_own_key():
    assert update_sig.PUBLIC_KEYS == ("uQvHYq4cfsvlNh5u/VTmSboE/7cdva2x/hzjPz2QNTc=",)
    assert all(len(base64.b64decode(k)) == 32 for k in update_sig.PUBLIC_KEYS)


# ---------------- the built app can do it (`Ecoscribe --signature-check`) ----------------
def test_self_check_accepts_the_known_signature_and_refuses_a_changed_one(monkeypatch, capsys):
    assert update_sig.self_check() == 0
    assert "works" in capsys.readouterr().out
    monkeypatch.setattr(update_sig, "_signed_text", lambda data, keys: json.loads(data)["statement"])  # a check that accepts anything
    assert update_sig.self_check() == 1


def test_self_check_fails_without_the_library(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "cryptography.exceptions", None)
    assert update_sig.self_check() == 1
    assert "can't check" in capsys.readouterr().out


def test_the_app_has_the_flag(monkeypatch):
    from ecoscribe import __main__ as entry
    from ecoscribe import winutil
    ended = []

    def stop(code):
        ended.append(code)
        raise SystemExit(code)
    monkeypatch.setattr(winutil, "hard_exit", stop)
    with pytest.raises(SystemExit):
        entry.main(["--signature-check"])
    assert ended == [0]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the Linux build")
@pytest.mark.parametrize("code", [0, 1])
def test_the_linux_build_stops_when_its_app_cannot_check(tmp_path, monkeypatch, code):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("build_linux", Path(__file__).parent.parent / "tools" / "build_linux.py")
    bl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bl)
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "Ecoscribe").write_text(f'#!/bin/sh\n[ "$1" = --signature-check ] && exit {code}\nexit 9\n')
    (dist / "Ecoscribe").chmod(0o755)
    staged = []
    monkeypatch.setattr(bl, "pyinstaller", lambda ver: dist)
    monkeypatch.setattr(bl, "stage", lambda *a: staged.append(a) or tmp_path)
    monkeypatch.setattr(bl, "pack", lambda root, ver: Path(__file__))
    assert bl.main([]) == code and bool(staged) is (code == 0)
