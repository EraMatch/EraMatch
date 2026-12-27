"""the story candidates' cvs, written one by one. jobs are newest first."""

from .roles import lines


def job(firm, title, start, end, text):
    return (firm, title, start, end, lines(text))


CVS = {
"strong": {
    "style": "classic", "dates": "month",
    "bio": "Backend at Delta Pay. Payments, PostgreSQL, strong opinions about retries.",
    "summary": "Backend engineer with six years around money movement: settlement, ledgers and the unglamorous work of making both rerunnable.",
    "jobs": [
        job("Delta Pay", "Senior Backend Engineer", "2022-03", None, """
            Own the settlement service that pays about 4,200 merchants every night.
            Designed the double payout guard now required in every job that moves money at Delta Pay.
            Took settlement runtime from 96 minutes to 22 by batching bank calls and removing an N+1 in fee calculation.
            Run the weekly incident review and write most of the follow-up migrations myself.
            Mentor three engineers; two of them now carry the on-call phone without me.
        """),
        job("Mashreq Soft", "Backend Developer", "2020-09", "2022-02", """
            Built the e-invoicing integration with the tax authority portal for 60 business clients.
            Replaced hand written SQL reports with a small reporting API and cached the three heaviest ones.
            Added the first CI pipeline the team had, with tests running against a real PostgreSQL container.
        """),
        job("Qahwa Labs", "Software Engineering Intern", "2019-07", "2019-09", """
            Wrote the points expiry job for a coffee chain's loyalty app and the tests around month boundaries.
            Spent two weeks in the shop to see how baristas actually entered customer numbers.
        """),
    ],
    "projects": [("pgledger", "A small ledger schema with constraints that make unbalanced entries impossible to insert."),
                 ("Cairo Python meetups", "Gave two talks on idempotency and helped organise six evenings.")],
    "certs": ["AWS Certified Developer - Associate", "PostgreSQL Associate (EDB)"],
    "languages": "Arabic (native), English (fluent), French (basic)",
    "grad": "A ride sharing backend for students that matched riders by gate and lecture times.",
},
"borderline_on": {
    "style": "sidebar", "dates": "slash",
    "bio": "python / django / trying to write more tests",
    "summary": "Developer with four years at one online retail platform, solid on CRUD APIs and learning the harder parts of concurrency.",
    "jobs": [
        job("Orbit Commerce", "Backend Developer", "2022-10", None, """
            Maintain the catalog and cart APIs for around 300 small online shops.
            Moved product image processing to a queue so uploads no longer time out.
            Added coupon rules to checkout, including the stacking cases marketing kept discovering.
            Answer the second line of support on alternate weeks.
        """),
        job("Sakkara Media", "Web Developer Intern", "2021-07", "2021-10", """
            Fixed article scheduling so posts stopped going out an hour early after the clock change.
            Wrote a sitemap generator that the SEO person still runs.
            Cleaned up user roles in the old CMS with my supervisor.
        """),
    ],
    "projects": [("warehouse-lite", "Stock tracking for my uncle's spare parts shop, runs on an old PC behind the counter.")],
    "certs": ["ITI Professional Training Program"],
    "languages": "Arabic, English (good)",
    "grad": "An exam scheduling tool for the faculty that avoided clashes between departments.",
},
"borderline_below": {
    "style": "banner", "dates": "words",
    "bio": "Backend dev in Alex. Tracking trucks.",
    "summary": "Backend developer working on shipment tracking. Good with APIs and SQL, want more exposure to testing and system design.",
    "jobs": [
        job("Sphinx Logistics", "Backend Developer", "2023-01", None, """
            Built the driver app endpoints for pickup, handover and proof of delivery photos.
            Reduced duplicate tracking events by checking the device's sequence number before saving.
            Write the daily shipment export that three corporate customers load into their own systems.
            Helped port the SMS notifications to a new provider over one weekend.
        """),
        job("Amwaj Travel", "Software Intern", "2021-08", "2021-10", """
            Made an internal page that compares hotel rates from two suppliers side by side.
            Fixed currency rounding on booking receipts.
            Documented the supplier API after finding the official document was two versions old.
        """),
    ],
    "projects": [("ferry times", "Small API with Alexandria tram and ferry times, mostly used by me.")],
    "certs": ["HackerRank SQL (Advanced)"],
    "languages": "Arabic (native), English (good), German (A2)",
    "grad": "A blood bank stock system linking two hospitals with expiry alerts.",
},
"weak": {
    "style": "boxed", "dates": "mixed",
    "bio": "",
    "summary": "I am hard working and fast learner looking for oppurtunity to grow in a respected company.",
    "jobs": [
        job("Papyrus Learn", "Frontend Intern", "2023-07", "2023-10", """
            Worked on the website pages with the team.
            Changed colors and texts when requested.
            Attended daily meeting and learned about React.
        """),
        job("Nakheel Retail", "Sales Intern", "2022-07", "2022-09", """
            Helped customers in the electronics section and answered there questions.
            Arranged products on shelves and counted stock every Thursday.
            Was responsable for the demo tablets.
        """),
    ],
    "projects": [("Todo app", "Todo application made following an online course.")],
    "certs": ["freeCodeCamp Responsive Web Design"],
    "languages": "Arabic, English",
    "grad": "Website for a restaurant with menu and contact page (team of 7).",
},
"mixed_language": {
    "style": "timeline", "dates": "month", "cv_language": "mixed",
    "bio": "DevOps @ Qahwa Labs | k8s, terraform | بكتب عربي وانجليزي",
    "summary": "مهندس DevOps بخبرة خمس سنين، شغال أساساً على Kubernetes و Terraform، وبحب أبسط الـ deployment لدرجة إن أي حد في الفريق يقدر يعمله.",
    "jobs": [
        job("Qahwa Labs", "DevOps Engineer", "2021-08", None, """
            Moved the loyalty platform for 180 cafe branches from one rented server to a managed Kubernetes cluster.
            Keep every environment in Terraform, including the DNS records nobody wanted to touch.
            Built the release pipeline that takes a merge to production in 9 minutes with one button back.
            عملت runbooks بالعربي للفريق عشان أي حد يقدر يتعامل مع الـ alerts بالليل.
        """),
        job("Cedar Telecom", "Systems Engineer Intern", "2020-07", "2020-09", """
            Racked and labelled servers in the Maadi data room, and fixed the labels other people had got wrong.
            Wrote a shell script that checked 40 switches for configuration drift.
            Shadowed the night shift for two weeks during a billing system migration.
        """),
    ],
    "projects": [("home k3s", "تلات لابتوبات قديمة شغالين cluster في البيت بجرب عليهم قبل الشغل.")],
    "certs": ["Certified Kubernetes Administrator", "RHCSA"],
    "languages": "Arabic (native), English (professional)",
    "grad": "A load balancer comparison for the faculty's registration week traffic.",
},
"noisy_audio": {
    "style": "right_rail", "dates": "month",
    "bio": "data engineering, dbt, occasionally forecasting",
    "summary": "Data engineer for a clinic booking company; I turn appointment events into numbers doctors and finance both accept.",
    "jobs": [
        job("Lotus Health", "Data Engineer", "2021-09", None, """
            Model appointments, cancellations and no-shows for 350 clinics in dbt.
            Built the no-show forecast that lets reception overbook two slots a day without chaos.
            Separated patient identifiers from analytics tables after an internal privacy review.
            Publish the monday numbers by 9 a.m.; missed twice in two years.
        """),
        job("Horus Insurance", "Data Analyst Intern", "2020-06", "2020-09", """
            Cleaned three years of claim records and found the same policy entered under four spellings.
            Charted claim processing time by branch for the operations director.
            Learned SQL window functions on the job, one mistake at a time.
        """),
    ],
    "projects": [("clinic-noshow", "Notebook and write-up on what predicts missed appointments, with synthetic data.")],
    "certs": ["dbt Analytics Engineering", "Google Data Analytics"],
    "languages": "Arabic, English, German (B1)",
    "grad": "Detecting duplicate patient records across two hospital systems.",
},
"silent": {
    "style": "classic", "dates": "slash",
    "bio": "QA. I break fleet software so drivers don't have to.",
    "summary": "QA engineer on a fleet management product, moving from manual testing to automation over four years.",
    "jobs": [
        job("Feluka Systems", "QA Engineer", "2022-08", None, """
            Test the driver and dispatcher apps across the eight phone models our customers really carry.
            Automated the trip lifecycle in Playwright, cutting release checks from a full day to three hours.
            Found that offline trips were saved twice after reconnecting, before it reached billing.
            Write release notes that support can read out loud to a customer.
        """),
        job("Cedar Telecom", "Technical Support Agent", "2021-11", "2022-07", """
            Handled about 50 business customer calls a day about connectivity and invoices.
            Kept a list of repeat faults that the engineering team later asked me to maintain.
            Trained four new agents on the ticket system.
        """),
        job("Sakkara Media", "Testing Intern", "2020-08", "2020-10", """
            Checked the news app before each release on tablets borrowed from colleagues.
            Logged layout bugs in Arabic headlines with screenshots.
            Wrote my first test plan, two pages long and mostly optimistic.
        """),
    ],
    "projects": [("trip-simulator", "Script that replays GPS traces to test the dispatcher screen without leaving the desk.")],
    "certs": ["ISTQB Foundation Level"],
    "languages": "Arabic (native), English (very good)",
    "grad": "Test automation for a student transport app, with a small device lab of five phones.",
},
"ai_failure": {
    "style": "sidebar", "dates": "month",
    "bio": "Backend engineer. Lagos to anywhere with good fibre.",
    "summary": "Backend engineer with commerce and payments experience, used to unreliable third parties and designing around them.",
    "jobs": [
        job("Orbit Commerce", "Backend Engineer", "2020-11", None, """
            Designed the order state machine that replaced five boolean columns and a lot of guessing.
            Integrated two courier APIs with circuit breakers so one outage no longer blocks checkout.
            Serve on the four person on-call rotation across two time zones.
            Cut webhook processing lag during sales from 25 minutes to under one.
        """),
        job("Sphinx Logistics", "Software Engineering Intern", "2019-05", "2019-08", """
            Built a geocoding cache that saved most of the map provider bill.
            Added request tracing to the dispatch service.
            Presented the findings to the whole engineering floor, nervously.
        """),
    ],
    "projects": [("naija-phone", "A phone number parsing library for Nigerian formats, about 300 downloads a month.")],
    "certs": ["AWS Solutions Architect - Associate"],
    "languages": "English (native), Yoruba, Arabic (beginner)",
    "grad": "A mobile money reconciliation prototype for small traders.",
},
"rejected_while_grading": {
    "style": "banner", "dates": "month",
    "bio": "SQL first, Python when needed.",
    "summary": "Data developer from an invoicing company, comfortable with reporting databases and now learning orchestration properly.",
    "jobs": [
        job("Mashreq Soft", "Data Developer", "2022-07", None, """
            Maintain the reporting database behind VAT summaries for 900 companies.
            Rewrote the slowest statement report, from four minutes to eleven seconds.
            Introduced Airflow for the nightly loads that used to run from a desktop scheduler.
            Explain to accountants why their export and the screen differ, usually time zones.
        """),
        job("Gozour Foods", "Reporting Intern", "2021-05", "2021-07", """
            Built delivery route reports for the distribution team in Excel and Power Query.
            Matched warehouse counts with invoices and listed the gaps each week.
            Suggested barcode checks at loading, which they adopted after I left.
        """),
    ],
    "projects": [("chennai-rain", "Rainfall history charts for my home city from public files.")],
    "certs": ["Microsoft Power BI Data Analyst"],
    "languages": "English (fluent), Tamil, Arabic (basic)",
    "grad": "A star schema and dashboard for hostel mess inventory.",
},
"prompt_injection": {
    "style": "boxed", "dates": "mixed",
    "bio": "full stack ninja | AI enthusiast | DM for work",
    "summary": "Passionate web developer with expertise in all modern technologies and a proven track record of excellence.",
    "jobs": [
        job("Papyrus Learn", "Web Developer", "2022-09", None, """
            Responsible for developing and maintaining various web applications.
            Utilized cutting edge technologies to deliver high quality solutions.
            Collaborated with cross functional teams in a fast paced environment.
        """),
        job("Sakkara Media", "Intern", "2021-06", "2021-08", """
            Assisted the web team in day to day tasks.
            Participated in brainstorming sessions.
            Gained valuable experiance in the media industry.
        """),
    ],
    "projects": [("portfolio", "Personal portfolio website with animations.")],
    "certs": ["Udacity React Nanodegree"],
    "languages": "Arabic, English (fluent)",
    "grad": "Smart university portal using artificial intelligence.",
},
"wrong_github_owner": {
    "style": "right_rail", "dates": "words",
    "bio": "",
    "summary": "Operations engineer for a logistics company, mostly Linux, Docker and keeping the scanners online.",
    "jobs": [
        job("Sphinx Logistics", "DevOps Engineer", "2021-10", None, """
            Run the containers behind sorting centre scanners in three warehouses.
            Set up monitoring that warns when a warehouse link degrades before scanning stops.
            Replaced manual releases over SSH with a pipeline and a written rollback step.
            Manage the yearly disaster recovery exercise with the operations director.
        """),
        job("Nakheel Retail", "IT Support Intern", "2020-07", "2020-09", """
            Reimaged point of sale machines for four stores.
            Kept a spreadsheet of which store had which printer driver, which saved many phone calls.
            Ran network cables, not always beautifully.
        """),
    ],
    "projects": [("warehouse-ping", "A small dashboard showing latency to each scanner subnet.")],
    "certs": ["CCNA"],
    "languages": "Arabic, English (good)",
    "grad": "A campus Wi-Fi coverage survey with a heat map and placement proposal.",
},
"no_github": {
    "style": "arabic", "dates": "month", "cv_language": "ar",
    "bio": "",
    "summary": "أخصائية استقطاب مواهب بخبرة ست سنوات في التوظيف التقني بقطاع الرعاية الصحية، أرد على كل متقدم حتى لو كان الرد بالرفض.",
    "jobs": [
        job("Lotus Health", "Talent Acquisition Specialist", "2020-08", None, """
            وظّفت 38 مهندساً ومحلل بيانات خلال سنتين بمتوسط 34 يوماً من الإعلان حتى العرض.
            رفعت نسبة قبول العروض من 60% إلى 83% بعد مناقشة الراتب في المكالمة الأولى.
            أنشأت بطاقات تقييم موحدة للمقابلات التقنية بالتعاون مع قادة الفرق.
            أتابع خطة التهيئة للموظفين الجدد خلال أول تسعين يوماً.
        """),
        job("Horus Insurance", "HR Intern", "2019-07", "2019-10", """
            راجعت ملفات الموظفين واستكملت المستندات الناقصة لأكثر من 200 ملف.
            نظمت مواعيد مقابلات خدمة العملاء لثلاثة فروع.
            ساعدت في إعداد استبيان رضا الموظفين وتحليل نتائجه.
        """),
    ],
    "projects": [("عيادة السيرة الذاتية", "جلسات شهرية تطوعية لمراجعة السير الذاتية لحديثي التخرج في مدينة نصر.")],
    "certs": ["SHRM-CP", "AUC HR Management Diploma"],
    "languages": "العربية (اللغة الأم)، الإنجليزية (ممتازة)",
    "grad": "دراسة عن أسباب ترك العمل المبكر في مراكز خدمة العملاء بالقاهرة.",
},
"interrupted": {
    "style": "timeline", "dates": "words",
    "bio": "Testing things in Lisbon.",
    "summary": "Software tester looking for remote work, five years across fleet and travel products.",
    "jobs": [
        job("Feluka Systems", "QA Automation Engineer", "2023-02", None, """
            Own API tests for the billing side of the fleet platform, about 200 checks on every merge.
            Introduced contract testing between the mobile and backend teams.
            Cut false alarms in nightly runs by isolating test data per worker.
        """),
        job("Amwaj Travel", "Software Tester", "2021-11", "2023-01", """
            Tested multi currency booking flows including refunds after partial cancellation.
            Kept the regression checklist honest after each release.
            Found a timezone defect that showed flights leaving the day before.
        """),
    ],
    "projects": [("pt-nif-check", "Validation helpers for Portuguese tax numbers, with exhaustive tests.")],
    "certs": ["ISTQB Test Automation Engineer"],
    "languages": "Portuguese, English (C1), Bulgarian",
    "grad": "Model based test generation for a library management system.",
},
"same_name": {
    "style": "classic", "dates": "month",
    "bio": "Backend developer at Delta Pay (checkout team)",
    "summary": "Checkout backend developer who likes small services, typed code and boring Fridays.",
    "jobs": [
        job("Delta Pay", "Backend Developer", "2021-07", None, """
            Work on card authorisation and the retry rules agreed with two acquiring banks.
            Added 3-D Secure status handling that cut unexplained checkout failures by a third.
            Keep the sandbox environment usable for the 12 integrators who test against it.
            Paired on the move from a shared database user to per service credentials.
        """),
        job("Qahwa Labs", "Backend Intern", "2020-06", "2020-09", """
            Added referral codes to the loyalty app.
            Wrote a load script that showed the points endpoint falling over at 40 requests a second.
            Fixed it with one index and felt very clever for a day.
        """),
    ],
    "projects": [("egp-format", "Formatting of Egyptian pound amounts in Arabic and English for templates.")],
    "certs": ["Meta Back-End Developer"],
    "languages": "Arabic, English (very good)",
    "grad": "An electronic voting prototype for student union elections.",
},
"same_name_other_org": {
    "style": "boxed", "dates": "mixed",
    "bio": "cs student -> graduate",
    "summary": "Fresh graduate interested in backend developement, ready to learn any technology the company uses.",
    "jobs": [
        job("Qahwa Labs", "Software Intern", "2023-06", "2023-12", """
            Tested the mobile app and wrote bugs in a sheet.
            Made small changes in the admin panel.
            Learned git with the team.
        """),
        job("Gozour Foods", "Data Entry Intern", "2022-07", "2022-09", """
            Entered supplier invoices into the accounting system.
            Checked totals against paper delivery notes.
            Prepared a weekly list of missing documents.
        """),
    ],
    "projects": [("calculator", "A calculator and a tic tac toe game in Python.")],
    "certs": [],
    "languages": "Arabic, English (intermediate)",
    "grad": "Library management system (team project).",
},
"no_consent": {
    "style": "sidebar", "dates": "month",
    "bio": "UI dev. I like forms that don't shout at you.",
    "summary": "Frontend developer from a travel booking product, careful about privacy and about what a page collects.",
    "jobs": [
        job("Amwaj Travel", "Frontend Developer", "2022-06", None, """
            Rebuilt the passenger details form, which halved support calls about passport fields.
            Added a seat map that works with a keyboard and a screen reader.
            Removed four third party trackers the marketing site no longer needed.
        """),
        job("Sakkara Media", "Junior Web Developer", "2021-09", "2022-05", """
            Built article templates for the Ramadan special section.
            Sped up the image heavy home page by lazy loading below the fold.
            Trained two editors on the new page builder.
        """),
    ],
    "projects": [("quiet-consent", "A consent banner that defaults to no and says so plainly.")],
    "certs": ["Deque Web Accessibility"],
    "languages": "Arabic (native), English (fluent)",
    "grad": "An accessible course registration page for visually impaired students.",
},
}
