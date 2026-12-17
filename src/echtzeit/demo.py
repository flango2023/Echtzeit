"""A two-minute tour of Echtzeit. Run it with:  python -m echtzeit.demo

Everything is fictional and runs in a temporary database that is deleted afterwards. The story:
a customer pays a shop (normal), then is tricked into paying a "safe account" (a scam). The
sending bank scores both payments (with scoring on, the scam would be blocked), the scam is
then sent as a bank without scoring would send it, the money is traced and frozen after the
victim reports it, and the loss is shared under each regime. The numbers come from one small case
and illustrate the mechanics; they say nothing about real fraud.
"""

import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from echtzeit.audit import AuditLog
from echtzeit.db import make_engine, make_session_factory
from echtzeit.iso20022 import pacs008
from echtzeit.iso20022.identifiers import make_german_iban, new_uetr
from echtzeit.ledger import Ledger
from echtzeit.liability import REGIMES, Assumptions, allocate
from echtzeit.models import SYSTEM, init_db
from echtzeit.payments import InstantPaymentProcessor
from echtzeit.risk import RiskScorer
from echtzeit.simulation import CaseOutcome
from echtzeit.tracing import Attribution, freeze_traced_funds, trace_payment

BANK_A, BANK_B, BANK_C = "ECHTDEFF", "ECHTDEF1", "ECHTDEF2"


def euro(cents: int) -> str:
    return f"EUR {cents / 100:,.2f}"


def heading(text: str) -> None:
    print(f"\n== {text}")


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        engine = make_engine(f"sqlite:///{Path(folder) / 'demo.db'}")
        init_db(engine)
        sessions = make_session_factory(engine)
        ledger, audit = Ledger(sessions), AuditLog(sessions)
        run(ledger, audit)
        engine.dispose()


def run(ledger: Ledger, audit: AuditLog) -> None:
    now = datetime.now(UTC)
    funding = ledger.ensure_system_account("Funding")
    cash = ledger.ensure_system_account("Cash out")
    counter = iter(range(1, 100))
    accounts: dict[str, tuple[str, str, str]] = {}

    def open_account(name: str, bic: str, balance: int = 0, days_old: int = 40) -> str:
        iban = make_german_iban(str(next(counter)))
        account_id = ledger.create_account(name, iban=iban, bic=bic)
        accounts[name] = (account_id, iban, bic)
        if balance:
            ledger.transfer(
                idempotency_key=f"fund-{name}",
                debtor_id=funding,
                creditor_id=account_id,
                amount_cents=balance,
                booked_at=now - timedelta(days=days_old),
            )
        return account_id

    alice = open_account("Alice Example", BANK_A, 500_000)
    shop = open_account("Fictional Shop GmbH", BANK_B, 20_000)
    open_account("Max Weber", BANK_C, days_old=0)  # a new account: the first mule
    open_account("Second Mule", BANK_B, days_old=0)
    ledger.transfer(  # Alice has paid the shop before, so the shop is a known payee
        idempotency_key="history",
        debtor_id=alice,
        creditor_id=shop,
        amount_cents=5_000,
        booked_at=now - timedelta(days=10),
    )
    scorer = RiskScorer(ledger)
    processor = InstantPaymentProcessor(ledger, audit=audit)

    def pay(payer: str, payee: str, typed_name: str, cents: int):
        a = scorer.assess(
            debtor_id=accounts[payer][0],
            creditor_iban=accounts[payee][1],
            typed_name=typed_name,
            amount_cents=cents,
            at=datetime.now(UTC),
        )
        print(f"  {payer} -> {payee}, {euro(cents)}, typed name {typed_name!r}")
        print(f"  Verification of Payee: {a.vop.outcome.value}")
        print(f"  risk score {a.points} -> {a.decision.value}")
        for reason in a.reasons:
            print(f"    +{reason.points:>2} {reason.rule}: {reason.detail}")
        if a.decision.value != "ALLOW":
            print(f"  With scoring on, the bank would act here ({a.decision.value}).")
            print("  The same payment now goes out at a bank that does not score:")
        uetr, n = new_uetr(), next(counter)
        message = pacs008.CreditTransfer(
            msg_id=f"MSG{n}",
            created_at=datetime.now(UTC),
            end_to_end_id=f"E2E{n}",
            tx_id=f"TX{n}",
            uetr=uetr,
            amount_cents=cents,
            settlement_date=date.today(),
            accepted_at=datetime.now(UTC),
            debtor=pacs008.Party(payer, accounts[payer][1], accounts[payer][2]),
            creditor=pacs008.Party(typed_name[:70], accounts[payee][1], accounts[payee][2]),
        )
        result = processor.process_transfer(message)
        print(f"  pacs.002 status: {result.report.status} (UETR {uetr})")
        return a, uetr

    heading("1. A normal payment")
    pay("Alice Example", "Fictional Shop GmbH", "Fictional Shop GmbH", 12_000)

    heading("2. A scam: Alice is told to move her money to a 'safe account'")
    _, uetr = pay("Alice Example", "Max Weber", "Bank Security Department", 350_000)

    heading("3. The mule moves the money on")
    mule, second = accounts["Max Weber"][0], accounts["Second Mule"][0]
    for key, debtor, creditor, cents in (
        ("hop-1", mule, second, 300_000),
        ("hop-2", second, cash, 100_000),
    ):
        ledger.transfer(
            idempotency_key=key, debtor_id=debtor, creditor_id=creditor, amount_cents=cents
        )
    print("  EUR 3,000.00 goes to a second mule, who cashes out EUR 1,000.00 at once.")

    heading("4. Alice reports the scam: trace and freeze")
    for rule in Attribution:
        trace = trace_payment(ledger, uetr, attribution=rule)
        print(
            f"  {rule.value}: traced {euro(trace.payment_cents)}, "
            f"still on customer accounts {euro(sum(n.remaining_cents for n in trace.nodes() if n.account_kind != SYSTEM))}"
        )
    freeze = freeze_traced_funds(
        ledger,
        uetr,
        attribution=Attribution.TRACED_FUNDS_FIRST,
        reason="scam reported by the victim",
        placed_by="victim's bank",
    )
    after = trace_payment(ledger, uetr, attribution=Attribution.TRACED_FUNDS_FIRST)
    recovered = freeze.trace.secured_cents + freeze.secured_cents
    print(f"  frozen: {euro(recovered)} (on the first mule: {euro(after.root.secured_cents)})")

    heading("5. Who pays the rest? The same case under each regime")
    case = CaseOutcome(
        case_id="DEMO",
        kind="SAFE_ACCOUNT",
        victim_id=alice,
        victim_type="CONSUMER",
        attempted_cents=350_000,
        decision=None,  # no scoring, as under policy NONE
        points=None,
        reasons=[],
        vop=None,
        warned_and_ignored=False,
        executed=True,
        uetr=uetr,
        recovered_cents=recovered,
        recovered_first_hop_cents=after.root.secured_cents,
    )
    print(f"  {'regime':<20}{'victim':>14}{'victim bank':>14}{'mule bank':>14}")
    for regime in REGIMES:
        a = allocate(case, regime, Assumptions())
        print(
            f"  {regime.code:<20}{euro(a.victim_cents):>14}"
            f"{euro(a.sending_psp_cents):>14}{euro(a.receiving_psp_cents):>14}"
        )
    print("  (Fictional case. EU_PSR_PROVISIONAL is a Council text that is not in force.)")
    print(f"\nLedger check: {'ok' if ledger.verify_invariants().ok else 'FAILED'}")


if __name__ == "__main__":
    main()
