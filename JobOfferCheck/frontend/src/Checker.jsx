import React, { useRef, useState, useEffect, useLayoutEffect } from "react";
import {
  Icon,
  DeferredView,
  Action,
  PageTitle,
  Notice,
  models,
} from "./ui.jsx";
import { request, key } from "./client.js";
const Assessment = React.lazy(() => import("./Assessment.jsx"));
const examples = [
  [
    "Fee request",
    "Company: Infosys\nRole: Data Entry Operator\nLocation: Pune\nSalary: INR 75,000 per month\nNo interview required.\nPay a registration fee of INR 500 within 30 minutes. Contact us on Telegram.\nRecruiter: Sample Agent\njobs@sample.example",
    "",
  ],
  [
    "Domain mismatch",
    "Company: Anthropic\nOfficial domain: example.com\nApply for the developer role on our website.",
    "example.com/jobs",
  ],
  [
    "Published listing",
    "Company: Wipro\nRole: Developer L4\nLocation: Pune\nJob ID: 213714",
    "https://careers.wipro.com/job/DEVELOPER-L4/213714-en_US",
  ],
];
function Toggle({ checked, change, children }) {
  return (
    <label className="opt">
      <span>{children}</span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        onChange={(e) => change(e.target.checked)}
      />
    </label>
  );
}
function Attachment({ file, choose, input, busy, invalid }) {
  const [drag, setDrag] = useState(false),
    [preview, setPreview] = useState(null);
  useEffect(() => {
    if (!file || !URL.createObjectURL) return;
    const src = URL.createObjectURL(file);
    setPreview(src);
    return () => URL.revokeObjectURL(src);
  }, [file]);
  return (
    <div
      className={"upload" + (drag ? " over" : "") + (file ? " attached" : "")}
      onDragOver={(e) => {
        e.preventDefault();
        if (!busy) setDrag(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setDrag(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        if (!busy && e.dataTransfer.files.length)
          choose(
            e.dataTransfer.files.length === 1
              ? e.dataTransfer.files[0]
              : { size: 0 },
          );
      }}
    >
      <input
        type="file"
        id="pic"
        name="screenshot"
        ref={input}
        accept="image/png,image/jpeg"
        aria-label="Screenshot"
        aria-invalid={invalid}
        aria-describedby={invalid ? "image-error" : undefined}
        onChange={(e) => {
          if (e.target.files[0]) choose(e.target.files[0]);
          e.target.value = "";
        }}
      />
      {file && preview ? (
        <img src={preview} alt="" />
      ) : (
        <Icon name="photo" size={22} />
      )}
      <div>
        <span title={file?.name}>
          {file ? file.name : drag ? "Drop screenshot here" : "Add screenshot"}
        </span>
        <small>
          {file
            ? (file.size / 1024 / 1024).toFixed(2) + " MB · Replace"
            : "PNG or JPEG · 5 MB max"}
        </small>
      </div>
      {file ? (
        <button
          type="button"
          className="round"
          aria-label="Remove screenshot"
          onClick={() => choose(null)}
        >
          <Icon name="close" size={15} />
        </button>
      ) : (
        <Icon name="plus" size={19} />
      )}
    </div>
  );
}
export default function Checker({ config, active }) {
  const [text, setText] = useState(""),
    [url, setUrl] = useState(""),
    [file, setFile] = useState(null);
  const [model, setModel] = useState("default"),
    [live, setLive] = useState(false),
    [save, setSave] = useState(false),
    [share, setShare] = useState(false);
  const [result, setResult] = useState(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(null);
  // Match the API's Unicode character count, including supplementary characters.
  const textCount = React.useMemo(() => Array.from(text).length, [text]);
  const urlCount = React.useMemo(() => Array.from(url).length, [url]);
  const countLabel = textCount.toLocaleString("en-IN");
  const link = useRef();
  const [draft, setDraft] = useState(null);
  const [exampleName, setExampleName] = useState("");
  const shortcut = /Mac/.test(navigator.platform) ? "⌘ Enter" : "Ctrl + Enter";
  function showError(message, where = "form") {
    setError({ message, where });
    requestAnimationFrame(() => {
      const el = {
        text: field.current,
        url: link.current,
        image: upload.current,
      }[where];
      if (el) el.focus({ preventScroll: true });
      (el || form.current?.querySelector('[role="alert"]'))?.scrollIntoView({
        block: "center",
      });
    });
  }
  function issue(where) {
    return error?.where === where ? (
      <Notice id={where + "-error"}>{error.message}</Notice>
    ) : null;
  }
  const upload = useRef(),
    field = useRef(),
    report = useRef(),
    form = useRef(),
    options = useRef();
  const focusForm = () =>
    requestAnimationFrame(() => field.current?.focus({ preventScroll: true }));
  const top = () => window.scrollTo?.(0, 0);
  useEffect(() => {
    if (result && active) {
      report.current.focus({ preventScroll: true });
      top();
    }
  }, [result, active]);
  useLayoutEffect(() => {
    const el = field.current;
    if (!el || !active || result || CSS.supports("field-sizing", "content"))
      return;
    function fit() {
      el.style.height = "auto";
      el.style.height = el.scrollHeight + "px";
    }
    fit();
  }, [text, active, result]);
  const [rejected, setRejected] = useState(false);
  function choose(f) {
    if (
      f &&
      (!f.size ||
        f.size > 5242880 ||
        !["image/jpeg", "image/png"].includes(f.type))
    ) {
      setFile(null);
      setRejected(true);
      showError(
        "Choose one PNG or JPEG up to 5 MB. No screenshot is attached.",
        "image",
      );
      return;
    }
    setError(null);
    setRejected(false);
    setFile(f || null);
  }
  function clear() {
    if (
      draft &&
      !window.confirm(
        "Clear this example and your original draft? Choose Cancel to keep both.",
      )
    )
      return;
    setDraft(null);
    setExampleName("");
    setText("");
    setUrl("");
    choose(null);
    setSave(false);
    setLive(false);
    setShare(false);
    setModel("default");
    setResult(null);
    if (options.current) options.current.open = false;
    top();
    focusForm();
  }
  function example(index) {
    const entry = examples[index];
    if (!entry) return;
    if (!draft && !exampleName && (text || url || file))
      setDraft({ text, url, file });
    setExampleName(entry[0]);
    choose(null);
    setText(entry[1]);
    setUrl(entry[2]);
    focusForm();
  }
  function edited() {
    if (!draft) setExampleName("");
    if (!rejected) setError(null);
  }
  function restoreDraft() {
    setText(draft.text);
    setUrl(draft.url);
    choose(draft.file);
    setDraft(null);
    setExampleName("");
    focusForm();
  }
  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    if (rejected) {
      showError(
        "Replace the rejected file or continue without a screenshot.",
        "image",
      );
      return;
    }
    setError(null);
    if (textCount > 20000 || urlCount > 2048) {
      const long = textCount > 20000;
      showError(
        long
          ? "Shorten the message to 20,000 characters."
          : "Shorten the link to 2,048 characters.",
        long ? "text" : "url",
      );
      return;
    }
    if (!(text.trim() || url.trim() || file)) {
      showError(
        "Paste a message, attach a screenshot or enter a link.",
        "text",
      );
      return;
    }
    setBusy(true);
    try {
      const body = new FormData();
      body.set("url", url.trim());
      body.set("text", text.trim());
      body.set("model", model);
      if (live && config?.live_option) body.set("live", "true");
      if (file) body.set("screenshot", file);
      if (save) {
        body.set("save", "true");
        if (share && config?.review) body.set("share", "true");
      }
      const data = await request("analyze", {
        method: "POST",
        headers: save ? key() : {},
        body,
      });
      if (
        ![
          data?.checks,
          data?.actions,
          data?.evidence,
          data?.score_components,
        ].every(Array.isArray) ||
        !data.sources ||
        !data.versions
      )
        throw new Error(
          "The assessment is incomplete. Your draft is still here. Try again.",
        );
      setResult(data);
    } catch (err) {
      if (/URL|HTTP or HTTPS/i.test(err.message))
        showError(
          "Enter a website like example.com/careers, without spaces.",
          "url",
        );
      else if (/screenshot|image|PNG|JPEG/i.test(err.message))
        showError(err.message, "image");
      else showError(err.message);
    } finally {
      setBusy(false);
    }
  }
  function exampleNotice() {
    return (
      exampleName && (
        <div className="exampleNote">
          <span role="status">Example · {exampleName}</span>
          {draft && (
            <Action
              onClick={() => {
                setResult(null);
                top();
                restoreDraft();
              }}
            >
              Restore draft
            </Action>
          )}
        </div>
      )
    );
  }
  const filled = !!(file || text || url);
  return (
    <>
      <div hidden={!!result}>
        <PageTitle title="Check a job offer">
          Spot warning signs in a recruiter’s message, screenshot or job link.
        </PageTitle>
        <div className="workspace">
          <div>
            <form
              className="sheet composer"
              ref={form}
              onSubmit={submit}
              aria-busy={busy}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && !busy) {
                  e.preventDefault();
                  form.current.requestSubmit();
                }
              }}
              onPaste={(e) => {
                const image = Array.from(e.clipboardData?.files || []).find(
                  (f) => f.type.startsWith("image/"),
                );
                if (image && !busy) {
                  e.preventDefault();
                  edited();
                  choose(image);
                }
              }}
            >
              <fieldset disabled={busy}>
                <div className="row formTitle">
                  <label htmlFor="offer">Offer or message</label>
                  <small className="count desktopOnly">
                    {countLabel} / 20,000
                  </small>
                  <div className="example mobileOnly">
                    <Icon name="file" size={16} />
                    Try an example
                    <Icon name="down" size={13} />
                    <select
                      aria-label="Load an example"
                      onChange={(e) => {
                        example(e.target.value);
                        e.target.value = "";
                      }}
                      defaultValue=""
                    >
                      <option value="" disabled>
                        Try an example
                      </option>
                      {examples.map(([name], i) => (
                        <option key={i} value={i}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                {exampleNotice()}
                <div className={text ? "writing filled" : "writing"}>
                  <textarea
                    id="offer"
                    name="text"
                    ref={field}
                    rows="1"
                    aria-invalid={error?.where === "text" || textCount > 20000}
                    aria-describedby={
                      error?.where === "text" ? "text-error" : undefined
                    }
                    placeholder="Paste a job ad or a message from a recruiter…"
                    value={text}
                    onChange={(e) => {
                      setText(e.target.value);
                      edited();
                    }}
                  />
                  <div className="count mobileOnly">{countLabel} / 20,000</div>
                </div>
                {issue("text")}
                {textCount > 20000 && error?.where !== "text" && (
                  <Notice>
                    Shorten the message to 20,000 characters before checking.
                  </Notice>
                )}
                <div className="extras">
                  <div className="extra">
                    <Attachment
                      file={file}
                      choose={(f) => {
                        edited();
                        choose(f);
                      }}
                      input={upload}
                      busy={busy}
                      invalid={error?.where === "image"}
                    />
                    {issue("image")}
                    {rejected && (
                      <Action onClick={() => choose(null)}>
                        Continue without a screenshot
                      </Action>
                    )}
                  </div>
                  <div className="extra">
                    <label className="url" htmlFor="link">
                      <span>
                        <span>Application or company URL</span>
                        <span className="linkField">
                          <Icon name="link" size={19} />
                          <input
                            id="link"
                            ref={link}
                            aria-invalid={
                              error?.where === "url" || urlCount > 2048
                            }
                            aria-describedby={
                              error?.where === "url" ? "url-error" : undefined
                            }
                            type="text"
                            name="url"
                            inputMode="url"
                            placeholder="example.com/careers"
                            autoCapitalize="none"
                            spellCheck="false"
                            value={url}
                            onChange={(e) => {
                              edited();
                              setUrl(e.target.value);
                            }}
                          />
                        </span>
                      </span>
                    </label>
                    {issue("url")}
                    {urlCount > 2048 && error?.where !== "url" && (
                      <Notice>
                        Shorten the link to 2,048 characters before checking.
                      </Notice>
                    )}
                  </div>
                </div>
                {config &&
                  (config.boards ||
                    config.registration ||
                    config.legal_entities) && (
                    <small className="provider">
                      External lookups enabled for{" "}
                      {[
                        config.boards && "registered job boards",
                        config.registration && "domain registration",
                        config.legal_entities && "company records",
                      ]
                        .filter(Boolean)
                        .join(" and ")}
                      .
                    </small>
                  )}
                <div className="controls">
                  <details className="options" ref={options}>
                    <summary>
                      <Icon name="sliders" size={19} />
                      Analysis settings
                      {(save || model !== "default") && (
                        <span className="changed" aria-label="Custom options" />
                      )}
                      <Icon name="down" size={14} />
                    </summary>
                    <div className="settings">
                      <label className="opt">
                        <span>Text model</span>
                        <select
                          aria-label="Text classifier"
                          value={model}
                          onChange={(e) => setModel(e.target.value)}
                        >
                          {Object.entries(models).map(([value, name]) => (
                            <option key={value} value={value}>
                              {value === "default" &&
                              models[config?.default_model]
                                ? "Default · " + models[config.default_model]
                                : name}
                            </option>
                          ))}
                        </select>
                      </label>
                      {(model === "distilbert" ||
                        (model === "default" &&
                          config?.default_model === "distilbert")) && (
                        <small>
                          Open Score breakdown to see whether the trained model
                          or fallback points were used.
                        </small>
                      )}
                      {config?.live_option && (
                        <>
                          <Toggle checked={live} change={setLive}>
                            Check public records online
                          </Toggle>
                          <small>
                            Send the application domain, matched company CIN,
                            job board and listing ID to their public
                            directories. The message and image stay local.
                          </small>
                        </>
                      )}
                      <Toggle
                        checked={save}
                        change={(on) => {
                          setSave(on);
                          setShare(false);
                        }}
                      >
                        Save and compare with my history for 30 days
                      </Toggle>
                      {save && config?.review && (
                        <Toggle checked={share} change={setShare}>
                          Share summary and redacted evidence with local
                          reviewers
                        </Toggle>
                      )}
                    </div>
                  </details>
                  <div className="buttons">
                    {filled && (
                      <button type="button" className="clear" onClick={clear}>
                        Clear
                      </button>
                    )}
                    {shortcut && (
                      <kbd className="shortcut" aria-hidden="true">
                        {shortcut}
                      </kbd>
                    )}
                    <button
                      title={"Check offer (" + shortcut + ")"}
                      className="primary"
                      type="submit"
                      aria-keyshortcuts="Meta+Enter Control+Enter"
                    >
                      {busy ? (
                        <>
                          <span className="spinner" />
                          Checking…
                        </>
                      ) : (
                        <>
                          Check offer
                          <Icon name="arrow" size={19} />
                        </>
                      )}
                    </button>
                  </div>
                </div>
                {issue("form")}
                <span role="status" className="sr">
                  {busy ? "Checking your offer" : ""}
                </span>
              </fieldset>
            </form>
            <p className="privacy">
              <Icon name="lock" size={15} />
              {share
                ? "Reviewers can see warnings, scores, anonymized fields and check results. Your message, screenshots and fingerprints stay private."
                : save
                  ? "Saves a summary and private fingerprints to compare repeated ads, screenshots and contacts on this device."
                  : "Messages and screenshots aren’t saved."}
            </p>
            <p className="mobileOnly tipText">
              Hide Aadhaar numbers, bank details and OTPs before sharing.
            </p>
          </div>
          <aside className="exampleRail desktopOnly" aria-label="Sample offers">
            <h2>Try an example</h2>
            <p>Load a sample to see how the check works.</p>
            <div className="samples">
              {examples.map(([name], i) => (
                <button
                  type="button"
                  key={name}
                  onClick={() => example(i)}
                  disabled={busy}
                  aria-label={name}
                  aria-pressed={name === exampleName}
                >
                  <span className="sampleIcon">
                    <Icon name={["rupee", "link", "building"][i]} size={21} />
                  </span>
                  <span>
                    <strong>{name}</strong>
                    <small>
                      {
                        [
                          "₹500 registration fee",
                          "Unrelated company website",
                          "Recorded opening in Pune",
                        ][i]
                      }
                    </small>
                  </span>
                  <Icon name="right" size={16} />
                </button>
              ))}
            </div>
            <div className="tip">
              <Icon name="shield" size={21} />
              <div>
                <h3>Protect your details</h3>
                <p>
                  Hide Aadhaar numbers, bank details and OTPs before uploading a
                  screenshot or pasting a message.
                </p>
              </div>
            </div>
          </aside>
        </div>
      </div>
      {result && (
        <section
          ref={report}
          className="assessment"
          tabIndex={-1}
          aria-label="Assessment"
        >
          <div className="row reportNav">
            <button
              onClick={() => {
                setResult(null);
                top();
                focusForm();
              }}
            >
              <Icon name="back" />
              Edit offer
            </button>
            <button onClick={clear}>
              <Icon name="plus" />
              New check
            </button>
          </div>
          {exampleNotice()}
          <DeferredView name="assessment">
            <Assessment result={result} text={text} url={url} />
          </DeferredView>
        </section>
      )}
    </>
  );
}
