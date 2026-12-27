from . import lines

BANK = {
    "tools": ["Git", "Linux", "Postman", "Grafana", "GitHub Actions", "Sentry", "Alembic", "Nginx", "pgAdmin", "k6"],
    "summaries": lines("""
        Backend developer who likes boring, predictable services and clear logs.
        I work mostly on Python APIs and the PostgreSQL schemas behind them, with a soft spot for payment and ledger problems.
        Engineer focused on making slow endpoints fast and fragile jobs safe to run twice.
        Server side developer, comfortable owning a feature from migration to the on-call alert that watches it.
        Software engineer who came to backend through support work and still reads the tickets first.
        Python developer interested in queues, caching and keeping the database honest.
        Backend engineer who prefers small pull requests and writes the test before arguing about the design.
    """),
    "senior": lines("""
        Redesigned the {product} payout flow around idempotency keys after two duplicate transfers reached customers.
        Cut p95 latency of the {product} search endpoint from 2.4 s to 310 ms by rewriting three queries and adding a partial index.
        Split a 4,000 line order module into four services without a release freeze, keeping the old API responding during the switch.
        Introduced Alembic migrations on a schema of 70 tables that had been edited by hand for two years.
        Moved invoice generation to Celery, which stopped month end requests timing out for about 300 merchants.
        Led the {product} team's move from polling to webhooks, dropping provider API calls by 80 percent.
        Wrote the retry and dead letter handling that now recovers roughly 1,200 failed {product} messages a week.
        Mentored two junior developers through their first production releases on the {product} service.
        Added row level audit history so finance could answer disputes in minutes instead of asking engineering.
        Reduced the monthly database bill by 30 percent by archiving {product} events older than 18 months.
        Owned the on-call rota for {product} and brought night pages from nine a month to two.
        Built a rate limiter in Redis that kept one misbehaving partner from taking the public API down.
        Negotiated the API contract with the mobile team and versioned it so old app builds kept working.
        Replaced a nightly full export with incremental sync, taking the job from 3 hours to 14 minutes.
        Set up contract tests against the bank sandbox, catching two breaking changes before they shipped.
        Rebuilt authentication with short lived tokens and refresh rotation across three client apps.
        Profiled a memory leak in a long running worker and traced it to an unbounded in-process cache.
        Designed the tenant isolation checks that run on every {product} query in code review and in tests.
    """),
    "junior": lines("""
        Added pagination and filtering to six {product} list endpoints used by the web dashboard.
        Fixed around 40 bugs from the {product} support queue, mostly date handling and rounding.
        Wrote the first integration tests for the {product} login and password reset paths.
        Built a CSV import for product data that validates each row and reports the bad ones back.
        Helped move local setup into Docker Compose so a new starter could run the project the same day.
        Documented the {product} endpoints in OpenAPI, which the frontend team then used to mock responses.
        Added structured logging with a request id, which made support tickets far easier to trace.
        Implemented email notifications for failed {product} payments with a simple retry.
        Wrote a script that found 2,000 orphaned records left by an old delete bug.
        Took over the cron jobs, gave each one an alert, and discovered one had been failing for weeks.
        Built a small admin page so operations staff could resend receipts without asking a developer.
        Learned query plans the hard way after my index made the {product} report slower, then fixed it.
        Reviewed validation on the signup form's API and closed a gap that allowed empty company names.
        Ported eleven endpoints from an old Django app to FastAPI with the same response shapes.
    """),
    "projects": [
        ("tiny-ledger", "A double entry ledger library with property based tests for balance invariants."),
        ("queue from scratch", "A Redis backed job queue built to understand visibility timeouts and redelivery."),
        ("Masjid donations API", "Volunteer work: a small API and receipts generator for a neighbourhood charity."),
        ("pg explain notes", "A collection of slow queries I met, each with the plan before and after."),
        ("bus arrival bot", "A Telegram bot that scrapes timetable pages and warns students about the last bus."),
        ("flag service", "Feature flags over HTTP with percentage rollout, used by two friends' side projects."),
    ],
    "grad": lines("""
        A clinic queue system with SMS reminders, tried for one month in a private clinic in Dokki.
        An inventory tracker for pharmacy branches that synchronises when the connection returns.
        A university course registration service that handled seat conflicts with database locks.
        A food donation matching platform between restaurants and two charities.
        A parking reservation backend with simulated gate sensors.
    """),
    "certs": ["AWS Certified Developer - Associate", "PostgreSQL Associate (EDB)", "ITI Professional Training Program", "Meta Back-End Developer", "HackerRank SQL (Advanced)"],
    "repos": [
        ("payout-reconciler", "Matches bank statement lines to payouts", "Python"),
        ("invoice-pdf-service", "Generates Arabic and English invoices", "Python"),
        ("redis-rate-limit", "Token bucket limiter with tests", "Python"),
        ("clinic-queue-api", "Appointment queue API", "Python"),
        ("webhook-relay", "Retries webhooks with backoff", "Go"),
        ("pg-migration-notes", "Safe schema change recipes", "PLpgSQL"),
        ("orders-service", "Order intake API", "Python"),
        ("shortlink", "URL shortener with click counts", "Go"),
    ],
    "live": [
        ("What happens between a user clicking pay and the money being recorded?",
         "The request goes to the server and then it is saved in the database, I think.",
         "The API validates the request, writes a pending row, calls the provider and updates the row from the response.",
         "We write a pending row under an idempotency key, call the provider, and reconcile from the webhook because the response can be lost."),
        ("A page is slow only for one customer. Where do you look?",
         "Maybe their internet is slow, I would tell them to refresh.",
         "I would compare their data volume with others and check the slowest query for their account.",
         "I would reproduce it with their data volume, trace one request end to end and check the query plan for skew before changing anything."),
        ("Explain a caching bug to someone in sales.",
         "It is a cache thing, it is hard to explain.",
         "We were showing a saved copy of the price, so some people saw the old one.",
         "We kept a copy of the price to load faster and did not refresh it when it changed; it is fixed and no one was charged the old amount."),
        ("Tell me about something broken that was not your job.",
         "I did not touch it because it belonged to another team.",
         "I reported it to the owning team with the steps to reproduce it.",
         "I reported it with a reproduction, offered a small fix, and followed up until the owning team released it."),
    ],
    "wrong": lines("""
        The database never writes the same row twice, so it cannot be our code.
        I would just add more workers and the problem disappears by itself.
        Transactions are only needed for reading, writing is always safe.
        We can fix it by restarting the server every night before the job.
        An index makes every query faster, so I would index all the columns.
    """),
    "good_files": {
        "app/payouts.py": '''from datetime import date
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert

from app.db import Session
from app.models import Payout


class AlreadyPaid(Exception):
    """the merchant already has a payout for this settlement day."""


def reserve(session: Session, merchant_id: int, day: date, amount: Decimal) -> int:
    """claim the payout row before money moves; the unique index does the guarding."""
    statement = (
        insert(Payout)
        .values(merchant_id=merchant_id, settlement_date=day, amount=amount, status="pending")
        .on_conflict_do_nothing(index_elements=["merchant_id", "settlement_date"])
        .returning(Payout.id)
    )
    payout_id = session.execute(statement).scalar_one_or_none()
    if payout_id is None:
        raise AlreadyPaid(f"merchant {merchant_id} on {day}")
    session.commit()
    return payout_id
''',
        "tests/test_payouts.py": '''from datetime import date
from decimal import Decimal

import pytest

from app.payouts import AlreadyPaid, reserve


def test_second_reservation_is_refused(session):
    reserve(session, 7, date(2026, 3, 1), Decimal("120.50"))
    with pytest.raises(AlreadyPaid):
        reserve(session, 7, date(2026, 3, 1), Decimal("120.50"))


def test_next_day_is_allowed(session):
    reserve(session, 7, date(2026, 3, 1), Decimal("10"))
    assert reserve(session, 7, date(2026, 3, 2), Decimal("10"))
''',
    },
    "bad_files": {
        "app.py": '''from flask import Flask, request
import sqlite3

app = Flask(__name__)
db = sqlite3.connect("db.db", check_same_thread=False)
PASSWORD = "123456"

@app.route("/pay")
def pay():
    try:
        id = request.args.get("id")
        money = request.args.get("money")
        db.execute("insert into pay values (" + id + "," + money + ")")
        db.commit()
    except:
        pass
    return "ok"

@app.route("/pay2")
def pay2():
    try:
        id = request.args.get("id")
        money = request.args.get("money")
        db.execute("insert into pay values (" + id + "," + money + ")")
        db.commit()
    except:
        pass
    return "ok"

app.run(debug=True)
''',
    },
}
