# Tracing one request

Each application line is one JSON object. Use the browser Network tab or Postman response headers to capture an ID. Use a fresh opaque token per request. Never put personal information or secrets in IDs. A single 1–64 character token using letters, digits, dots, underscores or hyphens is accepted. Long phone-like numeric values, invalid values and repeated headers get a generated ID.

```powershell
$id = 'paste-response-id-here'
Select-String -Path logs/app.log -SimpleMatch $id | Format-Table LineNumber,Line -Wrap
```

Read the full group before drawing a conclusion. Interleaved lines can belong to different users. Follow a booking across requests by reservation ID. Preserve original line numbers and UTC values when making a timeline. Business reports use IST, five hours and thirty minutes ahead of UTC.

| Field | Meaning |
|---|---|
| ts | UTC event time with milliseconds |
| level | INFO for normal activity, WARNING for rejections or rollbacks, ERROR for server failures |
| request_id | Correlation token, null for out-of-request work |
| event, message | Stable event name and short description or state |
| method, path | HTTP verb and matched route template. Path is available at completion |
| http_status, duration_ms | Response status and elapsed time to response headers |
| reservation_id, payment_id, refund_id | Related records when available |
| error_code | Machine-readable reason when available |

Start with request_start and request_end. Service events include reservation_created, reservation_updated, payment_initiated, payment_replayed, gateway_response, payment_updated, refund_initiated and refund_result. transaction_rollback describes a reverted transaction. unhandled_error records an unexpected failure without dumping the exception. A log line alone does not establish settlement.

The logger excludes query strings, bodies, credentials and raw paths. LOG_TARGET selects file, stdout or both. Compose writes local files to logs/app.log. Keep logs private and rotate them between exercises.
