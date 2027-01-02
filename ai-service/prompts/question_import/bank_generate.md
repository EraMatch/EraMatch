Write one {{LEVEL}} {{TYPE}} assessment question that tests the skill "{{SKILL}}".

Job: {{JOB}}
Write it in: {{LANGUAGE}}
Recruiter note: {{NOTE}}
Previous version to improve on: {{PREVIOUS}}
Do not repeat or rephrase any of these: {{AVOID}}

Rules:
- the question is self-contained
- mcq: 4 options of similar length, exactly one correct, no "all of the above" or "none of the above"
- essay: a reference answer and 3 to 6 yes/no checks a grader can answer from the candidate text alone, weights sum to 1
- coding: a python-style function question unless another language is given, at least 3 test cases, a complete reference solution that returns the expected value of every case. input and expected are json strings

Return one JSON object with these keys:
{{SHAPE}}
