import Plasma from "./Plasma.jsx";
import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { request } from "./client.js";
import { DeferredView, Action, Icon, Notice, Disclosure } from "./ui.jsx";
import Checker from "./Checker.jsx";
import "./styles.css";

const Archive = React.lazy(() => import("./Archive.jsx"));

function Guide({ config, dialog }) {
  return (
    <dialog
      ref={dialog}
      aria-labelledby="guide-title"
      onClick={(e) => {
        if (e.target === dialog.current) dialog.current.close();
      }}
    >
      <div className="guide">
        <div className="row">
          <h2 id="guide-title">How it works</h2>
          <Action
            icon="close"
            className="round"
            aria-label="Close help"
            onClick={() => dialog.current.close()}
          />
        </div>
        <p>
          Use one input or combine them to compare details. The checker can flag
          risks, but it cannot guarantee a genuine offer.
        </p>
        {[
          [
            "photo",
            "Add an offer",
            "Paste a message or screenshot, upload an English PNG or JPEG, or enter a link. Remove passwords, OTPs and personal documents first.",
          ],
          [
            "alert",
            "Review the warnings",
            "Read the highlighted request and the recommended action first. The score summarises screening signals. Even a low score cannot verify a job.",
          ],
          [
            "building",
            "Verify the employer",
            "Website checks compare domains with reviewed records without opening your link. A match cannot prove who sent the offer or whether a job is still open.",
          ],
          [
            "lock",
            "Control what you save",
            "Saving is off by default. Saved reports include keyed fingerprints for repeat checks. They exclude the original text, screenshots and contact details. Anyone using this browser profile can read them for 30 days.",
          ],
        ].map(([icon, title, copy]) => (
          <div className="feature" key={icon}>
            <Icon name={icon} size={20} />
            <div>
              <h3>{title}</h3>
              <p>{copy}</p>
            </div>
          </div>
        ))}
        {config && (
          <Disclosure
            title={config.companies.length + " employers with reviewed website records"}
          >
            <p>{config.companies.join(" · ")}</p>
            {config.india_companies && <p>Also checks {config.india_companies.toLocaleString("en-IN")} Indian company records from March 2025 and {config.agencies.toLocaleString("en-IN")} overseas recruiting agency records from August 2022. Historical records cannot confirm current authorization.</p>}
            <p>Use separate lines for Company, CIN, Agency, RA ID, Recruiter, email, Job ID, Role and Location. Put a colon after each label.</p>
          </Disclosure>
        )}
        <p className="desktopOnly">
          Use Command + Enter on Mac or Ctrl + Enter on Windows to check an
          offer.
        </p>
      </div>
    </dialog>
  );
}
function Theme() {
  const [dark, setDark] = useState(
    () => window.matchMedia("(prefers-color-scheme: dark)").matches,
  );
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }, [dark]);
  const name = dark ? "Use light mode" : "Use dark mode";
  return (
    <Action
      className="round"
      icon={dark ? "sun" : "moon"}
      title={name}
      aria-label={name}
      onClick={() => setDark(!dark)}
    />
  );
}
function App() {
  const [page, setPage] = useState("Checker");
  const [config, setConfig] = useState(null);
  const [error, setError] = useState("");
  const dialog = useRef();
  const main = useRef();
  const [revision, setRevision] = useState(0);
  const refreshConfig = () => setRevision((n) => n + 1);
  useEffect(() => {
    let current = true;
    setError("");
    request("config")
      .then((c) => {
        if (!Array.isArray(c?.companies)) throw new Error("Missing coverage");
        if (current) setConfig(c);
      })
      .catch(() => {
        if (current)
          setError(
            "Couldn’t load employer coverage or optional services. Check your connection and retry.",
          );
      });
    return () => {
      current = false;
    };
  }, [revision]);
  function go(p) {
    setPage(p);
    window.scrollTo(0, 0);
    requestAnimationFrame(() => main.current?.focus({ preventScroll: true }));
  }
  return (
    <>
      <Plasma />
      <header>
        <div className="bar">
          <div className="brand">
            <img src="/mark.svg" alt="" width="34" height="34" />
            Job Offer Check
          </div>
          <nav aria-label="Main">
            {["Checker", "History", ...(config?.review ? ["Review"] : [])].map(
              (p) => (
                <Action
                  key={p}
                  className="navItem"
                  aria-pressed={page === p}
                  title={p}
                  aria-label={p}
                  onClick={() => go(p)}
                  icon={
                    p === "Checker"
                      ? "search"
                      : p === "Review"
                        ? "file"
                        : "history"
                  }
                >
                  <span>{p}</span>
                </Action>
              ),
            )}
          </nav>
          <div className="utilities">
            <Action
              className="help"
              icon="help"
              title="How it works"
              aria-label="How it works"
              aria-haspopup="dialog"
              onClick={() => dialog.current.showModal()}
            >
              <span>How it works</span>
            </Action>
            <Theme />
          </div>
        </div>
      </header>
      <Guide dialog={dialog} config={config} />
      <main ref={main} tabIndex={-1}>
        <Notice retry={refreshConfig}>{error}</Notice>
        <div hidden={page !== "Checker"}>
          <Checker config={config} active={page === "Checker"} />
        </div>
        {page !== "Checker" && (
          <DeferredView key={page} name="summaries">
            <Archive
              key={page}
              staff={page === "Review"}
              back={() => go("Checker")}
              refreshConfig={refreshConfig}
            />
          </DeferredView>
        )}
      </main>
      <footer>
        Always confirm an offer directly with the employer before sharing
        personal details.
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
