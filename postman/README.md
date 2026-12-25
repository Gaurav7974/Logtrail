# Run the collection

Import lab.postman_collection.json and local.postman_environment.json. Select LogTrail local and confirm baseUrl points to the local lab. Start with the **success** folder in Collection Runner. Run each folder from its first request. The scripts select dates, a free room and a fresh synthetic guest, then save identifiers. All writes persist.

For all three modes, run `python scripts/run_postman.py` from the project root with the built app image and seeded Compose database running. Docker runs Newman in temporary containers and uses private app instances on the lab network. The regular app keeps its configuration. Newman stops on the first failed assertion.

For manual runs set GATEWAY_MODE in .env to the folder name and run `docker compose up -d --force-recreate --wait app` after each change.

| Folder | What to expect |
|---|---|
| success | Booking and payment checks, replay and cancellation. Negative controls expect 400, 404 or 409 |
| decline | A deliberate 409 and a recorded failed attempt |
| timeout_after_charge | A deliberate 504 followed by a separate verification request |

Restore success and recreate the app when finished. These are mock API contract checks. An expected HTTP error passes only if its status, error body and trace match. Run pytest separately for concurrency.
