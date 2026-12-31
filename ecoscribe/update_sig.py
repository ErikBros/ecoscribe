"""The signature of a Linux update file (dictado-9zeo.5).

Beside Ecoscribe-<version>-linux-x86_64.tar.gz a release has <that name>.sig, made by `tools/release.py --sign`:

    {"statement": "<text>", "signature": "<base64>", "key": "<id>"}

The statement is JSON text saying which file it is about: format, name, version, size, sha256. The Ed25519 signature
covers exactly its UTF-8 bytes. PUBLIC_KEYS holds the public halves the app accepts; `key` says which one was used
(key_id). A new key goes into the list one release before it signs anything.

selfupdate.py calls check() before and after the download and again right before the install. It returns the statement or
raises Refused with the reason in plain words; anything it can't check is refused. `cryptography` is imported in here only
when it is needed (the Mac and Windows apps don't use this file and don't carry it)."""
from __future__ import annotations

import base64
import hashlib
import json

from . import updates

SUFFIX = ".sig"
FORMAT = 1
MAX_SIZE = 4096  # a .sig is about 400 bytes
PUBLIC_KEYS = ("uQvHYq4cfsvlNh5u/VTmSboE/7cdva2x/hzjPz2QNTc=",)  # raw 32 bytes, base64
# A published example (RFC 8032, section 7.1, test 2) for self_check: public half, text, signature.
EXAMPLE = ("PUAXw+hDiVqStwqnTRt+vJyYLM8uxJaMwM1V8Sr0Zgw=", "r",
           "kqAJqfDUyrhyDoILX2QlQKKye1QWUD+Ps3YiI+vbadoIWsHkPhWZbkWPNhPQ8R2MOHsurrQwKu6wDSkWErsMAA==")
FIELDS = {"name": str, "version": str, "size": int, "sha256": str}


class Refused(Exception):
    """Why this file isn't accepted, in words that fit "The download stopped: ...."."""


def key_id(public_key: str) -> str:
    return hashlib.sha256(base64.b64decode(public_key)).hexdigest()[:16]


def make(sign, public_key: str, *, name: str, version: str, size: int, sha256: str) -> bytes:
    """The .sig file's bytes. sign(bytes) -> 64 bytes: the private key's own call, which stays with the caller."""
    text = json.dumps({"format": FORMAT, "name": name, "version": version, "size": size, "sha256": sha256})
    return (json.dumps({"statement": text, "signature": base64.b64encode(sign(text.encode("utf-8"))).decode("ascii"),
                        "key": key_id(public_key)}, indent=1) + "\n").encode("utf-8")


def _signed_text(data: bytes, keys) -> str:
    """The statement's text, once its signature by one of `keys` checks out. Nothing in it is read before that."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except Exception:  # noqa: BLE001  missing or broken: both mean no check, so no update
        raise Refused("this copy of Ecoscribe can't check the new version's signature") from None
    if len(data) > MAX_SIZE:
        raise Refused("the new version's signature can't be read")
    try:
        d = json.loads(data.decode("utf-8"))
        text, signature, used = d["statement"], base64.b64decode(d["signature"], validate=True), d["key"]
        signed = text.encode("utf-8")
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Refused("the new version's signature can't be read") from None
    key = next((k for k in keys if key_id(k) == used), None)
    if key is None:
        raise Refused("the new version is signed with a key this version doesn't know")
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(signature, signed)
    except InvalidSignature:
        raise Refused("the new version's signature doesn't check out") from None
    return text


def check(data: bytes, want: dict, current: str | None, keys=None) -> dict:
    """The signed statement in `data` (a .sig file's bytes), when it is about exactly the file in `want` (name, version,
    size, sha256) and its version is newer than `current` (None: the signing step, which has no running version)."""
    text = _signed_text(data, PUBLIC_KEYS if keys is None else keys)
    try:
        st = json.loads(text)
        ok = type(st["format"]) is int and st["format"] == FORMAT and all(type(st[k]) is t for k, t in FIELDS.items())
    except (ValueError, KeyError, TypeError, RecursionError):
        ok = False
    if not ok:
        raise Refused("the new version's signature can't be read")
    if any(st[k] != want.get(k) for k in FIELDS):
        raise Refused("the new version's signature is for another file")
    if current is not None and not updates.is_newer(st["version"], current):
        raise Refused("it isn't newer than the version you have")
    return st


def self_check() -> int:
    """`Ecoscribe --signature-check`: 0 when this build can check a signature (a published example is accepted, the same
    example with other text is refused), else 1. tools/build_linux.py runs it on every build."""
    public_half, known_text, signature = EXAMPLE

    def accepted(text: str) -> bool:
        data = json.dumps({"statement": text, "signature": signature, "key": key_id(public_half)}).encode()
        return _signed_text(data, (public_half,)) == text
    try:
        good = accepted(known_text)
    except Refused as e:
        print(f"signature check: {e}")
        return 1
    try:
        bad = accepted("s")
    except Refused:
        bad = False
    works = good and not bad
    print("signature check: works" if works else "signature check: gives wrong answers")
    return 0 if works else 1
