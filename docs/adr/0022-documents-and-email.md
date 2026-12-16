# ADR-0022: One look for every document, and one way to email it

- **Status:** Accepted
- **Date:** 2026-12-16
- **Deciders:** Product owner, backend
- **Related:** ADR-0005 (outbox), ADR-0015 (organisations), ADR-0016 (settings), ADR-0019 (Sales Desk quotes), ADR-0021 (statements per currency)

## Context
PDFs came in three unrelated layouts, and expenses and Sales Desk quotes had none. Invoices, quotes and purchase orders could be emailed, each with its own copy of the code; statements and Sales Desk quotes could not. Two processes could send the same email, and nobody was told when one never arrived.

## Decision
- **One layout family.** `app/common/pdf_layout.py` holds the page, colours, tables and header. `document_pdf.py`, `statement_pdf.py` and `report_pdf.py` only say what goes on the page.
- **Short numbers.** People see the reference, such as `INV-0001`, on PDFs, file names, emails, statements and Excel. The dated number stays stored and searchable. Sales Desk quotes have only one number, `QTE-20261216-001`.
- **One send path.** `app/common/document_email.py` checks the address, stops repeats, limits, audits and queues every document email. The owning service only locks its record, checks that it may be sent and moves its status.
- **A document is sent once its email is queued.** Delivery has five attempts. If all fail, the document shows `email_status: failed`, the person who sent it gets a notice, and it keeps its status.
- **Emails are claimed one by one** (`email_outbox.claimed_until`) instead of holding row locks over a batch.

## Business logic & rules
- Any member can send quotes, invoices, customer statements and Sales Desk quotes. Purchase orders and vendor statements need an admin or manager.
- An issued invoice, quote or purchase order prints the letterhead, colours, date style and payment details it was issued with. Expenses, statements and Sales Desk quotes print today's.
- A quotation never shows payment details. A Sales Desk quotation prints its stored prices and says they exclude VAT.
- One email goes to one address. The address, subject and message can be changed first; `email-draft` gives what would be sent.
- Sending again is allowed and moves no status. The same email about the same document within a minute is a repeated click and sends nothing.
- A purchase order must be approved before it is sent. An expired or declined Sales Desk quote cannot be sent.
- Replies go to the organisation's support address, or its own email when it has none. The sender is one verified address under the organisation's name.
- One person can send 60 document emails an hour and one organisation 300 (`DOCUMENT_EMAILS_PER_HOUR_*`).
- The audit trail has who sent what to whom, with the subject but not the message. Logs have neither addresses nor subjects.
- Only staging and production send real email, whatever keys are set.
- Rendering loads nothing from a network. Typed text is escaped, and an SVG logo that refers to anything outside itself is not drawn.

## Consequences
- Invoices and quotes already sent show the short number when they are downloaded again.
- An email can still go out twice if the process dies after the provider took it and before that was recorded. Losing it would be worse.
- An attachment is drawn when it is delivered, so a retry attaches the document as it is then.
- A developer who used real AWS keys in development now reads sign-in codes from the log.
