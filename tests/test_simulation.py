import pytest

from echtzeit.simulation import Policy, ScenarioConfig, percentile, simulate

SMALL = ScenarioConfig(
    seed=11,
    warmup_days=10,
    days=10,
    consumers=15,
    businesses=3,
    merchants=4,
    landlords=2,
    safe_account_cases=4,
    invoice_cases=4,
)


@pytest.fixture(scope="module")
def results():
    return {policy: simulate(policy, SMALL) for policy in Policy}


def summary(result):
    return [
        (c.case_id, c.kind, c.attempted_cents, c.decision, c.executed, c.recovered_cents)
        for c in result.cases
    ]


def test_every_run_keeps_the_ledger_consistent(results):
    for result in results.values():
        assert result.invariants_ok


def test_the_same_seed_gives_the_same_outcome(results):
    again = simulate(Policy.SENDER_AND_RECEIVER, SMALL)
    assert summary(again) == summary(results[Policy.SENDER_AND_RECEIVER])
    assert again.legit == results[Policy.SENDER_AND_RECEIVER].legit


def test_every_policy_faces_the_same_cases(results):
    shapes = {policy: [(c.case_id, c.kind) for c in r.cases] for policy, r in results.items()}
    assert len(set(map(tuple, shapes.values()))) == 1
    assert len(shapes[Policy.NONE]) == SMALL.safe_account_cases + SMALL.invoice_cases
    # Invoice amounts are fixed in the schedule, so they must be identical across policies.
    invoices = {
        policy: [c.attempted_cents for c in r.cases if c.kind == "INVOICE_IBAN_CHANGE"]
        for policy, r in results.items()
    }
    assert len(set(map(tuple, invoices.values()))) == 1


def test_without_scoring_every_scam_is_executed_and_nothing_is_assessed(results):
    none = results[Policy.NONE]
    assert all(c.executed and c.decision is None for c in none.cases)
    assert none.assessment_ms == []
    assert none.legit.warned == none.legit.blocked == 0
    assert none.receiver_freezes == 0


def test_case_accounting_adds_up(results):
    for result in results.values():
        for case in result.cases:
            assert 0 <= case.recovered_cents <= case.attempted_cents
            assert case.remaining_lower_cents <= case.remaining_upper_cents
            if case.executed:
                assert case.lost_cents + case.recovered_cents == case.attempted_cents
                assert case.report_delay is not None
            else:
                assert case.prevented_cents == case.attempted_cents
                assert case.lost_cents == 0 and case.recovered_cents == 0


def test_only_the_receiver_policy_freezes_on_the_receiving_side(results):
    assert results[Policy.SENDER_ONLY].receiver_freezes == 0
    assert results[Policy.NONE].receiver_freezes == 0


def test_scored_policies_record_latency_and_legit_statistics(results):
    for policy in (Policy.SENDER_ONLY, Policy.SENDER_AND_RECEIVER):
        result = results[policy]
        assert result.assessment_ms and all(ms > 0 for ms in result.assessment_ms)
        legit = result.legit
        assert legit.payments == legit.allowed + legit.warned + legit.blocked
        assert legit.warned_and_went_ahead <= legit.warned
        assert sum(legit.vop.values()) == legit.payments


@pytest.mark.parametrize(
    ("values", "percent", "expected"),
    [
        ([], 50, None),
        ([5.0], 99, 5.0),
        ([1, 2, 3, 4], 50, 2),
        ([1, 2, 3, 4], 75, 3),
        ([1, 2, 3, 4], 100, 4),
    ],
)
def test_nearest_rank_percentile(values, percent, expected):
    assert percentile(values, percent) == expected


def test_the_report_prints_the_numbers_of_the_run(results):
    from echtzeit.scenario_report import euro, render

    ordered = [results[policy] for policy in Policy]
    text = render(ordered, spread={1: ordered})

    lost = " | ".join(euro(r.total("lost_cents")) for r in ordered)
    assert f"| Lost after that recovery | {lost} |" in text
    assert "## Spread over seeds 1–1" in text
    assert "Ledger invariants held in every run: yes." in text
    for case in ordered[0].cases:
        assert f"| {case.case_id} |" in text
    assert "evidence about real fraud" in text


def test_the_receiving_side_freeze_changes_the_outcome(results):
    """Sending-side decisions are identical, so any difference comes from the receiving freeze."""
    sender = results[Policy.SENDER_ONLY]
    both = results[Policy.SENDER_AND_RECEIVER]
    assert [c.decision for c in sender.cases] == [c.decision for c in both.cases]
    assert sender.total("prevented_cents") == both.total("prevented_cents")
    assert both.receiver_freezes > 0
    assert both.total("recovered_cents") > sender.total("recovered_cents")
    assert both.total("lost_cents") < sender.total("lost_cents")


def test_who_pays_shares_exactly_the_simulated_losses(results):
    from echtzeit.liability import REGIMES, Assumptions, Recovery, totals
    from echtzeit.scenario_report import render

    for result in results.values():
        paid = [c for c in result.cases if c.executed]
        for regime in REGIMES:
            t = totals(result.cases, regime, Assumptions())
            reach = (
                "recovered_cents"
                if regime.recovery is Recovery.TRACING
                else "recovered_first_hop_cents"
            )
            expected = sum(c.attempted_cents - getattr(c, reach) for c in paid)
            assert t.loss_cents == expected
            assert t.victim_cents + t.sending_psp_cents + t.receiving_psp_cents == expected
        for c in paid:
            assert 0 <= c.recovered_first_hop_cents <= c.recovered_cents
    text = render([results[policy] for policy in Policy])
    assert "## Who pays" in text and "| NONE | UK_PSR |" in text


def test_victim_types_follow_the_scenario(results):
    for case in results[Policy.NONE].cases:
        if case.kind == "SAFE_ACCOUNT":
            assert case.victim_type == "CONSUMER"
        else:
            assert case.victim_type in {"MICROENTERPRISE", "OTHER_BUSINESS"}


def test_full_chain_screens_incoming_payments(results):
    full = results[Policy.FULL_CHAIN]
    others = [results[p] for p in Policy if p is not Policy.FULL_CHAIN]
    assert all(not c.held_back and not c.receiver_screened for r in others for c in r.cases)
    assert all(c.receiver_screened for c in full.cases if c.decision is not None)
    for case in full.cases:
        if case.held_back:
            assert not case.executed and case.prevented_cents == case.attempted_cents
    legit = full.legit
    assert legit.payments == legit.allowed + legit.warned + legit.blocked
    assert legit.held_back_by_receiver <= legit.allowed + legit.warned_and_went_ahead
    # Sending-side decisions are the same as without incoming screening.
    assert [c.decision for c in full.cases] == [
        c.decision for c in results[Policy.SENDER_AND_RECEIVER].cases
    ]


def test_held_back_cases_match_the_receiving_banks_rejections(tmp_path):
    """A case counts as held back only if the audit log has the RR04 refusal of that payment.

    Seed 7 has a blocked payment right after a held-back one, which is the order that once made
    a payment that was never sent inherit the previous payment's outcome.
    """
    import sqlite3

    from echtzeit.payments import HELD_BACK

    path = tmp_path / "full.db"
    result = simulate(Policy.FULL_CHAIN, ScenarioConfig(seed=7), db_url=f"sqlite:///{path}")
    with sqlite3.connect(path) as db:
        iban = dict(db.execute("SELECT id, iban FROM accounts"))
        refused = set(
            db.execute(
                "SELECT debtor_iban, amount_cents FROM rejected_payments WHERE reason_code = ?",
                (HELD_BACK,),
            )
        )
    assert any(c.held_back for c in result.cases)
    for case in result.cases:
        sent = case.decision in (None, "ALLOW") or case.warned_and_ignored
        in_log = (iban[case.victim_id], case.attempted_cents) in refused
        assert case.held_back == (sent and in_log), case.case_id


def test_every_scam_payment_goes_to_another_bank(tmp_path):
    """On-us scams are out of scope: the regimes modelled here split costs between two banks.

    PSR PS23/3 para. 2.21: on-us payments do not run through a payment system the PSR regulates.
    Checked for the victim's payment and for a first mule's forward to a second mule.
    """
    import sqlite3

    path = tmp_path / "s.db"
    result = simulate(Policy.NONE, ScenarioConfig(seed=7), db_url=f"sqlite:///{path}")
    with sqlite3.connect(path) as db:
        rows = db.execute(
            """SELECT t.uetr, t.debtor_id, t.creditor_id, d.bic, c.bic, c.kind FROM transfers t
               JOIN accounts d ON d.id = t.debtor_id JOIN accounts c ON c.id = t.creditor_id"""
        ).fetchall()
    scam_uetrs = {c.uetr for c in result.cases if c.uetr}
    first_mules = {creditor for uetr, _, creditor, *_ in rows if uetr in scam_uetrs}
    hops = [
        (debtor_bic, creditor_bic)
        for uetr, debtor, _, debtor_bic, creditor_bic, kind in rows
        if uetr in scam_uetrs or (debtor in first_mules and kind != "SYSTEM")
    ]
    assert len(hops) > len(scam_uetrs)  # second-level forwards are included
    assert all(debtor != creditor for debtor, creditor in hops)
