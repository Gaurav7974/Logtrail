# Using the LogTrail console

Open [the console](http://127.0.0.1:8022/). Use **Ctrl K** to search across the different screens. Choose where to search, then enter a booking reference, payment ID, request ID or event name as appropriate. The top refresh button reloads the current selection. The health indicator checks the application and MySQL once a minute while the tab is visible.

## A five-minute walkthrough

1. Pick a 7, 14 or 30 day window. Use **View daily data** to open one count and inspect matching reservations. The two lines show rooms booked overnight and scheduled departures. Arrival and departure counts use confirmed, checked-in and checked-out reservations. The window ends today in IST. Pending and cancelled stays are excluded from these charts. Recent reservations always show the latest six records.
2. Open a booking. Check its dates and current status, then follow **Payment history**. Compare application amounts, timestamps and references with the independent gateway records. Use a fresh synthetic booking to exercise the actions without changing seeded records.
3. Open **API activity**, filter by method and status group and select a request. The summary uses completed /api/ calls in the current log window. P95 is the nearest rank in ascending order. An HTTP error is counted even when it was an expected test response. The health indicator only establishes basic reachability.
4. In **Request traces**, check elapsed times and UTC source lines. Select **View log lines** to see the matching events. Filter by severity or event. If needed, use the command-line technique in [logging.md](logging.md) on the original file. Choose a timestamp when a request ID has been reused. Every new HTTP attempt carries a distinct occurrence ID in the log. Older records use best-effort grouping. The UTC window includes the final selected minute. For API activity the window uses completion times, while logs use individual event times.
5. Bookmark a specific event and select a worksheet. Write your own notes in **Investigations**. Export the worksheet as Markdown before leaving the machine. Browser drafts are separate from the [worked investigation](../investigations/RCA-001.md).

## Daily review

Use the front desk queues to see confirmed arrivals today, checked-in guests due to leave today and all pending bookings. **View all** preserves the queue filter. Confirm the displayed dates after changing availability. Review financial actions before committing them and use **Open trace** on the returned booking page for the POST request. Use **Payment history** for all attempts and **Compare** for one payment. Collected and refunded figures cover successful records across the booking, independent of the list filters.

Use **Endpoint breakdown** in API activity to compare calls, errors and maximum latency. **Slowest trace** opens the corresponding attempt. The trace list hides successful page reads and health checks by default. Select the checkboxes to include them. Search directly by ID to include matching events even if hidden by default.

## How to read the numbers

Payment success counts successful attempts divided by all attempts initiated during the selected IST window. The payment list uses the same creation dates. Net revenue uses successful payment and refund settlement dates instead. Select the revenue card for the daily breakdown and a date for its entries. The dashboard rounds revenue to whole rupees. The report shows exact amounts. Booking and settlement information comes from MySQL. The log tools read up to the latest 10,000 lines of the configured file and preserve original line numbers. Health checks are hidden from the default results. Historical seed rows may have no request trace.

## Privacy and limits

The local lab has no user authentication. Keep the loopback port bindings. APP_MODE=demo hides and rejects diagnostic, payment-ledger and worksheet pages. LOG_TARGET=file or both is necessary for local log exploration. API calls made by the temporary Newman instances use separate stdout logs. Use the standard traffic generator against the main app to populate the local file.

Drafts and bookmarks use this browser profile’s local storage for this exact origin. They are not shared across devices or included in a source ZIP. Avoid private browsing for work you want to keep. Export before clearing storage or changing hostnames. Markdown is a personal copy, not an automatic submission. No case analysis or answers are generated.
