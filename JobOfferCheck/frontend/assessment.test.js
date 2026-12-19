import test from "node:test";
import assert from "node:assert/strict";
import {
  reportView,
  passages,
  savedTitle,
  redacted,
} from "./src/assessment.js";

const base = {
  risk_score: 12,
  risk_band: "low",
  text_model_used: "baseline",
  evidence: [],
  checks: [],
  score_components: [],
  actions: [],
};
const fee = { code: "upfront_fee", sources: ["text"], excerpt: "Pay INR 500." };
const bank = {
  code: "identity_request",
  sources: ["text"],
  excerpt: "Send your bank details.",
};
test("old API responses and saved summaries use the urgent warning", () => {
  const flags = [{ code: "salary_context" }, fee, bank];
  const v = reportView({ ...base, evidence: flags }, "");
  assert.equal(v.title, "Payment requested");
  assert.ok(v.action.startsWith("Do not transfer money."));
  assert.equal(v.tone, "high");
  assert.equal(savedTitle({ flags }), v.title);
  assert.equal(
    reportView({ ...base, evidence: [bank] }, "").title,
    "Identity or bank details requested",
  );
});
test("greetings and domain-only checks have no displayed or exported score", () => {
  for (const r of [base, { ...base, risk_score: 0, text_model_used: null }]) {
    const v = reportView(r, "Hello");
    assert.equal(v.score, null);
    assert.equal(redacted(r, v).score, null);
    assert.equal(redacted(r, v).score_band, null);
    assert.deepEqual(redacted(r, v).components, []);
  }
});
test("overlapping warnings highlight a passage once, only in its own source", () => {
  const text = "Offer: Pay INR 500.";
  const items = [fee, { ...fee, code: "urgency", excerpt: "INR 500" }];
  const ranges = passages("text", text, items);
  assert.equal(ranges.length, 1);
  assert.equal(ranges[0].titles.size, 2);
  assert.equal(text.slice(ranges[0].start, ranges[0].end), fee.excerpt);
  assert.deepEqual(passages("screenshot", text, items), []);
});
test("redacted JSON omits personal data, excerpts and reassuring bands on flagged offers", () => {
  const r = {
    ...base,
    evidence: [bank],
    verdict: "Identity or bank details requested",
    summary: "Keep your details private.",
    checks: [
      {
        code: "recruiter",
        observed_value: "private@example.com",
        status: "unverified",
      },
    ],
    ocr_text: "private document",
  };
  const out = redacted(r, reportView(r, ""));
  assert.equal(out.verdict, r.verdict);
  assert.equal(out.score_band, null);
  assert.doesNotMatch(
    JSON.stringify(out),
    /Send your bank|private document|private@example/,
  );
});
test("exports distinguish learned scores and omit experimental estimates", () => {
  const pilot = {
    ...base,
    score_kind: "heuristic",
    fusion: { estimate: 0.92, status: "research_only" },
  };
  const data = redacted(pilot, reportView(pilot, "Software engineer"));
  assert.equal(data.score_kind, "heuristic");
  assert.ok(!("fusion" in data));
  const active = {
    ...base,
    score_kind: "learned_fusion",
    risk_score: 80,
    risk_band: "high",
  };
  assert.equal(
    redacted(active, reportView(active, "Software engineer")).score_kind,
    "learned_fusion",
  );
});

test("exports retain calibrated risk beside direct warnings", () => {
  const r = { ...base, evidence: [fee], score_kind: "learned_fusion",
    fraud_probability: 0.735, risk_score: 74, risk_band: "high" };
  const saved = redacted(r, reportView(r, "Pay a registration fee"));
  assert.equal(saved.fraud_probability, 0.735);
  assert.equal(saved.score_band, "high");
  assert.equal(saved.verdict, "Payment requested");
});
