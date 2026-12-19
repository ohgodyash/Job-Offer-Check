import React, { useEffect, useState } from "react";
import { flushSync } from "react-dom";
import {
  Icon,
  Action,
  Disclosure,
  Notice,
  Steps,
  Status,
  ScoreRows,
  Versions,
  label,
} from "./ui.jsx";
import { reportView, redacted, passages, titleFor } from "./assessment.js";
const featureNames = {
  distilbert: "DistilBERT text score",
  rule_indicators: "Warning signs",
  company_verification: "Employer checks",
  domain_email_conflict: "Website or email conflict",
  ocr_text_conflict: "Message and screenshot differences",
  payment_behaviour: "Payment request",
  infrastructure_reuse: "Domain history and email infrastructure",
  entity_conflict: "Conflicting details",
};
function FusionDetails({ model, printing }) {
  const pilot = model.status !== "reviewed";
  const percent = (n) => (100 * n).toFixed(2) + (pilot ? " / 100" : "%");
  const learned = model.variable_features;
  return (
    <Disclosure
      title={pilot ? "Research estimate" : "How the model scored this offer"}
      printing={printing}
      icon="sliders"
    >
      {pilot && (
        <p>
          Experimental estimate only. It does not affect the score above.
          {model.screenshots === 0 && " This earlier study had no original screenshots."}
        </p>
      )}
      {model.protocol === "grouped" && (
        <p>
          Internally evaluated on {model.cases} cases, including {model.screenshots} with images.
          The study had equal numbers of genuine and fraudulent offers.
          The score does not measure the chance that a job is fraudulent in the real world.
        </p>
      )}
      {model.synthetic_training_count > 0 && (
        <p>
          Training also used {model.synthetic_training_count} simulated
          screenshot examples.
        </p>
      )}
      <h3>
        {percent(model.estimate)} · {model.band} band
      </h3>
      <p>
        Medium starts at {percent(model.thresholds[0])}. High starts at{" "}
        {percent(model.thresholds[1])}.
      </p>
      <p>
        {learned.length} of 8 inputs varied during training. Positive values
        raise the estimate and negative values lower it. Values are
        contributions to the log odds.
      </p>
      {Object.entries(model.logit_terms).map(([code, term]) => (
        <div className="row points" key={code}>
          <span>{featureNames[code] || label(code)}</span>
          <b>{learned.includes(code) ? term.toFixed(3) : "Untrained"}</b>
        </div>
      ))}
      <p className="meta">
        Model {model.model} · Intercept {model.offset.toFixed(3)}
      </p>
    </Disclosure>
  );
}
function Checks({ checks }) {
  return checks
    .filter((c) => c.status !== "not_applicable")
    .map((c) => (
      <div key={c.code + (c.observed_value || "")} className="check">
        <div className="row">
          <b>{c.label}</b>
          <Status item={c} />
        </div>
        <p>
          {c.code === "rdap" && c.status === "unavailable"
            ? "Domain registration information was unavailable."
            : c.detail}
        </p>
        {c.observed_value && <p className="observed">{c.observed_value}</p>}
        {c.source_url && (
          <a target="_blank" rel="noreferrer" href={c.source_url}>
            View source <Icon name="external" size={14} />
          </a>
        )}
      </div>
    ));
}
function Verification({ checks, printing }) {
  const employer = checks.find((c) => c.code === "company")?.observed_value;
  const core = [
    ["company", "Company website record"],
    ...checks.filter((c) => ["company_registration","lei","agency","signatory","rdap","duplicate_ad","duplicate_screenshot"].includes(c.code) && c.status !== "not_applicable").map(c => [c.code, c.label]),
    ["url_verification", "Website"],
    ["official_domain", "Claimed website"],
    ["vacancy", "Job listing"],
    ["recruiter", "Recruiter"],
  ];
  const other = checks.filter(
    (c) =>
      c.status !== "not_applicable" && !core.some(([code]) => code === c.code),
  );
  return (
    <section className="verification sheet">
      <h2>Verification{employer ? " · " + employer : ""}</h2>
      <dl className="facts">
        {core.map(([code, name]) => {
          const c = checks.find((item) => item.code === code);
          if (!c && code === "official_domain") return null;
          return (
            <div key={code}>
              <dt>{name}</dt>
              <dd>
                <Status item={c || { code, status: "unverified" }} />
              </dd>
            </div>
          );
        })}
      </dl>
      {checks.some((c) => c.status !== "not_applicable") ? (
        <Disclosure
          printing={printing}
          title="Verification details and sources"
        >
          <Checks
            checks={checks.filter((c) =>
              core.some(([code]) => code === c.code),
            )}
          />
          <Checks checks={other} />
        </Disclosure>
      ) : (
        <p>
          Include an employer, job link or recruiter email to check these
          details.
        </p>
      )}
    </section>
  );
}

function Original({ source, text, evidence }) {
  if (!text) return null;
  const parts = [];
  let offset = 0;
  for (const { start, end, titles } of passages(source, text, evidence)) {
    parts.push(
      text.slice(offset, start),
      <mark key={start} title={[...titles].join(" · ")}>
        {text.slice(start, end)}
      </mark>,
    );
    offset = end;
  }
  return (
    <>
      <h3>{label(source)}</h3>
      <pre dir="auto">
        {parts}
        {text.slice(offset)}
      </pre>
    </>
  );
}

function Warning({ item }) {
  const sample = item.excerpt || item.observed_value;
  return (
    <article className="flag">
      <p>{item.explanation}</p>
      {sample && <blockquote dir="auto">{sample}</blockquote>}
      <small>{item.sources.map(label).join(" · ")}</small>
    </article>
  );
}

export default function Assessment({ result: r, text, url }) {
  const view = reportView(r, text);
  const { title, action, tone, score, evidence, domainOnly } = view;
  const [lead, ...rest] = evidence;
  const [printing, setPrinting] = useState(false);
  const analysis = r.checks.filter((c) =>
    ["text_analysis", "screenshot_ocr"].includes(c.code),
  );
  const verification = r.checks.filter((c) => !analysis.includes(c));
  const failedImage = analysis.find(
    (c) => c.code === "screenshot_ocr" && c.status === "unavailable",
  );
  const steps = r.actions.filter(
    (step, i) => step !== action && !(lead && !r.verdict && i === 0),
  );
  useEffect(() => {
    const before = () => flushSync(() => setPrinting(true));
    const after = () => setPrinting(false);
    window.addEventListener("beforeprint", before);
    window.addEventListener("afterprint", after);
    return () => {
      window.removeEventListener("beforeprint", before);
      window.removeEventListener("afterprint", after);
    };
  }, []);
  function download() {
    const blob = new Blob([JSON.stringify(redacted(r, view), null, 2)], {
      type: "application/json",
    });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "offer-summary.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  return (
    <div className="result">
      <section className={"sheet verdict " + tone}>
        <div className="verdictTitle">
          <Icon name={tone === "neutral" ? "info" : "alert"} size={27} />
          <h1>{title}</h1>
        </div>
        <p>{action}</p>
        {score != null && r.risk_band && (
          <div className="riskEstimate">
            <strong>{r.risk_band[0].toUpperCase() + r.risk_band.slice(1)} risk</strong>
            {r.fraud_probability != null ? (
              <>
                <span>Estimated fraud probability <b>{(100 * r.fraud_probability).toFixed(1)}%</b></span>
                <small>Internally calibrated on a balanced study sample. Real-world odds may differ. Follow any direct warnings.</small>
              </>
            ) : (
              <small>Screening category only. No calibrated probability available.</small>
            )}
          </div>
        )}
        {lead && (
          <div className="lead">
            <blockquote dir="auto">
              {lead.excerpt || lead.observed_value}
            </blockquote>
            <small>{lead.sources.map(label).join(" · ")}</small>
          </div>
        )}
        {failedImage && (score != null || lead || domainOnly) && (
          <p className="coverage">
            Screenshot text was unavailable. Paste the wording or try a clearer
            image.
          </p>
        )}
        {lead && (
          <Disclosure printing={printing} title="Why this was flagged">
            <p>{lead.explanation}</p>
          </Disclosure>
        )}
        {r.saved_id && (
          <p className="saved" role="status">
            Summary saved to history.
          </p>
        )}
        <Notice>{r.save_error}</Notice>
      </section>
      <Verification checks={verification} printing={printing} />
      <section className="sheet evidence" aria-label="Supporting evidence">
        {rest.length > 0 && (
          <div className="warnings">
            <h2>
              {rest.length} more warning {rest.length === 1 ? "sign" : "signs"}
            </h2>
            {rest.map((item, i) => (
              <Disclosure
                key={i}
                printing={printing}
                title={titleFor(item.code)}
              >
                <Warning item={item} />
              </Disclosure>
            ))}
          </div>
        )}
        <h2>Report details</h2>
        {steps.length > 0 && (score != null || lead || domainOnly) && (
          <Disclosure icon="check" title="What to do next" printing={printing}>
            <Steps steps={steps} />
          </Disclosure>
        )}
        {(text || r.ocr_text || url) && (
          <Disclosure
            icon="file"
            title="Original offer and extracted details"
            printing={printing}
          >
            {() => (
              <>
                <Original source="text" text={text} evidence={evidence} />
                <Original
                  source="screenshot"
                  text={r.ocr_text}
                  evidence={evidence}
                />
                <Original source="url" text={url} evidence={evidence} />
                {Object.entries(r.sources).map(
                  ([src, fields]) =>
                    Object.keys(fields).length > 0 && (
                      <div key={src}>
                        <h3>{label(src)} details</h3>
                        <dl>
                          {Object.entries(fields).map(([k, v]) => (
                            <React.Fragment key={k}>
                              <dt>{label(k)}</dt>
                              <dd>{v.join(", ")}</dd>
                            </React.Fragment>
                          ))}
                        </dl>
                      </div>
                    ),
                )}
              </>
            )}
          </Disclosure>
        )}
        <Disclosure
          icon="sliders"
          printing={printing}
          title={score != null ? "Score breakdown" : "Analysis details"}
        >
          {score != null && r.score_kind === "learned_fusion" ? (
            <>
              <h3>
                {score} / 100 model score · {r.risk_band} risk
              </h3>
              <p>{r.score_notice}</p>
            </>
          ) : score != null ? (
            <>
              <h3>{score} / 100 screening points</h3>
              <p>
                {r.score_notice || "Provisional score"}. Points don’t measure
                the probability of fraud. Missing checks add no points.
              </p>
              <ScoreRows rows={r.score_components} />
              <p>
                Each warning counts once, up to 100 points overall. A sensitive
                request can require action at any score.
              </p>
            </>
          ) : (
            <p>
              {domainOnly
                ? "A website match alone can’t establish who sent an offer."
                : "There isn’t enough evidence to score this offer."}
            </p>
          )}
          {!view.sparse && <Checks checks={analysis} />}
          {r.text_model_used && !view.sparse && (
            <p>
              The model learned from historical job ads. Accuracy on private
              messages and screenshots is unknown.
            </p>
          )}
          {r.experimental && score != null && (
            <p>
              Research model · {r.experimental.band} band. Experimental output
              only.
            </p>
          )}
          <Versions data={r.versions} />
        </Disclosure>
        {r.fusion && score != null && (
          <FusionDetails model={r.fusion} printing={printing} />
        )}
        <div className="tools">
          <Action icon="download" onClick={download}>
            Export JSON
          </Action>
          <Action icon="print" onClick={() => window.print()}>
            Print full report
          </Action>
        </div>
        <small className="printNote">
          JSON excludes messages and contact details. Printed reports include
          them.
        </small>
      </section>
    </div>
  );
}
