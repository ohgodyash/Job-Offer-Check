import React, { useState, useEffect } from "react";
import { Action, Disclosure, Notice, label, models } from "./ui.jsx";
import { titleFor } from "./assessment.js";
import { request } from "./client.js";

const when = (value) =>
  new Date(value).toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  });

function Account({ account, data, load }) {
  const [role, setRole] = useState(account?.role || "reviewer");
  const [rights, setRights] = useState(
    account?.permissions || data.rights.reviewer,
  );
  const [enabled, setEnabled] = useState(account?.enabled ?? true);
  const address = account ? "staff/" + account.id : "staff";
  const self = account && account.id === data.id;
  return (
    <form
      className="staffForm"
      onSubmit={(event) => {
        event.preventDefault();
        const name = new FormData(event.currentTarget).get("name");
        load(address, account ? "PUT" : "POST", {
          role,
          enabled,
          permissions: rights,
          ...(account ? {} : { name }),
        });
      }}
    >
      {account ? (
        <h3>
          {account.name} {self && "· You"}
        </h3>
      ) : (
        <label>
          Account name
          <input
            required
            name="name"
            autoComplete="off"
            pattern="[a-z][a-z0-9_.]{2,19}"
            minLength={3}
            maxLength={20}
            placeholder="e.g. reviewer01"
          />
        </label>
      )}
      <fieldset disabled={self}>
        <label>
          Role
          <select
            value={role}
            onChange={(e) => {
              setRole(e.target.value);
              setRights(data.rights[e.target.value]);
            }}
          >
            <option value="reviewer">Reviewer</option>
            <option value="admin">Administrator</option>
          </select>
        </label>
        <div className="rights">
          {data.rights[role].map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                disabled={k === "review"}
                checked={rights.includes(k)}
                onChange={(e) =>
                  setRights(
                    e.target.checked
                      ? [...rights, k]
                      : rights.filter((r) => r !== k),
                  )
                }
              />
              {
                {
                  review: "Open queue",
                  decide: "Set review status",
                  evidence: "Read evidence",
                  users: "Manage accounts",
                  rules: "Manage rules",
                  models: "Manage models",
                  audit: "Read audit log",
                }[k]
              }
            </label>
          ))}
        </div>
        {account && (
          <label>
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => setEnabled(e.target.checked)}
            />{" "}
            Account enabled
          </label>
        )}
        <div className="tools">
          <Action type="submit">
            {account ? "Save permissions" : "Create account"}
          </Action>
          {account && (
            <Action
              onClick={() => {
                if (
                  window.confirm(
                    "Invalidate the current key for " + account.name + "?",
                  )
                )
                  load(address + "/rotate", "POST");
              }}
            >
              Replace key
            </Action>
          )}
        </div>
      </fieldset>
    </form>
  );
}

function Rule({ code, rule, data, load }) {
  const extra = !code || code.startsWith("custom_");
  const fixed = data.protected.includes(code);
  return (
    <form
      className="staffForm"
      onSubmit={(e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        const id = code || "custom_" + f.get("code");
        if (!code && data.rulebook[id])
          return window.alert("This rule already exists.");
        load("rules/" + id, "PUT", {
          enabled: fixed || f.has("enabled"),
          points: Number(f.get("points")),
          phrase: f.get("phrase") || "",
          expected: data.rules,
        });
      }}
    >
      {code ? (
        <h3>{titleFor(code)}</h3>
      ) : (
        <label>
          New rule name
          <input
            name="code"
            pattern="[a-z0-9_]{1,32}"
            maxLength={32}
            required
            placeholder="e.g. training_deposit"
          />
        </label>
      )}
      {extra && (
        <label>
          Exact phrase, ignoring case
          <input
            name="phrase"
            minLength={4}
            maxLength={100}
            required
            defaultValue={rule?.phrase}
          />
        </label>
      )}
      <div className="tools">
        <label>
          <input
            type="checkbox"
            name="enabled"
            defaultChecked={rule?.enabled ?? true}
            disabled={fixed}
          />{" "}
          Enabled
        </label>
        <label>
          Points{" "}
          <input
            type="number"
            name="points"
            min={0}
            max={60}
            defaultValue={rule?.points ?? 10}
            required
          />
        </label>
        <Action type="submit">{code ? "Save" : "Add rule"}</Action>
        {extra && code && (
          <Action
            onClick={() =>
              load("rules/" + code, "PUT", {
                points: 0,
                remove: true,
                expected: data.rules,
              })
            }
          >
            Remove
          </Action>
        )}
      </div>
    </form>
  );
}

function Versions({ rows, kind, load }) {
  return (
    <Disclosure title="Version history">
      {rows.length === 0 && <p>No changes recorded.</p>}
      {rows.map((v) => (
        <div className="staffForm" key={v.id}>
          <b>
            {v.description} {v.current && "· Active"}
          </b>
          <small>
            {when(v.created)} IST · {v.actor} · {v.digest.slice(0, 12)}
          </small>
          {!v.current &&
            (v.available ? (
              <Action
                onClick={() =>
                  load("versions/" + kind + "/" + v.id + "/restore", "POST")
                }
              >
                Restore this version
              </Action>
            ) : (
              <small>Original model files unavailable</small>
            ))}
        </div>
      ))}
    </Disclosure>
  );
}

export function Staff({ data, load, waiting, logout }) {
  return (
    <section className="sheet entry staffPanel">
      <div className="row">
        <h2>
          {data.name} · {data.role}
        </h2>
        <Action onClick={logout} disabled={waiting}>
          Sign out
        </Action>
      </div>
      <fieldset disabled={waiting}>
        {data.accounts && (
          <Disclosure title="Accounts and permissions">
            <p>
              Issue a personal key for each staff member. A second administrator
              must edit your own permissions.
            </p>
            <Account data={data} load={load} />
            {data.accounts.map((account) => (
              <Account
                key={JSON.stringify(account)}
                account={account}
                data={data}
                load={load}
              />
            ))}
          </Disclosure>
        )}
        {data.rulebook && (
          <Disclosure title={"Screening rules · " + data.rules.slice(0, 14)}>
            <p>
              Changes apply to new checks. Custom settings use screening points
              and suspend the calibrated estimate until default rules return.
              Core safety warnings stay enabled.
            </p>
            <Versions kind="rules" rows={data.rule_history} load={load} />
            <Rule data={data} load={load} />
            {Object.entries(data.rulebook).map(([code, rule]) => (
              <Rule
                key={code + data.rules}
                code={code}
                rule={rule}
                data={data}
                load={load}
              />
            ))}
          </Disclosure>
        )}
        {data.releases && (
          <Disclosure title="Model versions">
            <p>
              Activation checks the installed files and runs a sample
              prediction. Restore requires the same files.
            </p>
            {Object.entries(data.releases).map(([model, m]) => (
              <div className="staffForm" key={model}>
                <strong>
                  {models[model]} {model === data.model && "· Active"}
                </strong>
                {m ? (
                  <>
                    <small>
                      {Object.entries(m.files)
                        .map(([f, h]) => f + " " + h.slice(0, 12))
                        .join(" · ")}
                    </small>
                    <Action
                      onClick={() =>
                        load(
                          "settings?model=" +
                            model +
                            "&expected=" +
                            data.release_ids[model],
                          "PUT",
                        )
                      }
                    >
                      Verify and activate
                    </Action>
                  </>
                ) : (
                  <small>Unavailable</small>
                )}
              </div>
            ))}
            <Versions rows={data.model_history} kind="model" load={load} />
          </Disclosure>
        )}
        {data.permissions.includes("audit") && (
          <Disclosure title="Recent activity">
            {data.audit.map((a) => (
              <p key={a.id}>
                {when(a.at)} IST · {a.actor} ({a.role || "legacy"}) · {a.action}
              </p>
            ))}
          </Disclosure>
        )}
      </fieldset>
    </section>
  );
}

export function Evidence({ id, token }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    request("review/" + id + "/evidence", { headers: { "X-Staff-Key": token } })
      .then((r) => {
        if (alive) setData(r);
      })
      .catch((e) => {
        if (alive) setError(e.message);
      });
    return () => {
      alive = false;
    };
  }, [id, token]);
  if (error) return <Notice>{error}</Notice>;
  if (!data) return <p role="status">Loading redacted evidence…</p>;
  return (
    <div className="staffPanel">
      <h3>Inputs · {data.input_type}</h3>
      <p>
        Matching item numbers indicate the same value in this report. Original
        values and uploaded content are withheld.
      </p>
      {data.entities.map((e) => (
        <p key={e.id}>
          {e.value} · {label(e.type)} · {label(e.source_location)}
        </p>
      ))}
      <h3>Evidence and contributions</h3>
      {data.features.map((f) => (
        <p key={f.id}>
          {f.kind === "warning" ? titleFor(f.name) : label(f.name)} ·{" "}
          {label(f.source_type)} · {label(f.kind)}{" "}
          {f.value == null ? "unavailable" : Number(f.value.toFixed(4))}
        </p>
      ))}
      <h3>Verification sources</h3>
      {data.checks.map((c) => (
        <p key={c.id}>
          <strong>
            {label(c.code)} · {label(c.status)}
          </strong>
          <br />
          {c.source} · {when(c.checked_at)} IST{" "}
          {[
            ...new Set(
              data.entities
                .filter((e) => c.entity_ids.includes(e.id))
                .map((e) => e.value),
            ),
          ].join(", ")}
        </p>
      ))}
      <h3>Review decisions</h3>
      {!data.decisions.length && <p>No decisions yet.</p>}
      {data.decisions.map((d) => (
        <p key={d.id}>
          {when(d.created)} IST · {d.actor} · {label(d.status)} ·{" "}
          {label(d.reason)}
        </p>
      ))}
    </div>
  );
}
