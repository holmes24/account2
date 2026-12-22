# Supervisor mobile access

## Accounts setup

In Expenses → Supervisor links, choose the correct supervisor by ID and ULB. Make a private link. Anyone with that link can act as the supervisor, so share it individually and rotate it if lost. Turning it off also disables WhatsApp intake for that supervisor. Never expose the Accounts port. Serve field_server:app alone behind trusted HTTPS with access logs and request inspection disabled for private paths. Use a stable host and a matching public address in Supervisor links. Avoid public test tunnels with real receipts.

On a personal phone, open the link in Chrome or Safari and choose Add to Home Screen. This is a mobile web app. Network access is required for uploads, submission and opening the app. Wait for Saved before switching devices. Use only one device at a time.

## Everyday workflow

1. Send bills with the camera or gallery. Use Payment QR for merchant codes. Sending a QR does not transfer money. Accounts must verify a real payment before allocating it.
2. Recent uploads lists the latest 60 personal receipts and 60 QR records. Readable means an amount and date were detected. Accounts may still need to review the item. Unclear means information is missing or uncertain. Processed includes bills filed with the sheet or declined by Accounts.
3. In Expenses choose your period. Type amounts under the date and expense. Tap a filled cell, then Bill & details for its photo, distance and payer. Choose uploaded bill reuses the original. Always verify the bill number, amount and date. Use Add expense for another bill in the same cell. Multiple bills in a cell show their combined total. Select an individual item to edit it.
4. Missing bills lists out-of-pocket entries without photos, including those marked No bill. Attach evidence or indicate that it will come later. Accounts can still request evidence after submission.
5. Check and send the full sheet once. An automatic Accounts draft is separate from the supervisor declaration. Accounts compares them before approval. Use weekly Wages for regular teams. FE counts come from Scanify. Paper sheet accepts an existing file.
6. If a QR was confirmed by Accounts, match the same payment to the corresponding expense. Do not record it a second time.

## Interakt inbound WhatsApp

The training workspace runs on localhost port 18786. For a local rehearsal run **Run Interakt rehearsal.cmd** with the sample files in outputs/Demo-Interakt. This test uses a temporary database, simulated inbound messages, simulated downloads and the actual local document reader. For an interactive import, choose Expenses → Supervisor links → WhatsApp setup beside the correct supervisor. Import attachment saves the file into that supervisor's workflow. This action creates real workspace records and is logged against the operator.

### Connecting a number

1. Start Accounts first to initialize the database and queue worker. For training, use Start training Accounts.cmd and Start training supervisor links.cmd. The latter runs field_server on 18787 and opens an ngrok tunnel with request inspection disabled. The ordinary supervisor launcher uses a different database and port 8786. Do not expose Accounts.
2. As Signatory, open Expenses → Supervisor links → WhatsApp · Interakt. Save the same secret used in Interakt or set INTERAKT_WEBHOOK_SECRET on both processes before launch. A secret saved in the application is a local file under the workspace secrets directory. Restrict Windows account access and exclude this directory from transfers. Do not send the API key, admin phone or secret in WhatsApp. The API key is unnecessary here.
3. Under WhatsApp setup for the supervisor, link the verified sender number including country code. A phone maps to one active supervisor. Turning off the link stops intake. Unlink before reassigning a number.
4. Follow [Interakt's webhook guide](https://www.interakt.shop/resource-center/interakts-webhooks-for-customer-messages-sent-template-status/) for the incoming customer messages event on supported plans. Use the public field address with /interakt. Leave any other integration intact. Verify the address after a restart.
5. Test one attachment, then Refresh messages. Unknown numbers and disabled links are ignored. A signed event is queued before download. Delivery IDs prevent replay. Short-lived media links are cleared on completion or after retries. Job Check means the attachment needs attention. Check the original in Interakt before manually importing it. Accounts must remain running for processing.

### Captions

- Bill for a receipt, particularly if a merchant QR is printed on it. Clear eligible photos can enter an unlocked draft. PDFs, uncertain totals, suspected duplicates and missing details need review. Verify handwriting and names against the original.
- QR for a merchant code. Unlabeled UPI images can be detected automatically. Payment stays pending until Finance checks the actual transfer. No money is sent.
- Wages 14/12/2026 to 20/12/2026 or Expenses 21/12/2026 to 31/12/2026 for a sheet photo or Excel file. Use explicit dates especially for older sheets. Without dates a labeled photo uses the receipt week or expense cycle. An Excel workbook can supply the work period or expense dates. Send one ULB and period at a time.
- For a photographed expense sheet, review suggested dated category and amount rows, add omitted lines and confirm the comparison under Bill photos. Wage photo readings need confirmation against the source. Dense or unclear handwriting may require manual entry. For accurate totals use the private sheet links or structured Excel.

No outgoing messages or bank integrations are enabled. Use training samples on temporary tunnels and a stable managed HTTPS endpoint for production.
