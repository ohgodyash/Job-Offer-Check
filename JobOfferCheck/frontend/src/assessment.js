import warnings from "../../data/warnings.json" with { type: "json" };

const rules = new Map(
  warnings.map(([code, title, action], priority) => [
    code,
    { title, action, priority },
  ]),
);
const rank = (item) => rules.get(item.code)?.priority ?? rules.size;
export const titleFor = (code) =>
  rules.get(code)?.title || code.replaceAll("_", " ");
const urgent = new Set([
  "secret_request",
  "identity_request",
  "upfront_fee",
  "historical_warning",
]);

export function reportView(r, text) {
  const evidence = [...r.evidence].sort((a, b) => rank(a) - rank(b));
  const first = evidence[0];
  const rule = rules.get(first?.code);
  const domainOnly =
    r.domain_only || (!first && !r.text_model_used && r.risk_score === 0);
  // A browser can load the new build while the local Python process still
  // serves the previous API. Never turn a one-word greeting into reassurance.
  const sparse =
    !r.verdict &&
    !first &&
    !domainOnly &&
    new Set((text + " " + (r.ocr_text || "")).toLowerCase().match(/\p{L}+/gu))
      .size < 2;
  const score = domainOnly || sparse ? null : r.risk_score;
  const review =
    r.model_flagged ||
    r.risk_band === "high" ||
    r.risk_band === "medium" ||
    (!r.verdict &&
      r.checks.some(
        (c) =>
          c.code === "text_analysis" && c.detail?.includes("exceeds or meets"),
      ));
  const title =
    r.verdict ||
    rule?.title ||
    (first
      ? "Warning signs found"
      : domainOnly
        ? "Domain match only"
        : score == null
          ? "Insufficient evidence"
          : review
            ? "Review this offer carefully"
            : "No warning signs detected");
  const action = r.verdict
    ? r.summary
    : rule?.action ||
      (domainOnly
        ? "Only the website matched. The vacancy and sender still need independent confirmation."
        : score == null
          ? "Add the original job description, recruiter message or a clearer screenshot."
          : review
            ? "Check the job and recruiter directly with the employer."
            : "This check cannot confirm that the offer is genuine. Verify the sender independently.");
  const tone =
    urgent.has(first?.code) || (r.risk_band === "high" && score != null)
      ? "high"
      : first || (review && score != null)
        ? "medium"
        : "neutral";
  return { title, action, tone, evidence, score, domainOnly, sparse };
}

export function savedTitle(c) {
  const first = [...c.flags].sort((a, b) => rank(a) - rank(b))[0];
  return (
    c.verdict ||
    (first
      ? titleFor(first.code)
      : c.score == null
        ? "Insufficient evidence"
        : c.score === 0 && !c.model
          ? "Domain match only"
          : "Saved check")
  );
}

// Match exact excerpts in the submitted content. Render as ordinary React text,
// including untrusted markup. Multiple rules may refer to one sentence.
export function passages(source, text, evidence) {
  const ranges = new Map();
  for (const item of evidence) {
    const value = item.excerpt || item.observed_value;
    if (!value || !item.sources.includes(source)) continue;
    const start = text.indexOf(value);
    if (start < 0) continue;
    const end = start + value.length;
    const range = ranges.get(start) || { start, end, titles: new Set() };
    range.end = Math.max(range.end, end);
    range.titles.add(titleFor(item.code));
    ranges.set(start, range);
  }
  const merged = [];
  for (const next of [...ranges.values()].sort((a, b) => a.start - b.start)) {
    const prev = merged.at(-1);
    if (prev && next.start < prev.end) {
      prev.end = Math.max(prev.end, next.end);
      next.titles.forEach((t) => prev.titles.add(t));
    } else merged.push(next);
  }
  return merged;
}

export function redacted(r, view) {
  const { title, action, score, evidence } = view;
  return {
    verdict: title,
    summary: action,
    score,
    score_kind: score == null ? null : r.score_kind || "heuristic",
    fraud_probability: score == null ? null : r.fraud_probability ?? null,
    score_band:
      score == null || (r.fraud_probability == null && (evidence.length || r.model_flagged)) ? null : r.risk_band,
    notice: score == null ? null : r.score_notice,
    components: score == null ? [] : r.score_components,
    actions: r.actions,
    versions: r.versions,
    evidence: evidence.map(({ code, sources }) => ({ code, sources })),
    checks: r.checks.map(({ code, status }) => ({
      code,
      status: view.sparse && code === "text_analysis" ? "unavailable" : status,
    })),
  };
}
