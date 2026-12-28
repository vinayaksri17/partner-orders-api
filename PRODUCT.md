# Product note: partner orders

## Problem

Kitchens that sell through several delivery apps use one tablet per app. Orders get missed, and the apps show the wrong status. This is a common situation I chose as an example. I have not interviewed kitchens, so the first step below is to do that.

## Goal and measures

One screen for every partner's orders. Measures to track after launch: orders accepted within 2 minutes, status updates delivered, and duplicate orders cooked (target: none).

## User stories and acceptance criteria

| # | Story | Accepted when |
|---|---|---|
| 1 | As kitchen staff, I want every partner's orders on one screen so I don't miss any. | A signed order appears for its own kitchen and for no other. |
| 2 | As a partner, I want to resend an order safely when I'm unsure it arrived. | Sending the same order three times stores it once and says it is a duplicate. |
| 3 | As the owner, I want fake orders refused. | A wrong signature, an old request or an empty order is refused and nothing is stored. |
| 4 | As the owner, I want only my staff to see and change orders. | Wrong passwords and made-up tokens fail, and staff can't change another kitchen's order. |
| 5 | As kitchen staff, I want clear steps so the status is always right. | An order can't be marked picked up before it is accepted and ready. |
| 6 | As a partner, I want updates even if my system was down. | Failed updates retry after 1, 5 and 30 minutes, then wait for a person. |

## Acceptance test log (28 December 2026)

All six stories pass in [`test_acceptance.py`](test_acceptance.py), 7 tests in all. Issues found while testing are added here.

## Roadmap

Score = reach x impact x confidence / effort. The inputs are my estimates.

| Order | Item | Reach | Impact | Confidence | Effort (weeks) | Score |
|---|---|---|---|---|---|---|
| Now | Interview five kitchens | 5 | 3 | 100% | 1 | 15 |
| Now | Alert when an order waits over 2 minutes | 5 | 2 | 80% | 1 | 8 |
| Next | Screen for parked updates | 2 | 2 | 80% | 1 | 3.2 |
| Next | Mark an item out of stock on every app | 5 | 3 | 60% | 3 | 3 |
| Later | Menu and price sync | 4 | 3 | 50% | 5 | 1.2 |

**Left out for now:** payments, rider tracking and customer chat. Partners already do these.
