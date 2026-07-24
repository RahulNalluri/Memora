from backend.app.services.email_intelligence import EmailIntelligenceService


def test_intelligence_cleans_html_entities_and_mojibake() -> None:
    result = EmailIntelligenceService().analyze(
        subject="Work at Adobe at a stipend of â¹1.1 lac/month",
        snippet="Adobe University Hackathon&#39;26 ï»¿ Í Í",
        label_category="newsletter",
        label_importance_score=4,
        gmail_marked_important=False,
    )

    assert result.subject == "Work at Adobe at a stipend of ₹1.1 lac/month"
    assert result.snippet == "Adobe University Hackathon'26"


def test_intelligence_promotes_real_opportunity_without_requiring_action() -> None:
    result = EmailIntelligenceService().analyze(
        subject="Applications open for Adobe University Hackathon",
        snippet="Compete for an internship opportunity.",
        label_category="newsletter",
        label_importance_score=4,
        gmail_marked_important=False,
    )

    assert result.category == "work"
    assert result.importance_score == 7
    assert result.importance_reason == "Detected an internship opportunity."
    assert result.is_action_required is False
    assert result.briefing_kind == "opportunity"


def test_intelligence_recognizes_stipend_and_hiring_competition() -> None:
    service = EmailIntelligenceService()

    stipend_result = service.analyze(
        subject="Earn a stipend up to INR 25,000",
        snippet="Applications are open for students.",
        label_category="newsletter",
        label_importance_score=4,
        gmail_marked_important=False,
    )
    competition_result = service.analyze(
        subject="Campus hiring competition is now open",
        snippet="Register before the deadline.",
        label_category="newsletter",
        label_importance_score=4,
        gmail_marked_important=False,
    )

    assert stipend_result.category == "work"
    assert stipend_result.briefing_kind == "opportunity"
    assert competition_result.category == "work"
    assert competition_result.briefing_kind == "opportunity"


def test_intelligence_recognizes_startup_business_opportunity() -> None:
    result = EmailIntelligenceService().analyze(
        subject="Founder program for early-stage startups",
        snippet="Apply for this funding opportunity.",
        label_category="newsletter",
        label_importance_score=3,
        gmail_marked_important=False,
    )

    assert result.category == "work"
    assert result.importance_score == 7
    assert result.briefing_kind == "opportunity"


def test_intelligence_marks_explicit_action_request_as_important() -> None:
    result = EmailIntelligenceService().analyze(
        subject="Interview availability",
        snippet="Please confirm your availability by tomorrow.",
        label_category="personal",
        label_importance_score=5,
        gmail_marked_important=False,
    )

    assert result.category == "important"
    assert result.importance_score == 8
    assert result.is_action_required is True
    assert result.importance_reason == (
        "The message requests action: please confirm."
    )


def test_intelligence_keeps_ordinary_promotion_low_priority() -> None:
    result = EmailIntelligenceService().analyze(
        subject="Weekend sale",
        snippet="Save 20 percent on your next purchase.",
        label_category="promotion",
        label_importance_score=2,
        gmail_marked_important=False,
    )

    assert result.category == "promotion"
    assert result.importance_score == 2
    assert result.importance_reason is None
    assert result.is_action_required is False
    assert result.briefing_kind is None


def test_intelligence_truncates_summary_without_cutting_last_word() -> None:
    service = EmailIntelligenceService(summary_max_chars=30)
    result = service.analyze(
        subject="Project update",
        snippet="This is a long project update that should be shortened safely.",
        label_category="work",
        label_importance_score=5,
        gmail_marked_important=False,
    )

    assert result.summary == "This is a long project update..."
