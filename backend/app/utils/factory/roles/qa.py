from . import lines

_HELPER = """def flaky(runs):
    seen = {{}}
    for name, passed in runs:
        {keep}
    return {out}
"""
_SETS = "seen.setdefault(name, set()).add(passed)"
_BOTH = "len(seen[n]) == 2"

POSITION = {
    "key": "qa",
    "title": "QA Automation Engineer",
    "level": "mid",
    "years": 2,
    "salary": (22000, 36000),
    "skills": ["Test Design", "Playwright", "Selenium", "Python", "API Testing", "Postman", "SQL", "CI/CD", "JMeter", "Bug Triage"],
    "language": "Python",
    "jd": (
        "Own how we know a release is safe. You will design test cases with product before code is written, "
        "automate the journeys that matter in Playwright, test our APIs, and keep the CI suite fast enough that "
        "nobody wants to skip it. Two or more years in testing, curiosity about how things break, and the "
        "patience to write a bug report a developer can act on. Hybrid in Smart Village."
    ),
    "mcq": [
        {"text": "A field accepts ages 18 to 60. Which set is boundary value analysis?", "options": ["20, 30, 40", "17, 18, 60, 61", "0, 100", "18, 19, 20"], "correct": 1},
        {"text": "A test passes and fails on the same commit. What is it?", "options": ["a regression", "a flaky test", "a smoke test", "an edge case"], "correct": 1},
        {"text": "Which locator survives a visual redesign best?", "options": ["absolute XPath", "nth-child selector", "role and accessible name", "CSS colour class"], "correct": 2},
        {"text": "An API returns 200 with an error message in the body. What should the test assert?", "options": ["status only", "status and body contents", "response time only", "nothing"], "correct": 1},
    ],
    "essay": {
        "text": "A release goes out tomorrow and the regression suite takes six hours. What do you test, and what do you tell the team?",
        "reference": "rank by risk, run critical journeys, use the diff to choose, say what is not covered, propose a fix for the suite",
        "checks": [
            {"check": "Does the answer rank tests by risk?", "sentences": ["I would rank by risk and run the journeys that lose money or block users first, like login and payment."]},
            {"check": "Does it use what changed?", "sentences": ["I would look at the diff with a developer and add the areas the changed code touches."]},
            {"check": "Does it state what stays untested?", "sentences": ["I would tell the team in writing which areas are not covered tonight and who accepts that risk."]},
            {"check": "Does it plan for after the release?", "sentences": ["After release I would watch error rates and keep a rollback ready for the first hours."]},
            {"check": "Does it address the six hours?", "sentences": ["Next sprint the suite should run in parallel and the slow interface tests should move down to the API level."]},
        ],
    },
    "code": {
        "text": "Write flaky(runs) for [test_name, passed] pairs: return the sorted names that have both passed and failed.",
        "starter": "def flaky(runs):\n    pass\n",
        "language": "python",
        "cases": [
            ("[]", "[]"), ('[["a",true]]', "[]"), ('[["a",true],["a",false]]', '["a"]'),
            ('[["a",false],["a",false]]', "[]"), ('[["b",true],["b",false],["a",false],["a",true]]', '["a","b"]'),
            ('[["a",true],["b",false]]', "[]"), ('[["a",false],["b",true],["a",true]]', '["a"]'),
            ('[["z",true],["z",false],["z",true]]', '["z"]'), ('[["c",false]]', "[]"),
            ('[["m",true],["k",false],["m",false],["k",false]]', '["m"]'),
        ],
        "solutions": {
            "strong": (_HELPER.format(keep=_SETS, out=f"sorted(n for n in seen if {_BOTH})"), 10),
            "good": (_HELPER.format(keep=_SETS, out=f"[n for n in seen if {_BOTH}]"), 9),
            "fair": (_HELPER.format(keep="seen.setdefault(name, []).append(passed)", out="sorted(n for n in seen if len(seen[n]) > 1)"), 8),
            "shaky": (_HELPER.format(keep="seen[name] = passed", out="sorted(n for n in seen if not seen[n])"), 3),
            "weak": ("def flaky(runs):\n    return []\n", 5),
            "broken": ("def flaky(runs):\n    for r in runs\n        pass\n", 0),
        },
    },
    "interview": [
        {"text": "Tell me about a bug you caught late, or missed.", "opener": "At {company}, on the {product} release, there is one I still think about.", "checks": [
            {"check": "describes the bug", "sentences": ["A discount applied twice when the user pressed back and paid again."]},
            {"check": "says how it was found", "sentences": ["I found it by repeating the checkout with a slow network instead of the happy path."]},
            {"check": "takes a fair share", "sentences": ["It was partly mine, my test cases only covered a single submission."]},
            {"check": "improves the process", "sentences": ["After that we added double submit cases to the template for every money screen."]},
        ]},
        {"text": "How do you decide what to automate?", "opener": "I have a simple way of looking at it.", "checks": [
            {"check": "value over count", "sentences": ["I automate what we repeat every release and what hurts when it breaks."]},
            {"check": "right level", "sentences": ["Most checks belong at the API level because they are faster and break less."]},
            {"check": "maintenance cost", "sentences": ["A screen that changes weekly is a bad candidate until the design settles."]},
            {"check": "keeps manual testing", "sentences": ["Exploratory testing stays manual, a script only finds what I already thought of."]},
        ]},
        {"text": "A developer says your bug is not a bug. What do you do?", "opener": "Happens more than people admit.", "checks": [
            {"check": "evidence", "sentences": ["I show the steps, a recording and the request and response."]},
            {"check": "returns to requirement", "sentences": ["We go back to the acceptance criteria and see what was promised."]},
            {"check": "user impact", "sentences": ["I explain what a real customer would do when they hit it."]},
            {"check": "escalates calmly", "sentences": ["If we still disagree the product owner decides and I record the decision in the ticket."]},
        ]},
    ],
}

BANK = {
    "tools": ["Jira", "TestRail", "Charles Proxy", "BrowserStack", "Appium", "Allure", "GitHub Actions", "Docker", "k6", "Xray"],
    "summaries": lines("""
        Tester who reads the requirement twice and then asks the question nobody wanted.
        QA engineer moving steadily from manual regression to Playwright suites that developers trust.
        Quality engineer with a background in customer support, which shows in the bug reports.
        Automation engineer who deletes flaky tests or fixes them, never ignores them.
        QA analyst focused on payments and mobile, where small mistakes are expensive.
        Software tester, ISTQB certified, interested in performance testing before the big sales days.
    """),
    "senior": lines("""
        Built the Playwright suite for {product} from nothing to 180 tests running in 11 minutes.
        Cut release verification from two days of clicking to a 40 minute pipeline plus focused exploratory work.
        Reduced flaky failures in CI from 23 percent of runs to under 2 percent.
        Introduced three amigos sessions so test cases for {product} exist before the first commit.
        Load tested checkout ahead of a sales campaign and found the connection pool limit a week early.
        Wrote API contract tests for 45 endpoints shared between the {product} web and mobile teams.
        Led bug triage twice a week and brought the open backlog from 310 to 90.
        Trained three manual testers to write and maintain their own automated checks.
        Set up device coverage on BrowserStack based on what {product} customers really use.
        Blocked a release over a rounding error that would have overcharged about 3,000 invoices.
        Defined the severity guide the whole {product} team now argues with less.
        Added database checks to end to end tests so a green screen with a wrong row no longer passes.
        Built test data factories so testers stopped sharing and breaking one staging account.
        Tracked escaped defects per release and used them to choose what to automate next.
    """),
    "junior": lines("""
        Executed regression test cases for {product} across web and Android before each release.
        Reported over 200 bugs with steps, screenshots and the device used.
        Wrote 60 test cases for the {product} registration and wallet screens.
        Learned Postman by testing the refund API and found that negative amounts were accepted.
        Automated the login smoke test with Selenium and ran it every morning.
        Checked Arabic translations in context and listed where text was cut off.
        Reproduced customer complaints from the {product} support team and passed clear tickets to developers.
        Kept the TestRail suite up to date when screens changed.
        Tested push notifications on five phones, which is less glamorous than it sounds.
        Verified bug fixes and reopened the ones that only worked on the developer's machine.
        Prepared test accounts with different {product} balances for the whole team.
        Joined sprint planning and started estimating testing time separately.
    """),
    "projects": [
        ("todo-e2e", "A practice Playwright suite with page objects and a CI workflow."),
        ("api-checks", "Python checks for a public bookstore API, with a readable HTML report."),
        ("bug report template", "A short guide and template I use and share with new testers."),
        ("flaky hunter", "A script that reads CI history and lists tests that change their mind."),
        ("k6 recipes", "Small load test scripts with notes on reading the results."),
        ("locator lint", "Warns when a test uses fragile XPath selectors."),
    ],
    "grad": lines("""
        An automated testing framework for a student portal, comparing Selenium and Cypress.
        A mutation testing study on three open source Python packages.
        A home energy monitoring app where I owned the test plan and the hardware in the loop checks.
        A blood donation app, for which I wrote the acceptance tests with a local hospital volunteer.
        A visual regression tool that compares screenshots between builds.
    """),
    "certs": ["ISTQB Foundation Level", "ISTQB Test Automation Engineer", "ITI Software Testing Track", "Udemy Playwright Masterclass", "Postman API Fundamentals Student Expert"],
    "repos": [
        ("playwright-shop-tests", "End to end tests for a demo shop", "Python"),
        ("api-checks", "Contract checks with reports", "Python"),
        ("flaky-hunter", "Finds unstable tests in CI history", "Python"),
        ("selenium-practice", "Exercises from a course", "Java"),
        ("k6-recipes", "Load test scripts", "JavaScript"),
        ("test-case-templates", "Reusable test design sheets", "Gherkin"),
        ("locator-lint", "Warns about fragile selectors", "TypeScript"),
    ],
    "live": [
        ("How would you test a lift?",
         "Press the buttons and see if it moves.",
         "Check every floor, the doors, the weight limit and the alarm.",
         "I would ask who uses it and what must never happen, then cover floors, doors, overload, power loss and two calls at once, safety first."),
        ("The suite is green but users report a crash. Why could that be?",
         "Then the users are doing something wrong.",
         "The tests might not cover their device or their data.",
         "Test data is too clean or the environment differs; I would get their device, version and data shape, reproduce, and add that case."),
        ("Tell a product manager the release should wait.",
         "I would just not approve it.",
         "I would explain the bug and say it is serious.",
         "I would say how many users hit it and what it costs, offer to ship without that feature, and let them decide with the facts."),
        ("A test fails only on Fridays. Where do you start?",
         "Run it again on Saturday.",
         "I would read the logs from a failing run.",
         "I would look for date logic, weekend settings and scheduled jobs, then freeze the clock in the test to reproduce it on demand."),
    ],
    "wrong": lines("""
        If all test cases pass then there are no bugs left.
        Testing on one phone is enough because Android is all the same.
        Developers test their own code so QA only checks the colours.
        Flaky tests are normal, I would rerun until they pass.
        Automation replaces exploratory testing completely.
    """),
    "good_files": {
        "tests/test_refund.py": '''import pytest
from playwright.sync_api import Page, expect

from pages.orders import OrdersPage


@pytest.mark.parametrize("amount", ["0", "-5", "100000"])
def test_impossible_refund_is_rejected(page: Page, paid_order, amount):
    orders = OrdersPage(page)
    orders.open(paid_order.id)
    orders.refund(amount)
    expect(page.get_by_role("alert")).to_contain_text("between 1 and")
    assert paid_order.reload().refunded == 0


def test_double_click_refunds_once(page: Page, paid_order):
    orders = OrdersPage(page)
    orders.open(paid_order.id)
    page.get_by_role("button", name="Refund").dblclick()
    assert paid_order.reload().refund_count == 1
''',
        "pages/orders.py": '''class OrdersPage:
    def __init__(self, page):
        self.page = page

    def open(self, order_id):
        self.page.goto(f"/orders/{order_id}")

    def refund(self, amount):
        self.page.get_by_label("Refund amount").fill(amount)
        self.page.get_by_role("button", name="Refund").click()
''',
    },
    "bad_files": {
        "Test1.py": '''from selenium import webdriver
import time

driver = webdriver.Chrome()
driver.get("http://localhost/login")
time.sleep(10)
driver.find_element("xpath", "/html/body/div[2]/div/div[1]/form/input[1]").send_keys("admin")
driver.find_element("xpath", "/html/body/div[2]/div/div[1]/form/input[2]").send_keys("admin123")
driver.find_element("xpath", "/html/body/div[2]/div/div[1]/form/button").click()
time.sleep(10)
print("test passed")
''',
    },
}
