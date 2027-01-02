from . import lines

POSITION = {
    "key": "hr",
    "title": "Talent Acquisition Specialist",
    "level": "mid",
    "years": 2,
    "salary": (16000, 26000),
    "skills": ["Sourcing", "Screening", "Interviewing", "Employer Branding", "Onboarding", "LinkedIn Recruiter", "Excel", "Labour Law", "Stakeholder Management", "Offer Negotiation"],
    "language": "HR",
    "jd": (
        "You will run hiring for engineering and operations roles from the first conversation with the hiring "
        "manager to the first week of the new joiner. Expect six to ten open roles at a time, honest updates to "
        "candidates, and numbers you can defend: time to hire, offer acceptance, where people drop out. Two or "
        "more years in recruitment, fluent Arabic and English. On site in Smart Village, one remote day."
    ),
    "mcq": [
        {"text": "Which figure tells you how long candidates wait for a decision?", "options": ["cost per hire", "time to hire", "attrition rate", "headcount"], "correct": 1},
        {"text": "Which is a structured interview?", "options": ["a friendly chat", "the same questions scored against agreed criteria", "a group discussion", "a CV walkthrough"], "correct": 1},
        {"text": "A hiring manager asks you to filter out applicants by marital status. You", "options": ["apply it quietly", "explain it is not a lawful or job related criterion", "ask the candidates", "filter only some"], "correct": 1},
        {"text": "Under Egyptian labour law a probation period is at most", "options": ["one month", "three months", "six months", "one year"], "correct": 1},
    ],
    "essay": {
        "text": "Offer acceptance for engineers fell from 80 to 50 percent in two quarters. What do you do?",
        "reference": "look at data by stage, ask candidates who declined, compare pay and speed, fix, measure again",
        "checks": [
            {"check": "Does the answer look at the data first?", "sentences": ["I would split the declines by role, level and recruiter to see where the drop really is."]},
            {"check": "Does it ask the candidates?", "sentences": ["I would call the people who declined and ask what decided it, a short honest call gets more than a form."]},
            {"check": "Does it check pay against the market?", "sentences": ["I would compare our offers with current market pay and show finance the gap with examples."]},
            {"check": "Does it check speed?", "sentences": ["I would measure days between the last interview and the offer, because good people accept the first serious one."]},
            {"check": "Does it follow up with a target?", "sentences": ["Then I would agree two changes and review the acceptance rate every month."]},
        ],
    },
    # no coding task for this role: a second written answer takes its place
    "essay2": {
        "text": "Write the message you would send a strong candidate you are not hiring after three interviews.",
        "reference": "prompt, clear decision, specific feedback, thanks, honest about the future",
        "checks": [
            {"check": "Is the decision clear?", "sentences": ["I want to tell you directly that we have decided not to move forward with an offer for this role."]},
            {"check": "Is the feedback specific?", "sentences": ["The panel liked how you explained your last project, and the gap was experience leading a team."]},
            {"check": "Does it respect their time?", "sentences": ["Thank you for giving us three interviews, I know that takes real effort."]},
            {"check": "Is the future described honestly?", "sentences": ["I cannot promise another role, but with your permission I will contact you if one fits."]},
            {"check": "Does it invite a reply?", "sentences": ["If it would help, I am happy to spend fifteen minutes on a call about the feedback."]},
        ],
    },
    "interview": [
        {"text": "Tell me about a role that was hard to fill.", "opener": "At {company}, while hiring for the {product} side, one role stayed open a long time.", "checks": [
            {"check": "describes the difficulty", "sentences": ["We needed a senior data engineer and had three applicants in six weeks."]},
            {"check": "changes approach", "sentences": ["I stopped waiting for applicants and sourced directly, with a message about the actual problem they would solve."]},
            {"check": "manages the manager", "sentences": ["I sat with the manager and we cut the must haves from nine to four."]},
            {"check": "reports the outcome", "sentences": ["We hired in the fifth week after that, and she is still there."]},
        ]},
        {"text": "How do you keep interviews fair?", "opener": "I care about this one.", "checks": [
            {"check": "same questions", "sentences": ["Everyone for a role gets the same core questions."]},
            {"check": "agreed criteria", "sentences": ["We write what a good answer looks like before meeting anyone."]},
            {"check": "independent scores", "sentences": ["Interviewers score on their own before the discussion."]},
            {"check": "job related only", "sentences": ["I stop questions about family plans or religion, politely and immediately."]},
        ]},
        {"text": "A manager rejects every candidate. What do you do?", "opener": "Yes, I know this manager.", "checks": [
            {"check": "asks for reasons", "sentences": ["I ask for one concrete reason per rejection and write them down."]},
            {"check": "finds the pattern", "sentences": ["After a few we usually see the real requirement is different from the written one."]},
            {"check": "brings data", "sentences": ["I show how long the role has been open and what the team is paying for that."]},
            {"check": "agrees next step", "sentences": ["We rewrite the profile together and review the next five the same way."]},
        ]},
    ],
}

BANK = {
    "tools": ["LinkedIn Recruiter", "Wuzzuf", "Excel", "Google Workspace", "Workable", "Zoho Recruit", "Calendly", "Canva", "Bayt", "Power BI"],
    "summaries": lines("""
        Recruiter who answers every candidate, including with bad news.
        HR professional moving from generalist work into talent acquisition for technical roles.
        Talent specialist who likes a clean pipeline sheet and a hiring manager who knows what they want.
        People person with a business degree and three years of high volume hiring behind me.
        Recruiter with a sales background, comfortable with cold outreach and with hearing no.
        HR coordinator focused on onboarding, so the first week does not undo the hiring.
    """),
    "senior": lines("""
        Filled 46 {product} roles in a year with an average time to hire of 31 days.
        Raised offer acceptance from 58 to 81 percent by moving salary talk to the first call.
        Built a referral programme that now brings a quarter of engineering hires.
        Introduced scorecards so interview panels stopped deciding on first impressions.
        Ran campus hiring at four universities and converted 14 interns to full time.
        Cut agency spend by roughly 600,000 EGP by sourcing hard roles directly.
        Rewrote job descriptions for the {product} teams, which doubled relevant applications.
        Partnered with finance on salary bands that ended case by case negotiation.
        Set a rule that no candidate waits more than five working days without an update, and kept it.
        Coached eight hiring managers on structured interviews.
        Reported drop-off by stage monthly, which showed that the take home task was losing people.
        Designed a two week onboarding plan now used by every {product} team.
        Handled a sensitive redundancy round for one department with legal and the managers.
        Grew the careers page from a list of links to stories written by the teams themselves.
    """),
    "junior": lines("""
        Screened around 80 applications a week for {product} support and sales roles.
        Scheduled interviews across three managers' calendars without too many apologies.
        Kept the applicant tracking sheet accurate and chased missing feedback.
        Prepared contracts and collected documents for new joiners at the {product} unit.
        Posted openings on Wuzzuf and LinkedIn and tracked which brought useful applicants.
        Ran first day orientation for groups of up to 15.
        Answered employee questions about leave and medical insurance.
        Organised a career fair stand and followed up with 120 students.
        Cleaned four years of candidate records and removed those past our retention period.
        Phone screened candidates in Arabic and English and wrote short, comparable notes.
        Helped run the annual engagement survey and presented the {product} results.
        Coordinated reference checks before offers went out.
    """),
    "projects": [
        ("Interview kit", "A shared folder of questions and scoring sheets for the most frequent roles."),
        ("Hiring funnel sheet", "A spreadsheet that shows where candidates stop, refreshed every Monday."),
        ("Welcome booklet", "A bilingual guide for new joiners, from parking to payslips."),
        ("Volunteer CV clinic", "Monthly sessions reviewing CVs for fresh graduates in Nasr City."),
        ("Alumni outreach", "A list and calendar for keeping in touch with good former interns."),
        ("Salary survey notes", "A yearly summary of what candidates report, kept anonymous."),
    ],
    "grad": lines("""
        A study of early attrition among call centre hires in two Cairo companies.
        How internship quality affects the decision to accept a first full time offer.
        A review of performance appraisal practice in mid sized Egyptian firms.
        Remote work and new joiner belonging, based on 90 survey answers.
        Employer branding on social media for graduate recruitment.
    """),
    "certs": ["SHRM-CP", "CIPD Level 5", "AUC HR Management Diploma", "LinkedIn Certified Professional Recruiter", "Egyptian Labour Law Course (CIPE)"],
    "repos": [],
    "live": [
        ("A candidate asks about salary in the first minute. What do you say?",
         "I would say we discuss it at the end.",
         "I would give a general range and continue.",
         "I give the band openly, ask what they need, and if we cannot meet it I say so then and save us both three interviews."),
        ("How do you source someone who is not looking?",
         "Post the job and wait.",
         "Search LinkedIn and send the job description.",
         "Find who has solved the problem we have, write a short personal message about it, and ask for a conversation rather than an application."),
        ("Two interviewers disagree completely. What happens?",
         "I would take the more senior one's opinion.",
         "I would ask them to discuss and agree.",
         "Each states the evidence behind the score against the criteria; if it is still unclear we test that one gap in a short follow up."),
        ("A new joiner wants to leave in week two. What do you do?",
         "Let them leave, they were not committed.",
         "I would talk to them and tell their manager.",
         "I listen privately first, find what differs from what we promised, fix what we can quickly and feed it back into hiring."),
    ],
    "wrong": lines("""
        Good candidates will wait as long as we need, so speed does not matter.
        You can judge a person in the first thirty seconds.
        Feedback to rejected candidates only creates problems, so silence is better.
        Asking about marriage plans helps to predict commitment.
        Salary should stay secret until the very last day.
    """),
    "good_files": {},
    "bad_files": {},
}
