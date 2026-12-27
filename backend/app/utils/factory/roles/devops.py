from . import lines

_HELPER = """def down(checks):
    streak = {{}}
    for host, ok in checks:
        {keep}
    return {out}
"""
_KEEP = "streak[host] = 0 if ok else streak.get(host, 0) + 1"
_AT3 = "sorted(h for h, n in streak.items() if n >= 3)"


def _check(name, *sentences):
    return {"check": name, "sentences": list(sentences)}


POSITION = {
    "key": "devops",
    "title": "DevOps Engineer",
    "level": "mid",
    "years": 3,
    "salary": (40000, 65000),
    "skills": ["Linux", "Docker", "Kubernetes", "Terraform", "CI/CD", "AWS", "Python", "Prometheus", "Nginx", "Networking"],
    "language": "Python",
    "jd": (
        "Keep the platform that moves merchant money boring. You will run our Kubernetes clusters, keep "
        "infrastructure in Terraform, make deployments reversible, and turn alerts into something a person "
        "can act on at 3 a.m. Three or more years operating production systems. You will share on-call and "
        "write the runbooks you wish you had found. Hybrid in Smart Village."
    ),
    "mcq": [
        {"text": "A pod restarts with exit code 137. The most likely cause is", "options": ["a syntax error", "it was killed for using too much memory", "a DNS failure", "a missing image"], "correct": 1},
        {"text": "Where should Terraform state live for a team?", "options": ["on each laptop", "committed to git", "a remote backend with locking", "in the CI logs"], "correct": 2},
        {"text": "Which deployment lets you switch back fastest?", "options": ["recreate", "blue green", "manual copy", "in place upgrade"], "correct": 1},
        {"text": "An alert fires 40 times a night and needs no action. You should", "options": ["mute all alerts", "change or delete the alert", "add more recipients", "ignore it"], "correct": 1},
    ],
    "essay": {
        "text": "After a deploy, 5 percent of requests return 502. Walk through your next thirty minutes.",
        "reference": "roll back first, communicate, check health and logs, find the difference, prevent with probes and canary",
        "checks": [
            _check("Does the answer restore service first?", "First I roll back to the previous release, finding the cause can wait ten minutes."),
            _check("Does it communicate?", "I post in the incident channel what users see, what I am doing and when I will update again."),
            _check("Does it look at the right signals?", "Then I check readiness probes, upstream errors in the proxy logs and whether pods are restarting."),
            _check("Does it compare what changed?", "I compare the two releases, including config and resource limits, not only the code."),
            _check("Does it prevent a repeat?", "Afterwards I would add a canary step that stops the rollout when the error rate rises."),
        ],
    },
    "code": {
        "text": "Write down(checks) for [host, ok] results in time order: return the sorted hosts whose last three or more checks failed.",
        "starter": "def down(checks):\n    pass\n",
        "language": "python",
        "cases": [
            ("[]", "[]"), ('[["a",false],["a",false],["a",false]]', '["a"]'), ('[["a",false],["a",false]]', "[]"),
            ('[["a",false],["a",false],["a",false],["a",true]]', "[]"),
            ('[["b",false],["a",false],["b",false],["a",false],["b",false],["a",false]]', '["a","b"]'),
            ('[["a",true],["a",true],["a",true]]', "[]"), ('[["a",false],["a",true],["a",false],["a",false]]', "[]"),
            ('[["a",true],["a",false],["a",false],["a",false]]', '["a"]'),
            ('[["a",false],["a",false],["a",false],["a",false]]', '["a"]'), ('[["x",false],["y",false],["x",true]]', "[]"),
        ],
        "solutions": {
            "strong": (_HELPER.format(keep=_KEEP, out=_AT3), 10),
            "good": (_HELPER.format(keep=_KEEP, out="[h for h, n in streak.items() if n >= 3]"), 9),
            "fair": (_HELPER.format(keep=_KEEP, out="sorted(h for h, n in streak.items() if n == 3)"), 9),
            "shaky": (_HELPER.format(keep="streak[host] = streak.get(host, 0) + (not ok)", out=_AT3), 8),
            "weak": ("def down(checks):\n    return sorted({host for host, ok in checks if not ok})\n", 6),
            "broken": ("def down(checks):\n    return hosts\n", 0),
        },
    },
    # interview points come in english and in egyptian arabic with english terms
    "interview": [
        {"text": "Tell me about an outage you handled.", "opener": "At {company} the {product} platform gave us a long night once.", "checks": [
            _check("describes impact", "Payments failed for twenty minutes because a certificate expired.", "الـ payments وقعت حوالي عشرين دقيقة عشان الـ certificate كان expired."),
            _check("own actions", "I issued a new certificate and reloaded the ingress while a colleague answered support.", "أنا طلعت certificate جديد وعملت reload للـ ingress وزميلي كان بيرد على الـ support."),
            _check("root cause", "Renewal was a manual calendar reminder and the person had left.", "التجديد كان reminder في الـ calendar وصاحبه كان ساب الشركة."),
            _check("lasting fix", "We automated renewal and alert two weeks before any expiry.", "بعدها عملنا auto renewal و alert قبل ما أي حاجة تنتهي بأسبوعين."),
        ]},
        {"text": "How do you make a deployment safe?", "opener": "For me it is mostly about going back.", "checks": [
            _check("reversible", "Every release can be rolled back with one command.", "أي release لازم أقدر أعمله rollback بأمر واحد."),
            _check("gradual", "We send a small share of traffic first and watch the error rate.", "بنبعت جزء صغير من الـ traffic الأول ونراقب الـ error rate."),
            _check("migrations", "Database changes stay compatible with the previous version for one release.", "الـ database migrations لازم تفضل شغالة مع النسخة اللي قبلها."),
            _check("automation", "Nobody deploys from a laptop, the pipeline does it the same way every time.", "محدش بيعمل deploy من اللابتوب، الـ pipeline هي اللي بتعمله بنفس الطريقة كل مرة."),
        ]},
        {"text": "Developers want admin access to production. What do you say?", "opener": "I have had this exact conversation.", "checks": [
            _check("understand need", "I ask what they are trying to do, usually it is reading logs.", "بسألهم الأول عايزين يعملوا إيه، غالبا بيبقى قراية logs."),
            _check("give safe tools", "I give them read access to logs and dashboards without asking me.", "بديهم read access على الـ logs والـ dashboards من غير ما يرجعولي."),
            _check("break glass", "For real emergencies there is temporary access that is recorded.", "ولو في emergency حقيقي في access مؤقت ومتسجل."),
            _check("explains why", "I explain it protects them too, nobody wants to be the one who deleted it.", "وبفهمهم إن ده بيحميهم هما كمان، محدش عايز يبقى هو اللي مسح حاجة."),
        ]},
    ],
}

BANK = {
    "tools": ["Helm", "Argo CD", "Grafana", "Loki", "Ansible", "GitLab CI", "CloudWatch", "Vault", "Trivy", "PagerDuty"],
    "summaries": lines("""
        DevOps engineer who measures success in quiet weekends.
        Infrastructure person with a system administration start, now mostly Terraform and Kubernetes.
        Platform engineer trying to make the safe way to deploy also the lazy way.
        I automate the second time I do something by hand, and write it down the first time.
        Engineer focused on observability, cost and recovery drills that are actually run.
        Cloud engineer who moved from support and still answers tickets politely.
    """),
    "senior": lines("""
        Moved {product} from two hand configured servers to Kubernetes with no planned downtime.
        Put all cloud resources into Terraform, including the forgotten ones that were costing 900 dollars a month.
        Cut deploy time from 45 minutes to 7 and made rollback a single command.
        Replaced 60 noisy alerts with 11 that each link to a runbook.
        Ran quarterly restore drills and found on the first one that backups of {product} were incomplete.
        Reduced AWS spend by 35 percent through rightsizing, spot nodes and deleting old snapshots.
        Built preview environments for every pull request, which product managers now use daily.
        Moved secrets out of repositories into Vault and rotated everything that had ever been committed.
        Added canary releases for the {product} API with automatic rollback on error rate.
        Led the response to a region level storage outage and wrote the public summary afterwards.
        Standardised service logs so one query follows a request across {product} services.
        Introduced image scanning and cut critical findings from 48 to 3 in one quarter.
        Planned capacity for Ramadan traffic peaks and held p99 latency steady through them.
        Onboarded four developers to on-call with shadow shifts before their first night alone.
    """),
    "junior": lines("""
        Wrote Dockerfiles for three {product} services and halved the image sizes.
        Maintained the Jenkins jobs and removed the ones nobody could explain.
        Set up disk and certificate expiry alerts after a server filled up on a holiday.
        Patched 25 Linux servers on a monthly schedule with Ansible.
        Created Grafana dashboards for the {product} queue depth and error rate.
        Configured Nginx reverse proxy and TLS for internal tools.
        Automated new joiner accounts, saving the IT team a few hours each time.
        Investigated slow builds and added dependency caching to the pipeline.
        Kept the network diagram and server inventory current, mostly by being stubborn.
        Restored a deleted {product} database table from backup and timed how long it took.
        Moved cron jobs from a developer's virtual machine to a proper scheduler.
        Wrote runbooks for the five most common {product} alerts.
    """),
    "projects": [
        ("home k3s", "A three node cluster on old laptops, used to break things safely."),
        ("tf-small-vpc", "A minimal, commented Terraform module for a two zone network."),
        ("certwatch", "Checks a list of domains and warns before certificates expire."),
        ("backup-drill", "Script that restores last night's dump into a container and counts rows."),
        ("pi-status", "Status page running on a Raspberry Pi for a family business."),
        ("log-slimmer", "Drops duplicate log lines before they reach paid storage."),
    ],
    "grad": lines("""
        An autoscaling comparison for containerised web apps under synthetic load.
        A monitoring system for the faculty's lab machines with alerting over Telegram.
        Infrastructure as code for a small private cloud on donated servers.
        An intrusion detection experiment on mirrored campus lab traffic.
        A CI pipeline generator for student software projects.
    """),
    "certs": ["AWS Solutions Architect - Associate", "Certified Kubernetes Administrator", "HashiCorp Terraform Associate", "RHCSA", "CCNA"],
    "repos": [
        ("tf-small-vpc", "Two zone network module", "HCL"),
        ("certwatch", "Certificate expiry warnings", "Python"),
        ("home-k3s", "Home cluster manifests", "Shell"),
        ("backup-drill", "Restore and verify dumps", "Shell"),
        ("helm-service-chart", "Shared chart for small services", "Smarty"),
        ("log-slimmer", "Deduplicates logs", "Go"),
        ("dotfiles", "Shell setup", "Shell"),
    ],
    "live": [
        ("A server is out of disk space. What do you do?",
         "Delete files until there is space.",
         "Find the biggest directories and clear old logs.",
         "Check what is growing with du and open file handles, free safe space, then fix rotation and add an alert before it fills again."),
        ("What is the difference between a container and a virtual machine?",
         "A container is a small virtual machine.",
         "Containers share the host kernel, virtual machines have their own.",
         "Containers are isolated processes on a shared kernel, so they start fast and weigh little, but the isolation boundary is weaker than a VM's."),
        ("Tell a manager why we should spend a sprint on reliability.",
         "Because the code is messy and we want to clean it.",
         "We have had several incidents and need to fix them.",
         "Three incidents cost us about nine hours of checkout last quarter; one sprint removes the two causes and here is how we will measure it."),
        ("A secret was pushed to a public repository. First step?",
         "Delete the commit so nobody sees it.",
         "Remove it and change the password.",
         "Rotate the secret immediately, then check access logs for use, then clean history and add a scanner to stop the next one."),
    ],
    "wrong": lines("""
        Kubernetes restarts everything by itself so monitoring is not needed.
        Backups that run without errors never need to be tested.
        Deleting the commit removes a leaked key completely.
        We should deploy on Thursday night so there is less traffic and no need to roll back.
        More replicas fix any memory leak.
    """),
    "good_files": {
        "terraform/database.tf": '''variable "environment" {
  type = string
  validation {
    condition     = contains(["staging", "prod"], var.environment)
    error_message = "environment must be staging or prod"
  }
}

resource "aws_db_instance" "main" {
  identifier                  = "shop-${var.environment}"
  engine                      = "postgres"
  instance_class              = var.environment == "prod" ? "db.t4g.medium" : "db.t4g.micro"
  allocated_storage           = 50
  storage_encrypted           = true
  backup_retention_period     = var.environment == "prod" ? 14 : 3
  deletion_protection         = var.environment == "prod"
  manage_master_user_password = true
}
''',
        "scripts/restore_check.sh": '''#!/usr/bin/env bash
set -euo pipefail

dump=${1:?usage: restore_check.sh dump.sql.gz}
name="restore-$$"
trap 'docker rm -f "$name" >/dev/null' EXIT

docker run -d --name "$name" -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16 >/dev/null
until docker exec "$name" pg_isready -q; do sleep 1; done
gunzip -c "$dump" | docker exec -i "$name" psql -q -U postgres -v ON_ERROR_STOP=1
rows=$(docker exec "$name" psql -U postgres -Atc "select count(*) from orders")
[ "$rows" -gt 0 ] || { echo "restore has no orders" >&2; exit 1; }
echo "restored $rows orders"
''',
    },
    "bad_files": {
        "deploy.sh": '''#!/bin/sh
ssh root@192.168.1.10 "cd /var/www && git pull"
ssh root@192.168.1.10 "cd /var/www && git pull"
export DB_PASSWORD=admin123
ssh root@192.168.1.10 "killall python"
ssh root@192.168.1.10 "cd /var/www && nohup python app.py &"
chmod -R 777 /var/www
echo done
''',
    },
}
