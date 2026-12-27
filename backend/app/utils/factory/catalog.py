"""positions, question sets and the sentences answers are built from.

each rubric check carries the sentences that satisfy it, so the text of an answer
alone says what it should score.
"""

PASS_MARKS = {"assessment": 60, "ai_interview": 70, "live_interview": 50}
STAGES = ("assessment", "ai_interview", "live_interview")


def mcq(text, options, correct, difficulty=2):
    return {"text": text, "options": options, "correct": correct, "difficulty": difficulty}


def check(text, *sentences):
    return {"check": text, "sentences": list(sentences)}


INTERVAL_CASES = [
    ("[]", "[]"),
    ("[[1,3]]", "[[1,3]]"),
    ("[[1,2],[4,5]]", "[[1,2],[4,5]]"),
    ("[[1,4],[2,6]]", "[[1,6]]"),
    ("[[1,4],[2,3]]", "[[1,4]]"),
    ("[[5,6],[1,2]]", "[[1,2],[5,6]]"),
    ("[[6,8],[1,3],[2,4]]", "[[1,4],[6,8]]"),
    ("[[1,4],[4,5]]", "[[1,5]]"),
    ("[[1,10],[2,3],[4,5]]", "[[1,10]]"),
    ("[[8,9],[1,2],[2,3],[9,11]]", "[[1,3],[8,11]]"),
]


def _merge(sort, cmp, end):
    src = "sorted(intervals)" if sort else "intervals"
    return f"""def merge(intervals):
    out = []
    for start, stop in {src}:
        if out and start {cmp} out[-1][1]:
            out[-1][1] = {end}
        else:
            out.append([start, stop])
    return out
"""


# code by level, with the number of cases each one passes
BACKEND_CODE = {
    "strong": (_merge(True, "<=", "max(out[-1][1], stop)"), 10),
    "good": (_merge(True, "<", "max(out[-1][1], stop)"), 8),
    "fair": (_merge(False, "<", "max(out[-1][1], stop)"), 6),
    "shaky": (_merge(False, "<=", "stop"), 5),
    "weak": ("def merge(intervals):\n    # not sure how to do this yet\n    return intervals\n", 3),
    "broken": ("def merge(intervals):\n    for x in intervals\n        print(x)\n", 0),
}

SLUG_CASES = [
    ('"Hello World"', "hello-world"),
    ('"React"', "react"),
    ('"  Trim me  "', "trim-me"),
    ('"Many   spaces here"', "many-spaces-here"),
    ('"Hello, World!"', "hello-world"),
    ('"CSS & HTML"', "css-html"),
    ('"--already--dashed--"', "already-dashed"),
    ('"Node.js 20"', "node-js-20"),
    ('"UPPER case"', "upper-case"),
    ('""', ""),
]

FRONTEND_CODE = {
    "strong": (
        'function slugify(title) {\n  return title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");\n}\n',
        10,
    ),
    "good": (
        'function slugify(title) {\n  return title.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-");\n}\n',
        8,
    ),
    "fair": ('function slugify(title) {\n  return title.trim().toLowerCase().replace(/\\s+/g, "-");\n}\n', 6),
    "shaky": ('function slugify(title) {\n  return title.toLowerCase().replace(" ", "-");\n}\n',  4),
    "weak": ("function slugify(title) {\n  return title;\n}\n", 1),
    "broken": ("function slugify(title) {\n  return title.split(' '.join('-')\n}\n", 0),
}

LATEST_CASES = [
    ("[]", "[]"),
    ('[["a",1]]', '[["a",1]]'),
    ('[["a",1],["b",2]]', '[["a",1],["b",2]]'),
    ('[["a",1],["a",3]]', '[["a",3]]'),
    ('[["a",5],["a",2]]', '[["a",5]]'),
    ('[["b",2],["a",1]]', '[["a",1],["b",2]]'),
    ('[["a",1],["b",9],["a",4],["b",3]]', '[["a",4],["b",9]]'),
    ('[["z",1],["y",1],["x",1]]', '[["x",1],["y",1],["z",1]]'),
    ('[["a",0],["a",0]]', '[["a",0]]'),
    ('[["u2",7],["u1",8],["u2",9]]', '[["u1",8],["u2",9]]'),
]


def _latest(keep, order):
    return f"""def latest(events):
    seen = {{}}
    for user, ts in events:
        {keep}
    return {order}
"""


_MAX = "seen[user] = max(ts, seen.get(user, ts))"
DATA_CODE = {
    "strong": (_latest(_MAX, "[[u, seen[u]] for u in sorted(seen)]"), 10),
    "good": (_latest("seen[user] = ts", "[[u, seen[u]] for u in sorted(seen)]"), 8),
    "fair": (_latest(_MAX, "[[u, t] for u, t in seen.items()]"), 7),
    "shaky": (_latest("seen[user] = ts", "[[u, t] for u, t in seen.items()]"), 5),
    "weak": ("def latest(events):\n    return events\n", 3),
    "broken": ("def latest(events):\n    return seen\n", 0),
}


BACKEND = {
    "key": "backend",
    "duties": [
        "Built REST endpoints for the {product} service and the migrations behind them.",
        "Cut the slowest {product} queries from seconds to under 200 ms with indexes and query changes.",
        "Moved long running {product} work into background jobs with retries.",
        "Reviewed pull requests and wrote tests for the payment paths.",
    ],
    "title": "Backend Engineer (Python)",
    "level": "mid",
    "years": 3,
    "salary": (35000, 55000),
    "skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Redis", "REST APIs", "Celery", "pytest"],
    "language": "Python",
    "jd": (
        "You will own the services behind our merchant settlement product: REST APIs in FastAPI, "
        "PostgreSQL schemas that hold money movements, and background jobs in Celery. We expect three or "
        "more years of backend work, comfort reading query plans, and the habit of writing tests before "
        "shipping. You will share an on-call rotation with four engineers and review their pull requests. "
        "Hybrid, two days a week in our Smart Village office."
    ),
    "mcq": [
        mcq(
            "A query filters on (merchant_id, created_at range). Which index serves it best?",
            ["(created_at, merchant_id)", "(merchant_id, created_at)", "two hash indexes", "(created_at) only"],
            1,
        ),
        mcq(
            "A client retries a payment POST after a timeout. What prevents a double charge?",
            ["a longer timeout", "an idempotency key checked server side", "using PUT in the url", "client side locking"],
            1,
        ),
        mcq(
            "Which isolation level stops a lost update on a balance row without explicit locks in PostgreSQL?",
            ["read uncommitted", "read committed", "repeatable read", "none of them ever do"],
            2,
            3,
        ),
        mcq(
            "In async FastAPI, what happens when a handler calls time.sleep(5)?",
            ["only that request waits", "the event loop is blocked", "FastAPI moves it to a thread", "a 408 is returned"],
            1,
        ),
    ],
    "essay": {
        "text": "Our nightly settlement job sometimes pays a merchant twice after a worker restart. How would you find the cause and fix it?",
        "reference": "find the duplicate from logs and ledger, make each payout idempotent with a unique constraint, acknowledge tasks after commit, add a test that kills the worker, reconcile existing duplicates",
        "checks": [
            check(
                "Does the answer start from evidence about which payouts were duplicated?",
                "First I would list the duplicated payouts from the ledger and match them against the worker logs to see where the restart happened.",
                "I would begin with the data: query the payouts table for merchants paid twice on one day and line that up with worker restart times.",
            ),
            check(
                "Does it make the payout idempotent with a database guarantee?",
                "The real fix is a unique constraint on merchant and settlement date, so a second insert fails instead of paying again.",
                "I would add an idempotency key with a unique index, because a check in application code can race between two workers.",
            ),
            check(
                "Does it address task acknowledgement or transaction boundaries?",
                "Celery should acknowledge the task only after the commit, and the bank call has to be recorded before we send it.",
                "The payout row and its status need to be committed in one transaction before the worker acknowledges the message.",
            ),
            check(
                "Does it propose a test that reproduces the restart?",
                "I would write a test that kills the worker between the bank call and the commit and asserts only one payout exists.",
                "To prove it, an integration test would run the job twice for the same day and expect a single transfer.",
            ),
            check(
                "Does it handle the merchants already paid twice?",
                "For the money already sent, finance needs a reconciliation list so the extra amount is netted from the next settlement.",
                "Finally I would report the affected merchants to finance and reverse or offset the duplicate amounts.",
            ),
        ],
    },
    "code": {
        "text": "Write merge(intervals) that merges overlapping or touching [start, end] intervals and returns them sorted.",
        "starter": "def merge(intervals):\n    pass\n",
        "language": "python",
        "cases": INTERVAL_CASES,
        "solutions": BACKEND_CODE,
    },
    "interview": [
        {
            "text": "Tell me about a production incident you worked on and what you changed afterwards.",
            "opener": "At {company} we had one that I still remember, on the {product} side.",
            "checks": [
                check("describes a concrete incident", "Our API latency jumped from two hundred milliseconds to eight seconds during a sales campaign."),
                check("states own actions", "I was on call, so I pulled the slow query log and rolled back the last release myself."),
                check("explains the root cause", "The cause was a missing index after a migration, so every request scanned the whole orders table."),
                check("names a lasting change", "Afterwards I added a migration check in CI and an alert on p95 latency."),
            ],
        },
        {
            "text": "How would you design rate limiting for a public API?",
            "opener": "I have done a smaller version of this.",
            "checks": [
                check("picks an algorithm", "I would use a token bucket per API key so short bursts are allowed but the average is capped."),
                check("chooses shared storage", "The counters live in Redis because several instances must see the same numbers."),
                check("handles the client response", "A blocked client gets a 429 with a Retry-After header so it can back off."),
                check("considers failure of the limiter", "If Redis is down I would fail open for reads and fail closed for payments."),
            ],
        },
        {
            "text": "A teammate's pull request works but has no tests. What do you do?",
            "opener": "This happens a lot in small teams.",
            "checks": [
                check("asks before judging", "I ask what made testing hard, because usually the code is wired to the database directly."),
                check("explains the risk", "I explain which change in six months would break it silently."),
                check("offers help", "I offer to pair for half an hour and write the first test together."),
                check("holds a standard", "I still would not approve money handling code without a test for the failure path."),
            ],
        },
    ],
}

FRONTEND = {
    "key": "frontend",
    "duties": [
        "Built the {product} screens in React from the designer's files.",
        "Made the {product} forms usable with a keyboard and a screen reader.",
        "Reduced the first load of the {product} app on slow mobile connections.",
        "Wrote component tests and reviewed pull requests.",
    ],
    "title": "Frontend Engineer (React)",
    "level": "junior",
    "years": 1,
    "salary": (18000, 28000),
    "skills": ["JavaScript", "TypeScript", "React", "CSS", "HTML", "Vite", "Jest", "Accessibility"],
    "language": "TypeScript",
    "jd": (
        "Build the screens our merchants use every morning: dashboards, settlement reports and onboarding "
        "forms in React and TypeScript. We care about forms that work with a keyboard, pages that load on a "
        "weak mobile connection, and components another developer can reuse. Zero to two years of "
        "experience; strong graduation projects count. Hybrid in Smart Village."
    ),
    "mcq": [
        mcq("Why does React ask for a key on list items?", ["for styling", "to match items between renders", "to sort the list", "for accessibility"], 1),
        mcq("When does useEffect with an empty dependency array run?", ["every render", "after the first mount", "before render", "only on unmount"], 1),
        mcq("Which element should open a modal when clicked?", ["div with onClick", "span", "button", "a without href"], 2, 1),
        mcq("What does `await` inside `array.forEach` do?", ["waits for each item in order", "does not make forEach wait", "throws a syntax error", "runs items in a worker"], 1, 3),
    ],
    "essay": {
        "text": "A merchant says the reports page freezes when a month has thousands of rows. How do you investigate and fix it?",
        "reference": "measure first, virtualise or paginate, move work to the server, memoise expensive parts, verify on a slow device",
        "checks": [
            check("Does the answer measure before changing code?", "I would record the page in the React profiler with a month of real size to see what is slow."),
            check("Does it limit what is rendered?", "Rendering thousands of rows is the problem, so I would virtualise the table and only draw what is visible."),
            check("Does it move work to the server?", "The API should paginate and aggregate totals so the browser does not receive every row."),
            check("Does it avoid repeated work?", "Sorting and totals should be memoised so typing in the filter does not recompute them."),
            check("Does it verify the fix for the user?", "I would test again on a throttled mobile profile and ask the merchant to confirm."),
        ],
    },
    "code": {
        "text": "Write slugify(title): lowercase, words joined by single hyphens, punctuation removed, no leading or trailing hyphens.",
        "starter": "function slugify(title) {\n}\n",
        "language": "javascript",
        "cases": SLUG_CASES,
        "solutions": FRONTEND_CODE,
    },
    "interview": [
        {
            "text": "Walk me through a screen you built that you are proud of.",
            "opener": "During my time at {company} I worked on the {product} screens.",
            "checks": [
                check("describes the user", "The users were shop owners on cheap phones, so the form had to work with one hand."),
                check("states own part", "I built the multi step form and its validation on my own."),
                check("explains a decision", "I kept the state in the url so a refresh did not lose what they typed."),
                check("reports an outcome", "Drop off on the second step went down after we released it."),
            ],
        },
        {
            "text": "How do you make a form accessible?",
            "opener": "I learned this after a review comment.",
            "checks": [
                check("labels inputs", "Every input gets a real label element, not only a placeholder."),
                check("supports keyboard", "I tab through the whole form to make sure the focus order makes sense."),
                check("announces errors", "Error messages are linked with aria-describedby so a screen reader reads them."),
                check("does not rely on colour", "An invalid field shows text and an icon, not just a red border."),
            ],
        },
        {
            "text": "A designer asks for an animation that makes the page slow. What do you do?",
            "opener": "It is a normal conversation.",
            "checks": [
                check("measures the cost", "I record it on a slow phone and show the designer the dropped frames."),
                check("offers an alternative", "Usually a transform and opacity version looks almost the same and stays smooth."),
                check("respects user settings", "I also respect prefers-reduced-motion for people who turn animations off."),
                check("agrees a decision together", "We decide together and write the choice down in the ticket."),
            ],
        },
    ],
}

DATA = {
    "key": "data",
    "duties": [
        "Owned the nightly {product} pipeline in Airflow.",
        "Wrote dbt models and tests for the {product} reporting tables.",
        "Ran backfills without blocking the daily jobs.",
        "Worked with finance to reconcile {product} totals.",
    ],
    "title": "Data Engineer",
    "level": "mid",
    "years": 2,
    "salary": (30000, 48000),
    "skills": ["Python", "SQL", "Airflow", "dbt", "PostgreSQL", "Spark", "Data Modeling", "Docker"],
    "language": "Python",
    "jd": (
        "Own the pipelines that turn raw transaction events into the tables finance and risk rely on. "
        "Airflow and dbt on PostgreSQL today, Spark for the heavy backfills. Two or more years building "
        "pipelines that are safe to rerun, and the patience to explain a number to someone who doubts it. "
        "Cairo, hybrid."
    ),
    "mcq": [
        mcq("Which join keeps merchants that had no transactions?", ["inner join", "left join from merchants", "cross join", "natural join"], 1, 1),
        mcq("What makes a daily load safe to rerun?", ["appending rows", "replacing the day's partition", "a larger batch", "running it at night"], 1),
        mcq("What does ROW_NUMBER() OVER (PARTITION BY id ORDER BY ts DESC) = 1 select?", ["the oldest row per id", "the latest row per id", "one row in total", "duplicate ids"], 1),
        mcq("A slowly changing dimension of type 2 keeps", ["only the newest value", "history as new rows", "history in new columns", "nothing"], 1, 3),
    ],
    "essay": {
        "text": "Finance says yesterday's revenue on the dashboard does not match the bank file. Describe how you resolve it.",
        "reference": "compare totals at each layer, check time zones and late events, fix idempotently and backfill, add a reconciliation test, communicate",
        "checks": [
            check("Does the answer narrow down the layer where numbers diverge?", "I would compare the total at each layer, raw, staging and mart, to find where the difference appears."),
            check("Does it consider time zones or late data?", "A common cause is Cairo time against UTC, or events that arrived after the run finished."),
            check("Does it fix and backfill safely?", "After fixing the model I would rebuild only the affected partitions so a rerun cannot double count."),
            check("Does it add a check to catch it next time?", "I would add a test that fails the pipeline when the mart and the bank total differ beyond a threshold."),
            check("Does it communicate with finance?", "Finance should hear what was wrong, which days changed and when the corrected numbers are ready."),
        ],
    },
    "code": {
        "text": "Write latest(events) for [user, timestamp] pairs: one pair per user with the newest timestamp, sorted by user.",
        "starter": "def latest(events):\n    pass\n",
        "language": "python",
        "cases": LATEST_CASES,
        "solutions": DATA_CODE,
    },
    "interview": [
        {
            "text": "Tell me about a pipeline you owned.",
            "opener": "The one I know best is the {product} pipeline at {company}.",
            "checks": [
                check("describes source and consumer", "It took card events from Kafka exports and fed the daily finance report."),
                check("states own part", "I wrote the dbt models and the Airflow schedule for it."),
                check("handles reruns", "Every task overwrote its own date partition so we could rerun any day."),
                check("monitors quality", "We checked row counts and null rates before publishing the tables."),
            ],
        },
        {
            "text": "A backfill of one year will take two days. How do you plan it?",
            "opener": "I have run a few of these.",
            "checks": [
                check("splits the work", "I split it by month and run a few months in parallel, not the whole year at once."),
                check("protects production", "It runs in a separate pool so the daily jobs still finish on time."),
                check("validates results", "I compare a sample month with the old numbers before doing the rest."),
                check("plans recovery", "Each month is recorded as done, so a failure restarts from there."),
            ],
        },
        {
            "text": "How do you explain a data problem to a non technical manager?",
            "opener": "I try to keep it short.",
            "checks": [
                check("leads with impact", "I start with which decision or report is affected and by how much."),
                check("avoids jargon", "I describe it in terms of orders and money, not tables and joins."),
                check("gives a timeline", "I say when the next update comes even if the fix is not ready."),
                check("is honest about uncertainty", "If I am not sure of the cause yet, I say so plainly."),
            ],
        },
    ],
}

POSITIONS = {p["key"]: p for p in (BACKEND, FRONTEND, DATA)}

# vague sentences that satisfy no check
FILLER = [
    "I think it depends on the situation and the team.",
    "I would search online and try a few things until it works.",
    "This is important and we should be careful about it.",
    "Usually restarting the service solves most of these problems.",
    "I would ask a senior colleague what to do.",
]

LIVE_DIMENSIONS = [
    {
        "dimension_id": "technical_depth",
        "name": "Technical depth",
        "question": "What happens between a user clicking pay and the money being recorded?",
        "answers": {
            1: "The request goes to the server and then it is saved in the database, I think.",
            2: "The API validates the request, writes a pending row, calls the provider and updates the row from the response.",
            3: "We write a pending row under an idempotency key, call the provider, and reconcile from the webhook because the response can be lost.",
        },
    },
    {
        "dimension_id": "problem_solving",
        "name": "Problem solving",
        "question": "A page is slow only for one customer. Where do you look?",
        "answers": {
            1: "Maybe their internet is slow, I would tell them to refresh.",
            2: "I would compare their data volume with others and check the slowest query for their account.",
            3: "I would reproduce it with their data volume, trace one request end to end and check the query plan for skew before changing anything.",
        },
    },
    {
        "dimension_id": "communication",
        "name": "Communication",
        "question": "Explain a caching bug to someone in sales.",
        "answers": {
            1: "It is a cache thing, it is hard to explain.",
            2: "We were showing a saved copy of the price, so some people saw the old one.",
            3: "We kept a copy of the price to load faster and did not refresh it when it changed; it is fixed and no one was charged the old amount.",
        },
    },
    {
        "dimension_id": "ownership",
        "name": "Ownership",
        "question": "Tell me about something broken that was not your job.",
        "answers": {
            1: "I did not touch it because it belonged to another team.",
            2: "I reported it to the owning team with the steps to reproduce it.",
            3: "I reported it with a reproduction, offered a small fix, and followed up until the owning team released it.",
        },
    },
]
