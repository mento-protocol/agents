"""Validate the optional presentation fields of a saved report: headline metrics, outcome metric, metric groups, and the structured conclusion."""
from report_schema import array, obj, require, text

METRIC_GROUPS = ("quality", "cost")
FAILURE_KINDS = ("fair-failure", "case-defect")
STRUCTURED_KEYS = ("learnings", "failures", "findings", "limits", "next_steps")
STRUCTURED_TEXT_LIMIT = 600
SUBJECT_LIMIT = 300
METRIC_SUMMARY_LIMIT = 160
QUESTION_COUNT = 4
QUESTION_LIMIT = 200
ANSWER_LIMIT = 300
TERM_COUNT = 6
TERM_LIMIT = 40
MEANING_LIMIT = 160


def is_outcome_candidate(metric):
    """A metric can decide pass or fail for a case only when a higher score is better and each trial scores 0 or 1."""
    return (metric.get("unit") in ("percent", "fraction")
            and metric.get("aggregation") == "binary_mean"
            and metric.get("direction") == "higher")


def outcome_metric_id(data):
    """The metric that decides each case outcome, or None when the report has no such metric."""
    metrics = data["metrics"]
    chosen = data.get("outcome_metric")
    if chosen is not None:
        return chosen
    return next((m["id"] for m in metrics if is_outcome_candidate(m)), None)


def bounded_text(value, path, limit):
    text(value, path)
    require(len(value) <= limit, f"{path}: expected at most {limit} characters")


def validate_terms(items):
    """Check the author's glossary: 1 to 6 unique terms, none of them a word the page already defines, so the
    Glossary row never shows one word with two meanings."""
    # Imported here: report_conclusion imports report_cases, which imports this module.
    from report_conclusion import PAGE_TERMS
    require(isinstance(items, list) and 1 <= len(items) <= TERM_COUNT, f"terms: expected 1 to {TERM_COUNT} items")
    reserved = {term.casefold() for term in PAGE_TERMS}
    seen = set()
    for index, item in enumerate(items):
        here = f"terms[{index}]"
        obj(item, here)
        bounded_text(item.get("term"), f"{here}.term", TERM_LIMIT)
        bounded_text(item.get("meaning"), f"{here}.meaning", MEANING_LIMIT)
        # A browser shows a run of spaces as one space, so "Test  case" would read as a second "Test case".
        key = " ".join(item["term"].split()).casefold()
        require(key not in reserved, f"{here}.term: the page already defines {item['term'].strip()!r}")
        require(key not in seen, f"{here}.term: duplicate term")
        seen.add(key)


def validate_presentation(data, metrics, case_ids):
    """Check subject, questions, terms, headline_metric_ids, outcome_metric, metric.group and metric.summary.
    `metrics` maps id to metric; a metric error names its id, as in `metrics[solved].summary`."""
    if "subject" in data:
        bounded_text(data["subject"], "subject", SUBJECT_LIMIT)
    if "questions" in data:
        items = data["questions"]
        require(isinstance(items, list) and 1 <= len(items) <= QUESTION_COUNT,
                f"questions: expected 1 to {QUESTION_COUNT} items")
        for index, item in enumerate(items):
            bounded_text(item, f"questions[{index}]", QUESTION_LIMIT)
    if "terms" in data:
        validate_terms(data["terms"])
    for ident, metric in metrics.items():
        if "group" in metric:
            require(metric["group"] in METRIC_GROUPS, f"metrics[{ident}].group: use quality or cost")
        if "summary" in metric:
            bounded_text(metric["summary"], f"metrics[{ident}].summary", METRIC_SUMMARY_LIMIT)
    if "headline_metric_ids" in data:
        ids = data["headline_metric_ids"]
        require(isinstance(ids, list) and 1 <= len(ids) <= 4 and len(ids) == len(set(map(str, ids)))
                and all(isinstance(i, str) and i in metrics for i in ids),
                "headline_metric_ids: use 1 to 4 unique metric IDs from metrics")
    if "outcome_metric" in data:
        chosen = data["outcome_metric"]
        require(isinstance(chosen, str) and chosen in metrics, "outcome_metric: unknown metric")
        require(is_outcome_candidate(metrics[chosen]),
                "outcome_metric: use a higher-is-better binary_mean percent or fraction metric")


def has_failed_trial(variant, case_id, metric_id):
    return any(row.get("case_id") == case_id and row.get("status") == "completed"
               and (row.get("scores") or {}).get(metric_id) == 0 for row in variant["results"])


def validate_failures(data, items, case_ids):
    path = "conclusion.failures"
    outcome = outcome_metric_id(data)
    require(outcome is not None, f"{path}: needs an outcome metric")
    require(len(array(items, path)) >= 1, f"{path}: expected at least 1 item")
    variants = {v["id"]: v for v in data["variants"]}
    seen = set()
    for index, item in enumerate(items):
        here = f"{path}[{index}]"
        obj(item, here)
        require(isinstance(item.get("case_id"), str) and item["case_id"] in case_ids,
                f"{here}.case_id: unknown case")
        variant_id = item.get("variant_id")
        if len(variants) >= 2:
            require("variant_id" in item,
                    f"{here}.variant_id: required when the report has more than one variant")
        if "variant_id" in item:
            require(isinstance(variant_id, str) and variant_id in variants, f"{here}.variant_id: unknown variant")
        else:
            variant_id = next(iter(variants))
        require(item.get("kind") in FAILURE_KINDS, f"{here}.kind: expected fair-failure or case-defect")
        bounded_text(item.get("cause"), f"{here}.cause", 240)
        if "action" in item:
            bounded_text(item["action"], f"{here}.action", 160)
        pair = variant_id, item["case_id"]
        require(pair not in seen, f"{here}: duplicate variant and case")
        seen.add(pair)
        require(has_failed_trial(variants[variant_id], item["case_id"], outcome),
                f"{here}: no failed trial for this case")


def validate_findings(items):
    path = "conclusion.findings"
    require(isinstance(items, list) and 1 <= len(items) <= 6, f"{path}: expected 1 to 6 items")
    labels = set()
    for index, item in enumerate(items):
        here = f"{path}[{index}]"
        obj(item, here)
        bounded_text(item.get("label"), f"{here}.label", 40)
        key = item["label"].strip().casefold()
        require(key not in labels, f"{here}.label: duplicate label")
        labels.add(key)
        bounded_text(item.get("text"), f"{here}.text", 480)


def validate_text_list(items, name, count, limit):
    path = f"conclusion.{name}"
    require(isinstance(items, list) and 1 <= len(items) <= count, f"{path}: expected 1 to {count} items")
    for index, item in enumerate(items):
        bounded_text(item, f"{path}[{index}]", limit)


def validate_conclusion_detail(data, case_ids):
    """Check answers, learnings, failures, findings, limits and next_steps. Call after the conclusion's own fields
    pass."""
    conclusion = data["conclusion"]
    if "answers" in conclusion:
        validate_text_list(conclusion["answers"], "answers", QUESTION_COUNT, ANSWER_LIMIT)
        require("answer" not in conclusion, "conclusion.answers: use answers or answer, not both")
        require(len(conclusion["answers"]) == len(data.get("questions") or ()),
                "conclusion.answers: give one answer per question in questions")
    if "learnings" in conclusion:
        validate_text_list(conclusion["learnings"], "learnings", 6, 300)
    if "failures" in conclusion:
        validate_failures(data, conclusion["failures"], case_ids)
    if "findings" in conclusion:
        validate_findings(conclusion["findings"])
    if "limits" in conclusion:
        validate_text_list(conclusion["limits"], "limits", 5, 240)
    if "next_steps" in conclusion:
        validate_text_list(conclusion["next_steps"], "next_steps", 5, 200)
    if any(key in conclusion for key in STRUCTURED_KEYS):
        require(len(conclusion["text"]) <= STRUCTURED_TEXT_LIMIT,
                f"conclusion.text: expected at most {STRUCTURED_TEXT_LIMIT} characters with structured rows")
