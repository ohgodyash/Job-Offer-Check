from pydantic import BaseModel


class ScoreComponent(BaseModel):
    code: str
    label: str
    points: int | None
    maximum: int


def score_components(text_score, evidence, readable_text, domain_checked):
    codes = {item.code for item in evidence}
    components = [
        ScoreComponent(
            code="text_model",
            label="Job-ad text model",
            points=None if text_score is None else round(40 * text_score),
            maximum=40,
        )
    ]
    for code, label, maximum, evaluated in [
        ("upfront_fee", "Upfront payment request", 35, readable_text),
        ("company_domain_mismatch", "Company-domain mismatch", 25, domain_checked),
        ("urgency", "Pressure to act", 10, readable_text),
    ]:
        points = maximum if code in codes else (0 if evaluated else None)
        components.append(
            ScoreComponent(code=code, label=label, maximum=maximum, points=points)
        )
    for code, (label, weight) in EXTRA.items():
        if code in codes:
            components.append(
                ScoreComponent(code=code, label=label, maximum=weight, points=weight)
            )
    return components


def band(score):
    if score < 30:
        return "low"
    if score < 60:
        return "medium"
    return "high"


EXTRA = {
    "no_interview": ("Guaranteed hiring or interview bypass", 12),
    "identity_request": ("Identity or bank details requested", 15),
    "secret_request": ("Password or payment code requested", 60),
    "source_conflict": ("Conflicting details", 15),
    "contact_conflict": ("Recruitment email policy conflict", 15),
}
