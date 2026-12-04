"""Who pays for a scam loss under different reimbursement regimes.

Each regime is data: who is covered, which scams are covered, a cap, an excess and how the
cost is split between the sending and the receiving PSP. Every value carries the source it
was taken from. Applying a regime to a case gives an allocation of the loss between the
victim, the sending PSP and the receiving PSP, after money recovered by holds.

Regimes in version 1:

* UK_PSR: the UK Payment Systems Regulator's mandatory reimbursement for APP scams over
  Faster Payments and CHAPS, in force since 7 October 2024. Applied here *as if* the
  simulated euro payments were UK payments, with the sterling cap and excess converted at a
  fixed ECB reference rate. That is a what-if, not a statement about any real case.
* EU_PSR_PROVISIONAL: the EU Payment Services Regulation as in the Council's position at first
  reading (document 8543/26 of 21 October 2026, adopted by the Council on 29 October 2026).
  The Regulation itself was not adopted and not in force when checked.
  Modelled rules: transaction monitoring by both PSPs (art. 87(3)), refusal of instant payments
  under justified suspicion (art. 68(2)), the consumer refund for PSP impersonation (art. 60)
  and the definition of unauthorised transactions (art. 50(2)).
* NO_REFUND: no reimbursement rule. The victim bears the loss. This stands in for markets
  without a refund rule.
* BR_MED: Brazil's Pix Special Return Mechanism with funds recovery (Resolução BCB 493/2025
  and the DICT Operational Manual). It returns money blocked along the traced path and makes
  no PSP pay for the loss. Applied as a what-if to euro payments.

Recovery reach: BR_MED counts money stopped anywhere on the traced path. The other regimes
have no system-wide tracing, so they count only money stopped on the first receiving account.

Not modelled: claim deadlines and reimbursement time limits (the simulated victims report
within days, well inside them), vulnerability assessments, first-party fraud, the EU rules
on liability of online platforms towards PSPs, and liability for failing to offer
Verification of Payee (the simulation always runs it).
"""

from dataclasses import dataclass, field
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from enum import Enum

from echtzeit.simulation import CaseOutcome


class VictimType(Enum):
    CONSUMER = "CONSUMER"
    MICROENTERPRISE = "MICROENTERPRISE"
    OTHER_BUSINESS = "OTHER_BUSINESS"


class Recovery(Enum):
    """How far recovery reaches once the victim reports the scam."""

    FIRST_HOP = "first receiving account only"
    TRACING = "along the traced path"


class Method(Enum):
    """How a regime decides who pays."""

    NONE = "no PSP refund"
    REFUND_SPLIT = "refund shared between PSPs"  # UK
    EU_PSR = "EU PSR monitoring, suspension and impersonation rules"


class Status(Enum):
    IN_FORCE = "in force"
    PROVISIONAL = "provisional, not in force"
    BASELINE = "baseline"


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    primary: bool  # published by the regulator or legislator itself
    supports: str  # what the source was used for


# ECB euro foreign exchange reference rate, GBP per EUR, 24 November 2026.
ECB_GBP_PER_EUR = Decimal("0.83700")
ECB_RATE_DATE = "2026-11-24"
ECB_RATE_SOURCE = Source(
    "ECB euro foreign exchange reference rates, series EXR.D.GBP.EUR.SP00.A",
    "https://data-api.ecb.europa.eu/service/data/EXR/D.GBP.EUR.SP00.A",
    True,
    f"GBP per EUR on {ECB_RATE_DATE}, used to convert the UK cap and excess",
)


def gbp_pence_to_eur_cents(pence: int) -> int:
    """Convert at the fixed ECB rate, rounded to the nearest cent (half up)."""
    return int((Decimal(pence) / ECB_GBP_PER_EUR).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Regime:
    code: str
    name: str
    status: Status
    covered_victims: frozenset[VictimType]
    covered_kinds: frozenset[str] | None  # None: every APP scam kind
    cap_cents: int | None  # per claim, in euro cents; None: no cap
    max_excess_cents: int  # the most a sending PSP may deduct from the victim's refund
    receiving_share: Decimal  # share of the refund paid by the receiving PSP
    # When the sending PSP does not deduct the excess, the receiving PSP may lower its own
    # contribution by this amount (UK: 50% of the maximum excess).
    receiving_deduction_without_excess_cents: int
    recovery: Recovery
    method: Method
    sources: tuple[Source, ...]
    notes: tuple[str, ...] = ()


UK_PSR = Regime(
    code="UK_PSR",
    name="UK mandatory APP scam reimbursement (PSR)",
    status=Status.IN_FORCE,
    covered_victims=frozenset(
        {VictimType.CONSUMER, VictimType.MICROENTERPRISE}
    ),  # also charities, not simulated
    covered_kinds=None,
    cap_cents=gbp_pence_to_eur_cents(8_500_000),  # £85,000
    max_excess_cents=gbp_pence_to_eur_cents(10_000),  # £100
    receiving_share=Decimal("0.5"),
    receiving_deduction_without_excess_cents=gbp_pence_to_eur_cents(5_000),  # £50
    recovery=Recovery.FIRST_HOP,
    method=Method.REFUND_SPLIT,
    sources=(
        Source(
            "PSR, APP fraud reimbursement protections (consumer page)",
            "https://www.psr.org.uk/information-for-consumers/app-fraud-reimbursement-protections/",
            True,
            "scope (individuals, microenterprises, charities), start 7 October 2024, cap "
            "£85,000, optional excess up to £100, gross-negligence and complicity exceptions",
        ),
        Source(
            "PSR, PS24/7 Confirming the maximum level of reimbursement",
            "https://www.psr.org.uk/publications/policy-statements/ps247-faster-payments-app-scams-reimbursement-requirement-confirming-the-maximum-level-of-reimbursement/",
            True,
            "cap of £85,000 per claim from 7 October 2024",
        ),
        Source(
            "PSR, APP scams (overview)",
            "https://www.psr.org.uk/our-work/app-scams/",
            True,
            "cost split 50:50 between sending and receiving PSP",
        ),
        Source(
            "PSR, APP scams policy clarifications",
            "https://www.psr.org.uk/our-work/app-scams/policy-clarifications/",
            True,
            "receiving PSP may deduct 50% of the maximum excess; repatriated funds shared by "
            "the split; with mule accounts only the victim-to-first-mule payment is in scope "
            "and the PSP of the first mule is the receiving PSP",
        ),
        ECB_RATE_SOURCE,
    ),
    notes=(
        (
            "Applies to UK Faster Payments and CHAPS in sterling. Applied here as a what-if to "
            "simulated euro payments, with the cap and excess converted at the ECB rate."
        ),
    ),
)

EU_PSR_PROVISIONAL = Regime(
    code="EU_PSR_PROVISIONAL",
    name="EU Payment Services Regulation, Council position at first reading (not in force)",
    status=Status.PROVISIONAL,
    covered_victims=frozenset(VictimType),  # art. 87 and 68 protect every payer
    covered_kinds=None,
    cap_cents=None,
    max_excess_cents=0,
    receiving_share=Decimal(0),
    receiving_deduction_without_excess_cents=0,
    recovery=Recovery.FIRST_HOP,
    method=Method.EU_PSR,
    sources=(
        Source(
            "Council of the EU, Position at first reading on the Payment Services Regulation, "
            "document 8543/26 of 21 October 2026",
            "https://data.consilium.europa.eu/doc/document/ST-8543-2026-INIT/en/pdf",
            True,
            "art. 87(3): both PSPs must monitor, the payer's PSP before execution and the payee's "
            "PSP before funds are made available; a PSP that does not is liable, and the payer's "
            "PSP refunds when it cannot show both monitored. Art. 68(2): with objectively "
            "justified suspicion, not solely from Verification of Payee, the payer's PSP must "
            "refuse an instant payment, otherwise the payer bears no loss; an unusual order is "
            "not by itself such a reason (art. 68(4)). Art. 60: full refund to a consumer "
            "manipulated through channels attributed to its PSP, within 15 business days, unless "
            "the consumer acted fraudulently or with gross negligence. Art. 50(2): a transaction "
            "initiated or modified by a third party without the payer's consent is deemed "
            "unauthorised (8221/26: art. 49(1a)). Art. 27(1): articles 50(2), 60, 68 and 87 are "
            "not among those business users may contract out of. Art. 82(1): a PSP that pays "
            "under arts. 57, 58, 60, 68(2), 73(3), 79, 80 or 87 has recourse against the PSP the "
            "liability is attributable to",
        ),
        Source(
            "Council of the EU, final compromise text, document 8221/26 of 17 April 2026, and "
            "'I' item note 8220/26",
            "https://data.consilium.europa.eu/doc/document/ST-8221-2026-INIT/en/pdf",
            True,
            "the same rules under earlier article numbers (59, 65, 83, 49)",
        ),
        Source(
            "Council of the EU, press release of 27 November 2025",
            "https://www.consilium.europa.eu/en/press/press-releases/2025/11/27/payment-services-council-and-parliament-agree-to-step-up-the-fight-against-fraud-and-increase-transparency/",
            True,
            "provisional political agreement",
        ),
    ),
    notes=(
        (
            "Not in force: the Council adopted its first-reading position on 29 October 2026 "
            "(list of 'A' items 14536/26); the Parliament's second reading was still pending."
        ),
        (
            "Interpretation: a payment the PSP's own monitoring warned about counts as "
            "objectively justified suspicion only if a rule other than unusualness (new payee, "
            "amount, balance share) and Verification of Payee fired."
        ),
        (
            "Art. 73(3), the payee PSP holding back and returning suspicious incoming funds, is "
            "modelled by the FULL_CHAIN policy's incoming screen; the screen's rules are this "
            "project's, not the Regulation's."
        ),
        (
            "Art. 82(1) gives the paying PSP recourse against the PSP the liability is "
            "attributable to, for example a payee's PSP that did not monitor. That recourse is "
            "not modelled: the payer's PSP keeps the loss here."
        ),
    ),
)

NO_REFUND = Regime(
    code="NO_REFUND",
    name="No reimbursement rule",
    status=Status.BASELINE,
    covered_victims=frozenset(),
    covered_kinds=frozenset(),
    cap_cents=None,
    max_excess_cents=0,
    receiving_share=Decimal(0),
    receiving_deduction_without_excess_cents=0,
    recovery=Recovery.FIRST_HOP,
    method=Method.NONE,
    sources=(),
    notes=("The victim bears every loss that is not recovered.",),
)

BR_MED = Regime(
    code="BR_MED",
    name="Brazil Pix Special Return Mechanism (MED) with funds recovery",
    status=Status.IN_FORCE,
    covered_victims=frozenset(),  # MED returns blocked money; no PSP refunds the loss
    covered_kinds=frozenset(),
    cap_cents=None,
    max_excess_cents=0,
    receiving_share=Decimal(0),
    receiving_deduction_without_excess_cents=0,
    recovery=Recovery.TRACING,
    method=Method.NONE,
    sources=(
        Source(
            "Banco Central do Brasil, Resolução BCB nº 493, de 28 de agosto de 2025",
            "https://www.bcb.gov.br/estabilidadefinanceira/exibenormativo?tipo=Resolu%C3%A7%C3%A3o%20BCB&numero=493",
            True,
            "receiving PSP blocks the requested amount or the available balance (art. 41-D); "
            "funds recovery started by the payer's PSP on well-founded suspicion of fraud after "
            "the payer's complaint (art. 78-N); in effect on publication, 29 August 2025; funds "
            "recovery optional from 23 November 2025 and mandatory for transactional-account "
            "providers from 2 February 2026 (art. 121)",
        ),
        Source(
            "Banco Central do Brasil, Manual Operacional do DICT, version 8.5, section 20",
            "https://www.bcb.gov.br/content/estabilidadefinanceira/pix/Regulamento_Pix/X_ManualOperacionaldoDICT.pdf",
            True,
            "tracking graph from the contested payment; immediate blocks up to the available "
            "balance at every prioritised receiving PSP; returns in sequence to the original "
            "payer up to the contested amount; 80 days to contest",
        ),
    ),
    notes=(
        (
            "Applied as a what-if to simulated euro payments. MED recovers money along the path; "
            "it does not make any PSP pay for the loss."
        ),
        (
            "Not modelled: re-blocking when new money reaches a blocked account, the DICT's own "
            "prioritisation algorithm (the simulation's trace is used instead) and the analysis "
            "step in which a receiving PSP may reject a notification."
        ),
    ),
)

US_REG_E = Regime(
    code="US_REG_E",
    name="United States federal rules (Regulation E)",
    status=Status.IN_FORCE,
    # Regulation E protects consumers against unauthorised transfers only. In every simulated
    # scam the victim initiates the payment, so no simulated case is covered.
    covered_victims=frozenset(),
    covered_kinds=frozenset(),
    cap_cents=None,
    max_excess_cents=0,
    receiving_share=Decimal(0),
    receiving_deduction_without_excess_cents=0,
    recovery=Recovery.FIRST_HOP,
    method=Method.NONE,
    sources=(
        Source(
            "Regulation E (Electronic Fund Transfers), 12 CFR 1005.2(m), via eCFR",
            "https://www.ecfr.gov/current/title-12/chapter-X/part-1005/subpart-A/section-1005.2",
            True,
            "an unauthorised electronic fund transfer is one initiated by a person other than "
            "the consumer without actual authority; a payment the consumer initiates after being "
            "deceived is not one",
        ),
        Source(
            "U.S. Faster Payments Council, Instant Payments Fraud Dispute Resolution: Guiding "
            "Principles for the U.S., May 2026",
            "https://fasterpaymentscouncil.org/userfiles/2080/FSWG_Instant%20Payments%20Fraud%20Dispute%20Resolution_05-15-2026%20Final.pdf",
            False,
            "RTP and FedNow rules address unauthorised fraud, applying Regulation E for "
            "consumers; fraudulently induced authorised payments fall into regulatory gaps",
        ),
    ),
    notes=(
        (
            "Federal rules only, as read on 4 December 2026. Voluntary bank or network refund "
            "policies, state law, and UCC Article 4A for business payments are not modelled."
        ),
        (
            "Applied as a what-if to euro payments; US rails use dollars and routing numbers, "
            "not IBANs. For the simulated scams the outcome equals NO_REFUND."
        ),
    ),
)


def _bgb(section: str, supports: str) -> Source:
    return Source(
        f"Bürgerliches Gesetzbuch, section {section}, via gesetze-im-internet.de",
        f"https://www.gesetze-im-internet.de/bgb/__{section}.html",
        True,
        supports,
    )


DE_BGB = Regime(
    code="DE_BGB",
    name="Germany today (BGB, transposing the Payment Services Directive 2)",
    status=Status.IN_FORCE,
    # The refund duty covers unauthorised payments only. In every simulated scam the victim
    # consents to the payment, so no simulated case is covered.
    covered_victims=frozenset(),
    covered_kinds=frozenset(),
    cap_cents=None,
    max_excess_cents=0,
    receiving_share=Decimal(0),
    receiving_deduction_without_excess_cents=0,
    recovery=Recovery.FIRST_HOP,
    method=Method.NONE,
    sources=(
        _bgb(
            "675j",
            "a payment is effective against the payer only with the payer's consent "
            "(authorisation)",
        ),
        _bgb(
            "675u",
            "for an unauthorised payment the payer's PSP must refund the amount by the "
            "end of the next business day",
        ),
        _bgb(
            "675v",
            "for unauthorised payments the payer is liable up to EUR 50, or in full "
            "after fraud or gross negligence",
        ),
        _bgb("675p", "a payment order cannot be revoked once the payer's PSP has received it"),
        _bgb(
            "676b",
            "claims about unauthorised payments are excluded if not reported within 13 months",
        ),
    ),
    notes=(
        (
            "Statutes only, as read on 4 December 2026. Case law, damages claims for breached "
            "duties of care, and the Verification of Payee rules of the Instant Payments "
            "Regulation are not modelled; every simulated payment gets a payee-name check."
        ),
        (
            "Other EU countries transpose the same Directive, but only the German text was read. "
            "For the simulated scams the outcome equals NO_REFUND."
        ),
    ),
)

REGIMES = (UK_PSR, EU_PSR_PROVISIONAL, NO_REFUND, BR_MED, US_REG_E, DE_BGB)


@dataclass(frozen=True)
class Assumptions:
    """Facts the simulation does not know. Each one changes the outcome and is printed."""

    sending_psp_applies_excess: bool = True
    victims_report_to_police_and_psp: bool = True
    # EU art. 60 needs the fraudster to have used channels attributed to the victim's PSP
    # (for example a spoofed phone number). Whether the simulated fraudsters did is unknown.
    impersonation_via_bank_channels: bool = True
    # Only the FULL_CHAIN policy screens incoming payments before they are credited, which EU
    # art. 87(3) requires of the payee's PSP. Switching this on treats every scored case as if
    # the payee's bank had screened it.
    receiving_banks_monitor_incoming: bool = False
    # Ignoring a bank warning is not gross negligence by itself under the UK rules, which set
    # a high bar. Switching this on is a sensitivity test, not a reading of the rules.
    ignored_warning_is_gross_negligence: bool = False


# Rules that signal more than an unusual payment or a payee-name result (EU art. 68(2) and (4)).
SUSPICION_RULES = frozenset({"FRESH_RECEIVER", "PASS_THROUGH"})


@dataclass(frozen=True)
class Allocation:
    case_id: str
    regime: str
    covered: bool
    reason: str
    loss_cents: int  # paid amount minus money recovered: what the parties share between them
    victim_cents: int
    sending_psp_cents: int
    receiving_psp_cents: int
    refunded_cents: int = 0  # paid out to the victim by the PSPs before recoveries
    excess_cents: int = 0
    above_cap_cents: int = 0


@dataclass(frozen=True)
class Totals:
    regime: str
    cases: int
    covered: int
    loss_cents: int
    victim_cents: int
    sending_psp_cents: int
    receiving_psp_cents: int
    allocations: list[Allocation] = field(default_factory=list)

    @property
    def psp_cents(self) -> int:
        return self.sending_psp_cents + self.receiving_psp_cents


def allocate(case: CaseOutcome, regime: Regime, assumptions: Assumptions) -> Allocation | None:
    """Share the loss of one paid scam. Returns None for a scam payment that was never made."""
    if not case.executed:
        return None
    paid = case.attempted_cents
    recovered = (
        case.recovered_cents
        if regime.recovery is Recovery.TRACING
        else case.recovered_first_hop_cents
    )
    loss = paid - recovered
    victim_type = VictimType(case.victim_type)

    def uncovered(reason: str) -> Allocation:
        return Allocation(case.case_id, regime.code, False, reason, loss, loss, 0, 0)

    if regime.method is Method.EU_PSR:
        reason = _eu_rule(case, assumptions)
        if reason is None:
            return uncovered("no EU rule moves this loss to a PSP")
        # The payer bears no loss; the payer's PSP pays it, after the money it recovered.
        return Allocation(
            case.case_id, regime.code, True, reason, loss, 0, loss, 0, refunded_cents=paid
        )

    if victim_type not in regime.covered_victims:
        return uncovered(f"victim type {victim_type.value} not covered")
    if regime.covered_kinds is not None and case.kind not in regime.covered_kinds:
        return uncovered(f"scam kind {case.kind} not covered")
    if not assumptions.victims_report_to_police_and_psp:
        return uncovered("not reported to the police and the PSP")
    if assumptions.ignored_warning_is_gross_negligence and case.warned_and_ignored:
        return uncovered("ignored a warning, treated as gross negligence (sensitivity)")

    capped = paid if regime.cap_cents is None else min(paid, regime.cap_cents)
    above_cap = paid - capped
    excess = min(regime.max_excess_cents, capped) if assumptions.sending_psp_applies_excess else 0
    refunded = capped - excess

    # Rounded down: when the refund has an odd cent, the sending PSP, which pays the victim,
    # carries it. This rounding rule is this project's choice.
    receiving = int(
        (Decimal(refunded) * regime.receiving_share).to_integral_value(rounding=ROUND_DOWN)
    )
    if not assumptions.sending_psp_applies_excess and regime.receiving_share > 0:
        receiving = max(0, receiving - regime.receiving_deduction_without_excess_cents)
    sending = refunded - receiving

    # Recovered money first covers what the PSPs paid, shared by their split; PSPs may not keep
    # more than they paid, so any rest goes back to the victim.
    to_psps = min(recovered, refunded)
    receiving_back = (to_psps * receiving) // refunded if refunded else 0
    sending_back = to_psps - receiving_back
    victim_back = recovered - to_psps

    return Allocation(
        case_id=case.case_id,
        regime=regime.code,
        covered=True,
        reason="covered",
        loss_cents=loss,
        victim_cents=paid - refunded - victim_back,
        sending_psp_cents=sending - sending_back,
        receiving_psp_cents=receiving - receiving_back,
        refunded_cents=refunded,
        excess_cents=excess,
        above_cap_cents=above_cap,
    )


def _eu_rule(case: CaseOutcome, assumptions: Assumptions) -> str | None:
    """The first EU rule that makes the payer's PSP carry the loss, or None."""
    sender_monitored = case.decision is not None  # the simulation scores only when monitoring
    receiver_monitored = case.receiver_screened or assumptions.receiving_banks_monitor_incoming
    if not (sender_monitored and receiver_monitored):
        return "art. 87(3): monitoring by both PSPs not shown"
    if case.decision == "WARN" and SUSPICION_RULES & set(case.reasons):
        return "art. 68(2): executed despite justified suspicion"
    if (
        case.kind == "SAFE_ACCOUNT"
        and VictimType(case.victim_type) is VictimType.CONSUMER
        and assumptions.impersonation_via_bank_channels
        and assumptions.victims_report_to_police_and_psp
        and not (assumptions.ignored_warning_is_gross_negligence and case.warned_and_ignored)
    ):
        return "art. 60: PSP impersonation refund"
    return None


def totals(cases: list[CaseOutcome], regime: Regime, assumptions: Assumptions) -> Totals:
    allocations = [a for a in (allocate(c, regime, assumptions) for c in cases) if a is not None]
    return Totals(
        regime=regime.code,
        cases=len(allocations),
        covered=sum(a.covered for a in allocations),
        loss_cents=sum(a.loss_cents for a in allocations),
        victim_cents=sum(a.victim_cents for a in allocations),
        sending_psp_cents=sum(a.sending_psp_cents for a in allocations),
        receiving_psp_cents=sum(a.receiving_psp_cents for a in allocations),
        allocations=allocations,
    )
