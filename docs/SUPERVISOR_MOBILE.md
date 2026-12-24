# Supervisor mobile access

## Accounts setup

In Expenses → Supervisors → Supervisor links, choose the correct supervisor by ID and ULB. Make a private link. Anyone with that link can act as the supervisor, so share it individually and rotate it if lost. Turning it off also disables WhatsApp intake for that supervisor. Never expose the Accounts port. Serve field_server:app alone behind trusted HTTPS with access logs and request inspection disabled for private paths. Use a stable host and a matching public address in Supervisor links. Avoid public test tunnels with real receipts.

On a personal phone, open the link in Chrome or Safari and choose Add to Home Screen. This is a mobile web app. Network access is required for uploads, submission and opening the app. Wait for Saved before switching devices. Use only one device at a time.

## Everyday workflow

1. Send bills with the camera or gallery. Use Payment QR for merchant codes. Sending a QR does not transfer money. Accounts must verify a real payment before allocating it.
2. Recent uploads lists the latest 60 personal receipts and 60 QR records. Readable means an amount and date were detected. Accounts may still need to review the item. Unclear means information is missing or uncertain. Processed includes bills filed with the sheet or declined by Accounts.
3. In Expenses choose your period. Type amounts under the date and expense. Tap a filled cell, then Bill & details for its photo, distance and payer. Choose uploaded bill reuses the original. Always verify the bill number, amount and date. Use Add expense for another bill in the same cell. Multiple bills in a cell show their combined total. Select an individual item to edit it.
4. Missing bills lists out-of-pocket entries without photos, including those marked No bill. Attach evidence or indicate that it will come later. Accounts can still request evidence after submission.
5. Check and send the full sheet once. An automatic Accounts draft is separate from the supervisor declaration. Accounts compares them before approval. Use weekly Wages for regular teams. FE counts come from Scanify. Paper sheet accepts an existing file.
6. If a QR was confirmed by Accounts, match the same payment to the corresponding expense. Do not record it a second time.

## Interakt inbound WhatsApp

The training workspace runs on localhost port 18786. For a local rehearsal run **Run Interakt rehearsal.cmd** with the sample files in outputs/Demo-Interakt. This test uses a temporary database, simulated inbound messages, simulated downloads and the actual local document reader. For an interactive import, choose Expenses → WhatsApp → Add a photo by hand. It saves the file into that supervisor's workflow. This action creates real workspace records and is logged against the operator.

### Connecting a number

Links and WhatsApp work side by side. A supervisor can use either one. Everything is on **Expenses → WhatsApp**.

1. Use a WhatsApp number that is only for bills and sheets. Interakt sends every photo on a number to its webhook address, so attendance selfies on the same number would arrive here too. If another app already uses the number, first copy its webhook address from Interakt into step 1 of **Connection**. FieldLedger then keeps messages from linked supervisors and hands every other message, unchanged and with its signature, to that app. While this is on, the other app depends on this computer. A linked supervisor's own attendance photos also stay here. Interakt's incoming-message webhook needs a plan that includes it.
2. Run **Start supervisor links.cmd** so the field server has a public https address. Do not expose Accounts. Use a fixed address for daily work, because the free ngrok address can change.
3. As Signatory, open **Connection**. Copy the address ending in `/interakt` into Interakt's Developer Settings, and save the same secret key in both places. The secret and the optional API key are kept in files under the workspace secrets folder; leave that folder out of transfers.
4. The API key turns on one short reply in Hindi and English after each photo. Without it nothing is sent.
5. Under **Supervisor numbers**, link each supervisor's number. A number belongs to one supervisor. Turning off the supervisor's link also stops their WhatsApp photos.
6. Send one photo and check it under **Messages**. **Needs Accounts** means it could not be filed. **Change** files a bill or QR that is still to be checked as something else. A photo already added to a draft, paid or sent as a sheet is not moved.
7. A number nobody linked shows under **Numbers not linked yet**. Its photo is not opened, so ask the person to send it again after linking. Accounts must be running for photos to be read.

### Reading from the attendance website

When neither Interakt nor the attendance server may change, open **Connection**, **Read photos from the attendance website**, as Signatory, and sign in with an attendance login. FieldLedger then looks at today's photo list once a minute and takes photos from linked numbers only. A manual-team login is safest, because other logins may not see photos from numbers that are not registered there. The password is not kept. Excel files do not come this way, and a number registered for attendance does not work well, because attendance keeps only its photos for the day's check-in.

### Keeping the attendance address in Interakt

The attendance app can hand over messages instead (`backend/app/fieldledger_forward.py` there). Set `FIELDLEDGER_WEBHOOK_URL` to the FieldLedger address ending in `/interakt` and `FIELDLEDGER_PHONES` to the supervisors' numbers in its `runtime.env`. Leave step 1 of **Connection** empty. The secret key here must be the one attendance uses.

### How a photo without a word is recognised

- **Payment QR:** a UPI code, unless the photo is also a readable bill with a date, item and total. Such a bill waits in Bill photos, because it may already be paid.
- **Wage sheet and expense sheet:** the heading, or the lines every sheet has (week, ULB, supervisor). The dates come from the sheet when they can be read, otherwise from the day it was sent. The dates used show under **Messages**.
- **Bill:** everything else. It is added to the draft only when the date, item and total are clear and the total fits the prices on the bill.

### Captions

The words may be in English, Hindi or Marathi (bill, QR, wages, expenses; बिल, QR, मज़दूरी, मजुरी, खर्च), written with the photo or in a message up to 10 minutes before it.

- Bill for a receipt, particularly if a merchant QR is printed on it. Clear eligible photos can enter an unlocked draft. PDFs, uncertain totals, suspected duplicates and missing details need review. Verify handwriting and names against the original.
- QR for a merchant code. Unlabeled UPI images can be detected automatically. Payment stays pending until Finance checks the actual transfer. No money is sent.
- Wages 14/12/2026 to 20/12/2026 or Expenses 21/12/2026 to 31/12/2026 for a sheet photo or Excel file. Use explicit dates especially for older sheets. Without dates a labeled photo uses the receipt week or expense cycle. An Excel workbook can supply the work period or expense dates. Send one ULB and period at a time.
- For a photographed expense sheet, review suggested dated category and amount rows, add omitted lines and confirm the comparison under Bill photos. Wage photo readings need confirmation against the source. Dense or unclear handwriting may require manual entry. For accurate totals use the private sheet links or structured Excel.

No bank integrations are enabled, and no message is sent unless replies are turned on. Use training samples on temporary tunnels and a stable managed HTTPS endpoint for production.
