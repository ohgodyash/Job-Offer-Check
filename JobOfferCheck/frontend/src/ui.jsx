import React, { useState } from "react";
const labels = {
  text: "Pasted text",
  screenshot: "Screenshot",
  registry: "Company registry",
  url: "Link",
  job_board: "Job board",
  company_names: "Company",
  recruiter_names: "Recruiter",
  job_ids: "Job ID",
  roles: "Role",
  rupee_amounts: "Amounts",
  locations: "Location",
  phone_numbers: "Phone",
  salaries: "Pay",
  url_verification: "Website",
  rdap: "Domain registration",
  screenshot_ocr: "Screenshot text",
  vacancy: "Job listing",
  recruiter: "Recruiter",
  text_analysis: "Offer language",
  company: "Company",
  read: "Read",
  matched: "Matched",
  unverified: "Unverified",
  mismatch: "Mismatch",
  unavailable: "Unavailable",
  scored: "Scored",
  not_applicable: "Not applicable",
};
export const label = (s) => labels[s] || s?.replaceAll("_", " ");
const paths = {
  sun: "M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  moon: "M20.7 14.5A9 9 0 0 1 9.5 3.3a9 9 0 1 0 11.2 11.2Z",
  rupee: "M6 4h12M6 8h12M7 4h4a4 4 0 0 1 0 8H7l8 8",
  building: "M3 21h18M5 21V5l10-2v18m0-13h4v13M8.5 8h2.5m-2.5 4h2.5m-2.5 4h2.5",
  check: "M5 12l4 4L19 6",
  external: "M14 4h6v6m0-6L9 15m0-10H4v15h15v-5",
  right: "m9 6 6 6-6 6",

  alert:
    "M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3ZM12 9v5m0 3v.1",
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 11v6m0-10v.1",
  photo:
    "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Zm-2 12 5-5 4.5 4.5 3.5-3.5 5 5M15 8a1.15 1.15 0 1 1 2.3 0A1.15 1.15 0 1 1 15 8Z",
  down: "m6 9 6 6 6-6",
  back: "m15 5-7 7 7 7",
  sliders:
    "M3 7h4m5 0h9M3 17h9m5 0h4M7 7a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M12 17a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0",
  help: "M22 12A10 10 0 1 1 2 12a10 10 0 1 1 20 0M9 9a3 3 0 1 1 4.7 2.5q-1.7 1-1.7 2.5m0 3.2v.2",
  plus: "M4 12h16M12 4v16",
  close: "M6 6l12 12M18 6 6 18",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  trash: "M4 6h16M7 6l1 15h8l1-15m-7 0V3h4v3M10.8 10v7m2.4 0v-7",
  shield:
    "M12 2 3.8 5v6c0 5 3.4 9 8.2 11 4.8-2 8.2-6 8.2-11V5L12 2ZM8 12l2.7 2.7L16 9",
  file: "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4",
  search: "M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3",
  history: "M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v6l3 2",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  link: "M8 11l-3 3a4 4 0 0 0 6 6l4-4M16 13l3-3a4 4 0 0 0-6-6l-4 4M8 16l8-8",
  print: "M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6z",
};
export function Icon({ name, size = 18 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}
export function ScoreRows({ rows }) {
  return (
    <>
      {rows.map((c) => (
        <div className="row points" key={c.code}>
          <span>{c.label}</span>
          <b>{c.points == null ? "Unknown" : c.points + " / " + c.maximum}</b>
        </div>
      ))}
    </>
  );
}
export function Versions({ data }) {
  return (
    <p className="meta">
      {Object.entries(data)
        .map(([k, v]) => label(k) + " " + v)
        .join(" · ")}
    </p>
  );
}
export const statusText = (c) =>
  c.code === "company_registration" && c.status === "matched" ? "On file · 2025" :
  ["agency","signatory"].includes(c.code) && c.status === "read" ? "On file · 2022" :
  c.code === "recruiter" && c.status === "matched" ? "Directory match" :
  c.code.startsWith("duplicate_") && c.status === "read" ? "Seen before" :
  c.code === "vacancy" && c.status === "read"
    ? "Previously listed"
    : c.status === "not_applicable"
      ? "Not checked"
      : label(c.status);

// Defer long content until opened. Printing temporarily opens every report disclosure.
export function Disclosure({
  title,
  children,
  printing = false,
  className = "",
  icon,
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className={"disclosure " + className}
      open={open || printing}
      onToggle={(e) => {
        if (!printing) setOpen(e.currentTarget.open);
      }}
    >
      <summary>
        {icon && <Icon name={icon} />}
        <span>{title}</span>
        <Icon name="down" size={16} />
      </summary>
      {(open || printing) && (
        <div className="body">
          {typeof children === "function" ? children() : children}
        </div>
      )}
    </details>
  );
}
// Keep the draft available if a deferred screen fails to load or render.
export class DeferredView extends React.Component {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed)
      return (
        <Notice>
          Couldn’t display this view. Copy any unsaved offer before reloading
          the page.
        </Notice>
      );
    return (
      <React.Suspense
        fallback={<p role="status">Loading {this.props.name}…</p>}
      >
        {this.props.children}
      </React.Suspense>
    );
  }
}
export function Action({
  icon,
  children,
  className = "",
  type = "button",
  ...props
}) {
  return (
    <button type={type} className={className} {...props}>
      {icon && <Icon name={icon} />} {children}
    </button>
  );
}
export function Notice({ children, retry, id, status = false }) {
  if (!children) return null;
  return (
    <div
      id={id}
      className={"notice " + (status ? "info" : "error")}
      role={status ? "status" : "alert"}
    >
      <Icon name={status ? "info" : "alert"} />
      <span>{children}</span>
      {retry && <Action onClick={retry}>Retry</Action>}
    </div>
  );
}
export function PageTitle({ title, children }) {
  return (
    <div className="heading">
      <h1>{title}</h1>
      <p>{children}</p>
    </div>
  );
}
export function Status({ item }) {
  const { status, code } = item;
  const icon =
    status === "matched" ? "check" : status === "mismatch" ? "alert" : "info";
  return (
    <span className={"status " + status}>
      <Icon name={icon} size={15} />
      {statusText({ code, status })}
    </span>
  );
}
export function Steps({ steps }) {
  return (
    <ol className="steps">
      {steps.map((step, i) => (
        <li key={i}>{step}</li>
      ))}
    </ol>
  );
}
export const models = {
  default: "App default",
  baseline: "Logistic regression (TF-IDF)",
  distilbert: "DistilBERT",
  stack: "Combined text model",
};
