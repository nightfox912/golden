"""Seal a case: a manifest of SHA-256 fingerprints of every document the family gave and every file Golden wrote,
signed with Ed25519. Anyone holding the public key (seal_public_key.txt) can check that the audit and
the letters belong to exactly these documents, and that nothing was edited afterwards.

    python -m golden.seal newkey                                  # print a private key for .env, write the public key
    python -m golden.seal verify runs/<run>/c1_maria data/cases/c1_maria/inputs
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from golden.config import ROOT

PUBLIC = ROOT / "seal_public_key.txt"
OUTPUTS = ("result.json", "grievance_draft.md", "complaint_draft.md", "hospital_draft.md",
           "provider_letter_1.md", "provider_letter_2.md")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _body(m: dict) -> bytes:
    return json.dumps({k: v for k, v in m.items() if k != "signature"}, sort_keys=True, ensure_ascii=False).encode()


def seal(out_dir: Path, inputs: list[Path]) -> dict:
    m = {"case": out_dir.name, "sealed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
         "inputs": {p.name: _sha(p) for p in sorted(inputs) if p.is_file()},
         "outputs": {n: _sha(out_dir / n) for n in OUTPUTS if (out_dir / n).exists()}}
    key = os.environ.get("GOLDEN_SEAL_KEY")
    if key:
        k = Ed25519PrivateKey.from_private_bytes(base64.b64decode(key))
        m["signature"] = base64.b64encode(k.sign(_body(m))).decode()
    (out_dir / "seal.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n")
    return m


def verify(out_dir: Path, inputs_dir: Path | None = None, public: Path = PUBLIC) -> list[str]:
    """Empty list = intact and signed by the key in seal_public_key.txt. Otherwise, what failed."""
    if not (out_dir / "seal.json").exists():
        return [f"no seal.json in {out_dir}"]
    m = json.loads((out_dir / "seal.json").read_text())
    bad = [f"{n} changed" for n, h in m["outputs"].items() if not (out_dir / n).exists() or _sha(out_dir / n) != h]
    if inputs_dir:
        bad += [f"input {n} changed" for n, h in m["inputs"].items() if not (inputs_dir / n).exists() or _sha(inputs_dir / n) != h]
    if "signature" not in m:
        return bad + ["not signed"]
    pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(public.read_text().split()[-1]))
    try:
        pub.verify(base64.b64decode(m["signature"]), _body(m))
    except Exception:
        bad.append("signature does not match")
    return bad


def new_key(public: Path = PUBLIC) -> str:
    from cryptography.hazmat.primitives import serialization as s
    k = Ed25519PrivateKey.generate()
    priv = k.private_bytes(s.Encoding.Raw, s.PrivateFormat.Raw, s.NoEncryption())
    pub = k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)
    public.write_text("Golden seal public key (Ed25519, base64): " + base64.b64encode(pub).decode() + "\n")
    return base64.b64encode(priv).decode()


if __name__ == "__main__":
    if sys.argv[1:2] == ["newkey"]:
        print("GOLDEN_SEAL_KEY=" + new_key())
    elif sys.argv[1:2] == ["verify"]:
        d = Path(sys.argv[2])
        problems = verify(d, Path(sys.argv[3]) if len(sys.argv) > 3 else None)
        print("intact and signed" if not problems else "NOT VALID: " + "; ".join(problems))
        sys.exit(1 if problems else 0)
    else:
        print(__doc__)
