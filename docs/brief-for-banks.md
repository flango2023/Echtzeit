# Echtzeit in one page

For fraud, payments and product teams at banks and fintechs. Version 0.1, November 2026.

## The question

Instant payments settle in seconds and cannot be recalled. When a customer is tricked into
paying a scammer, someone carries the loss: the customer, the customer's bank, or the bank
that holds the mule account. The answer now depends on the rules in force. The UK splits most
losses between the two banks, the EU is negotiating new rules, and Brazil relies on recovering
the money. Prevention choices, such as scoring outgoing payments, freezing money or screening
incoming payments, change both the loss and its split.

## What Echtzeit does

Echtzeit simulates SEPA Instant payments between fictional banks. It runs a double-entry
ledger, ISO 20022 `pacs.008` and `pacs.002` messages, payee-name checks, a transparent risk
score, money mules, and tracing and freezing of stolen money. It then applies four regimes to
the same scam cases: the UK reimbursement rules, the EU Council's first-reading text of the
Payment Services Regulation, Brazil's MED, and no refund. Every published number is generated
by code from a fixed seed.

## What it shows (median over ten seeds)

| | No scoring | Sending bank scores | Plus screening of incoming payments |
|---|---|---|---|
| Scam money lost | 63.0% | 17.8% | 0.8% |
| Normal payments warned or blocked | 0% | 5.3% | 5.3% |
| Normal payments held back by the receiving bank | 0% | 0% | 0.7% |
| Victims' share under the UK rules | 16.9% | 3.8% | 0.1% |

- Under the EU Council text, the victim's bank carries every loss unless both banks monitored
  the payment (art. 87(3)). Only when the receiving bank also screens do the rules on
  suspicion and impersonation decide instead.
- At the EU fraud rate of about one fraudulent credit transfer in 50,000 (EBA and ECB, 2025),
  sending-side scoring would flag about 3,700 normal payments for each scam payment. The
  simulation's own scam share hides that cost.
- With scam amounts around the EBA-ECB average of EUR 2,155, sending-side scoring loses more
  (median 25.4% against 17.8%).

Full tables, assumptions and sources: [scenarios-seed-7.md](results/scenarios-seed-7.md) and
the [README](../README.md).

## What it does not claim

- The results are not evidence about real fraud. The same author wrote the scenarios and the
  risk rules, so the results are circular by construction, and every probability, delay and
  amount is an assumption.
- The EU text is not in force and may change. Nothing here is legal advice.
- No real customer data, bank or payment scheme is involved.

## How a team could use it

- Compare prevention policies against liability regimes on identical cases, before a rule
  change takes effect.
- See what a lower loss costs in warnings to normal customers and in held-back payments.
- Change the risk points and thresholds (`RiskConfig`) or the scenario assumptions
  (`ScenarioConfig`) and regenerate every table.
- Run the authenticated HTTP API, in which each simulated bank sees only its own customers.

Open source under the Apache License 2.0. Code, tests and design notes:
[github.com/flango2023/Echtzeit](https://github.com/flango2023/Echtzeit). Questions and
proposals: [open an issue](https://github.com/flango2023/Echtzeit/issues).
