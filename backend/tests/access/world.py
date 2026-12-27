"""Seed helpers shared by the access tests."""
import uuid
from types import SimpleNamespace

import app.models as m
from app.core.security import create_access_token, hash_password

PASSWORD = "correct-horse-battery-staple"


def auth(subject, role=None, org=None, **extra):
    data = dict(extra)
    if role:
        data["role"] = role
    if org:
        data["org_id"] = str(org)
    return {"Authorization": f"Bearer {create_access_token(subject, extra_data=data)}"}


def make_org(db):
    """One organization with every role and a candidate who did an interview and a test."""
    tag = uuid.uuid4().hex[:8]
    org = m.Organization(
        organization_name=f"org {tag}",
        admin_email=f"admin-{tag}@example.test",
        admin_password_hash=hash_password(PASSWORD),
    )
    db.add(org)
    db.commit()

    users = {}
    for role in ("hr", "technical"):
        users[role] = m.OrganizationUser(
            organization_id=org.id,
            email=f"{role}-{tag}@example.test",
            password_hash=hash_password(PASSWORD),
            first_name=role,
            last_name=tag,
            role=role,
        )
        db.add(users[role])
    db.commit()

    project = m.Project(organization_id=org.id, name=f"project {tag}")
    db.add(project)
    db.commit()
    position = m.Position(
        project_id=project.id,
        organization_id=org.id,
        job_title="Backend Engineer",
        job_description="original description",
        assigned_hr_id=users["hr"].id,
    )
    candidate = m.CandidateProfile(
        organization_id=org.id,
        email=f"candidate-{tag}@example.test",
        full_name=f"Candidate {tag}",
        username=f"candidate-{tag}",
        password_hash=hash_password(PASSWORD),
    )
    db.add(position)
    db.add(candidate)
    db.commit()
    application = m.CandidateApplication(
        candidate_id=candidate.id, position_id=position.id, organization_id=org.id
    )
    db.add(application)
    db.commit()

    headers = {
        "admin": auth(org.id, "admin", org.id),
        "hr": auth(users["hr"].id, "hr", org.id),
        "technical": auth(users["technical"].id, "technical", org.id),
        "candidate": auth(candidate.id, org=org.id, user_type="candidate"),
    }
    return SimpleNamespace(
        tag=tag, org=org, users=users, project=project, position=position,
        candidate=candidate, application=application, headers=headers,
    )


def add_interview(db, world):
    config = m.AIInterviewConfig(
        organization_id=world.org.id, position_id=world.position.id,
        title="interview", interview_type="recorded", questions=[],
    )
    db.add(config)
    db.commit()
    session = m.OngoingInterview(
        config_id=config.config_id, application_id=world.application.id,
        organization_id=world.org.id, interview_type="recorded", status="completed",
    )
    db.add(session)
    db.commit()
    response = m.InterviewResponse(
        session_id=session.session_id, question_id="q1", question_order=1,
        question_text=f"question of {world.tag}", video_url=f"/static/videos/{world.tag}.webm",
    )
    db.add(response)
    db.commit()
    return session, response
