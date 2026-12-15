# Bancartero

Turn Costa Rican bank notification emails into structured transaction events, without giving an automation tool your mailbox or bank login.

**Status: design.** No image is published and no bank format is certified yet. See the [implementation plan](docs/implementation-plan.md) for milestones and acceptance tests.

Bancartero (*banco* + *cartero*) will run as a self-hosted Python service. Use the same Docker image to parse a message offline or watch a mailbox over IMAP. The reader reports what the bank said; the receiving application decides how to book it. A card authorization is not proof of settlement.

The first targets are BAC Credomatic and Promerica. The project will adapt selected parsing logic from [Movo](https://github.com/jbrown230/Movo) and contribute new formats where practical. No YNAB account, Hermes installation or language model will be required.

**Privacy:** Never submit real bank emails, screenshots, headers, account data or credentials in issues, commits or test fixtures. Reconstruct the relevant layout using fictitious data.

[MIT license](LICENSE)
