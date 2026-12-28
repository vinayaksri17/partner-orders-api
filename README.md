# Partner Orders API

A small service that takes food orders from delivery partners, shows them to the right kitchen, and tells the partner when the status changes, even after an outage.

Product decisions, user stories, acceptance criteria and the roadmap are in [`PRODUCT.md`](PRODUCT.md).

## What it handles

- **Webhooks:** requests are signed (HMAC-SHA256) and refused when forged or over five minutes old.
- **Duplicates:** the same order sent again is kept once.
- **Login:** hashed passwords and sessions that end after eight hours. Staff see only their own kitchen's orders.
- **Failed updates:** four tries over about 36 minutes, then the update is parked for a person.

## Checks

- Seven acceptance tests, one or more for each user story.
- Every push runs the tests on Linux, builds the Docker image, starts it and calls `/health`.
- `demo.py` sent 2,400 requests with 400 duplicates: 2,000 orders stored, 14 ms at the 95th percentile on a laptop, without a network in between.

## Limits

This is a demonstration with no real partner connected and no public deployment. It uses SQLite, so one server only. `send_updates` needs a scheduler to call it every minute.

## Run

```bash
pip install -r requirements.txt
pytest
uvicorn app:app --reload
```
