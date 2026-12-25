# LogTrail — live demonstration

## Five-minute live demonstration

Use the local lab with synthetic records. Keep two PowerShell windows in the project directory. Run the setup in [SETUP.md](../SETUP.md) first.

**1. Establish the environment.** Open the dashboard and show the date and mode. Send a request with a unique correlation ID and retain the response headers.

```powershell
$id = "demo-$([guid]::NewGuid())"
$response = Invoke-WebRequest http://127.0.0.1:8022/health -Headers @{"X-Request-ID" = $id}
$response.StatusCode
$response.Headers["X-Request-ID"]
$response.Content
```

Explain what this probe checked and which booking operations remain untested.

**2. Create ordinary activity.** From the first window, with the local virtual environment active, run the following command.

```powershell
python scripts/traffic.py --count 50 --rate 3 --seed 42
```

In the second window, open a reservation from the list while traffic runs. In browser developer tools, select the document request in Network and copy its response header `X-Request-ID`. Search the log for that ID and then for the earlier health request.

```powershell
Select-String -Path logs/app.log -SimpleMatch $id | Format-Table LineNumber, Line -Wrap
```

**3. Demonstrate a control.** Run the success folder in [Postman](../postman/README.md). Before each request, state the expected HTTP status and the business rule it checks. Select a response, match its header to the log and explain which service events belong to that request. Compare this with the scope of the simultaneous tests in pytest.

**4. Explain the evidence.** Pick any two adjacent events. Are they related? Which timestamp is UTC? Which data could independently confirm a state change? What evidence would make you revise your explanation? Use the observed results, even if a check failed.

## Investigation practice

Review [the worked case](../investigations/RCA-001.md), then use RCA-002 or RCA-003 for a new complaint. Keep a private copy of the original logs before running any reproduction. Record the environment, reference date, request IDs, line numbers and timestamps. Redact contact information and secrets before sharing any evidence.

Write down competing explanations before attempting to reproduce the behaviour. Change one condition at a time on disposable data. Record the expected and actual results independently. Avoid giving an AI the case until you have written your own first draft.

## Repeatability

The seed controls the sequence of synthetic choices for the same IST day, available rooms and database state. Identifiers, timings and stored records change between runs. The count is an HTTP request budget. The final journey can end at a normal intermediate state. A paid cancellation invokes the existing refund workflow. A short run may omit some operations.

The client uses literal loopback addresses, ignores proxy settings, never follows redirects and stops at the first HTTP or response error. Use only a local test lab with the normal gateway setting. Writes persist. Never point a local port forward at a public system.
