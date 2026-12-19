import { Staff, Evidence } from "./Staff.jsx";
import React, { useEffect, useState } from "react";
import { savedTitle } from "./assessment.js";
import { request, key } from "./client.js";
import {
  Action,
  Disclosure,
  Icon,
  Notice,
  PageTitle,
  ScoreRows,
  Status,
  Steps,
  Versions,
  label,
} from "./ui.jsx";

const date = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
  timeZone: "Asia/Kolkata",
  hour12: true,
});
function stamp(s) {
  const value = new Date(s);
  return Number.isNaN(value.valueOf())
    ? "Date unavailable"
    : date.format(value) + " IST";
}

function Record({ item: c, staff, load, waiting, token, permissions }) {
  const [reason, setReason] = useState("checked");
  const title = savedTitle(c);
  return (
    <article className="entry sheet">
      <div className="row">
        <h2>{title}</h2>
        <time dateTime={c.created}>{stamp(c.created)}</time>
      </div>
      <p>
        {c.flags.length
          ? c.flags.length +
            " warning " +
            (c.flags.length === 1 ? "sign" : "signs")
          : "No flagged passages"}{" "}
        · {c.review === "private" ? "Private" : "Shared · " + c.review}
      </p>
      <Disclosure title="View summary">
        {() => (
          <>
            {c.actions.length > 0 && (
              <>
                <h3>What to do next</h3>
                <Steps steps={c.actions} />
              </>
            )}
            <h3>Checks</h3>
            {Object.entries(c.checks)
              .filter(([, v]) => v !== "not_applicable")
              .map(([code, status]) => (
                <div className="row points" key={code}>
                  <span>
                    {code.startsWith("email_domain_")
                      ? "Email domain"
                      : label(code)}
                  </span>
                  <Status item={{ code, status }} />
                </div>
              ))}
            {c.score != null && title !== "Domain match only" && (
              <>
                <h3>
                  {c.probability != null
                    ? (100 * c.probability).toFixed(1) +
                      "% estimated fraud probability · " +
                      c.band +
                      " risk (internal study)"
                    : c.score_kind === "learned_fusion"
                      ? c.score + " / 100 model score · " + c.band + " band"
                      : c.score + " / 100 screening points"}
                </h3>
                <ScoreRows rows={c.components} />
              </>
            )}
            <Versions data={c.versions} />
          </>
        )}
      </Disclosure>
      {staff && permissions.includes("evidence") && (
        <Disclosure title="Inspect redacted evidence">
          {() => <Evidence key={c.review} id={c.id} token={token} />}
        </Disclosure>
      )}
      {staff && permissions.includes("decide") && (
        <label className="opt">
          Reason
          <select value={reason} onChange={(e) => setReason(e.target.value)}>
            {[
              "checked",
              "possible_fraud",
              "insufficient_evidence",
              "possible_false_positive",
              "needs_confirmation",
            ].map((r) => (
              <option value={r} key={r}>
                {label(r)}
              </option>
            ))}
          </select>
        </label>
      )}
      {staff ? (
        permissions.includes("decide") && (
          <div className="tools">
            {["reviewed", "escalated", "pending"].map((s) => (
              <Action
                key={s}
                disabled={waiting || c.review === s}
                onClick={() =>
                  load(
                    "review/" + c.id + "?status=" + s + "&reason=" + reason,
                    "PUT",
                  )
                }
              >
                {
                  {
                    reviewed: "Mark reviewed",
                    escalated: "Escalate",
                    pending: "Mark pending",
                  }[s]
                }
              </Action>
            ))}
          </div>
        )
      ) : (
        <Action
          icon="trash"
          className="remove"
          disabled={waiting}
          onClick={() => {
            if (window.confirm("Permanently delete this saved summary?"))
              load("history/" + c.id, "DELETE");
          }}
        >
          Delete summary
        </Action>
      )}
    </article>
  );
}

export default function Archive({ staff, back, refreshConfig }) {
  const [waiting, setWaiting] = useState(!staff);
  const [data, setData] = useState(null);
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [issued, setIssued] = useState("");
  function logout() {
    setToken("");
    setIssued("");
    setData(null);
    setFeedback("");
    setError("");
  }
  async function load(path, method, payload) {
    setWaiting(true);
    setError("");
    setFeedback("");
    try {
      const headers = staff ? { "X-Staff-Key": token } : key();
      if (path) {
        const result = await request(
          path,
          payload
            ? {
                headers: { ...headers, "Content-Type": "application/json" },
                method,
                body: JSON.stringify(payload),
              }
            : { headers, method },
        );
        if (result.key) setIssued(result.key);
        if (
          path.startsWith("settings?") ||
          path.startsWith("versions/") ||
          path.startsWith("rules/")
        )
          refreshConfig();
        setFeedback(
          method === "DELETE" ? "Summary deleted." : "Changes saved.",
        );
      }
      setData(await request(staff ? "review" : "history", { headers }));
    } catch (err) {
      setData(null);
      setError(err.message);
    } finally {
      setWaiting(false);
    }
  }
  useEffect(() => {
    if (!staff) load();
  }, [staff]);
  const cases = staff ? data?.cases : data;
  return (
    <div className="archive">
      <PageTitle title={staff ? "Review queue" : "Saved assessments"}>
        {staff
          ? "Only reports shared with reviewers appear here."
          : "Private summaries are available in this browser for 30 days."}
      </PageTitle>
      {staff && !data && (
        <form
          className="sheet login"
          onSubmit={(e) => {
            e.preventDefault();
            load();
          }}
        >
          <label>
            Personal staff key
            <input
              required
              type="password"
              disabled={waiting}
              autoComplete="off"
              value={token}
              onChange={(e) => {
                setToken(e.target.value);
                setData(null);
                setError("");
                setFeedback("");
              }}
            />
          </label>
          <Action type="submit" className="primary" disabled={waiting}>
            Open queue
          </Action>
        </form>
      )}
      {waiting && <p role="status">Loading summaries…</p>}
      <Notice retry={!staff ? () => load() : null}>{error}</Notice>
      <Notice status>{feedback}</Notice>
      {issued && (
        <section className="sheet entry staffPanel" role="status">
          <h2>New personal key</h2>
          <p>Save it securely now. It cannot be retrieved later.</p>
          <code>{issued}</code>
          <Action onClick={() => setIssued("")}>Dismiss key</Action>
        </section>
      )}
      {data?.role && (
        <Staff data={data} load={load} waiting={waiting} logout={logout} />
      )}
      {cases?.length === 0 && (
        <section className="sheet empty">
          <Icon name="history" size={34} />
          <h2>{staff ? "Queue is empty" : "No saved summaries"}</h2>
          {!staff && (
            <>
              <p>
                Saving is off by default. Open Analysis settings in the checker
                to save a summary without your original message or screenshot.
              </p>
              <Action icon="back" onClick={back}>
                Back to checker
              </Action>
            </>
          )}
        </section>
      )}
      {cases?.map((item) => (
        <Record
          key={item.id}
          item={item}
          token={token}
          permissions={data?.permissions}
          staff={staff}
          waiting={waiting}
          load={load}
        />
      ))}
    </div>
  );
}
