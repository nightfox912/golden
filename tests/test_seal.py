import base64

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from golden import seal
from golden.pipeline import run_typed, save
from test_letters import CASES


def test_seal_detects_any_change(tmp_path, monkeypatch):
    pub = tmp_path / "pub.txt"
    monkeypatch.setenv("GOLDEN_SEAL_KEY", seal.new_key(pub))
    out = save(run_typed(CASES / "c4_rosa"), tmp_path / "run")
    inputs = CASES / "c4_rosa" / "inputs"
    assert seal.verify(out, inputs, pub) == []
    g = out / "grievance_draft.md"
    g.write_text(g.read_text().replace("$2,089.00", "$3,089.00"))
    assert "grievance_draft.md changed" in seal.verify(out, inputs, pub)


def test_unsigned_seal_says_so(tmp_path):
    out = save(run_typed(CASES / "c6_daniel"), tmp_path / "run")
    assert seal.verify(out) == ["not signed"]
