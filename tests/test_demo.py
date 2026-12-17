"""The demo must keep running: it is the first thing a reader of the README tries."""

from echtzeit import demo
from echtzeit.liability import REGIMES


def test_the_demo_runs_and_ends_with_a_consistent_ledger(capsys):
    demo.main()
    out = capsys.readouterr().out
    assert "risk score 0 -> ALLOW" in out  # the normal payment
    assert "-> BLOCK" in out  # the scam, with scoring on
    assert "pacs.002 status: ACCP" in out
    assert all(regime.code in out for regime in REGIMES)
    assert out.rstrip().endswith("Ledger check: ok")
