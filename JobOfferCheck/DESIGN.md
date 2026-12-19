---
name: Job Offer Check
description: A mobile-first workspace for checking recruiter messages, screenshots and job links in India.
colors:
  page: "#f4f7fb"
  surface: "#ffffff"
  field: "#fbfcff"
  ink: "#14243e"
  muted: "#51637d"
  line: "#dce3ef"
  edge: "#79879c"
  accent: "#124fc2"
  wash: "#e7efff"
  cta: "#1555d4"
  danger: "#ad2734"
  warn: "#8d480b"
  good: "#096a53"
typography:
  display:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif'
    fontSize: "clamp(2rem, 3.4vw, 2.625rem)"
    fontWeight: 700
    letterSpacing: "-0.035em"
    lineHeight: 1.22
  body:
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif'
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  button: "10px"
  field: "11px"
  sheet: "20px"
  compact: "16px"
spacing:
  inline: "8px"
  small: "12px"
  medium: "16px"
  large: "28px"
components:
  button-primary:
    backgroundColor: "{colors.cta}"
    textColor: "{colors.surface}"
    rounded: "{rounded.button}"
    padding: "10px 22px"
  button-secondary:
    backgroundColor: "{colors.wash}"
    textColor: "{colors.accent}"
    rounded: "{rounded.button}"
    padding: "8px 14px"
  message:
    backgroundColor: "{colors.field}"
    textColor: "{colors.ink}"
    rounded: "{rounded.field}"
    padding: "14px 16px"
  sheet:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.sheet}"
    padding: "{spacing.large}"
  navigation:
    textColor: "{colors.muted}"
  status-match:
    textColor: "{colors.good}"
  disclosure:
    textColor: "{colors.ink}"
    padding: "12px 0"
---

# Design System: Job Offer Check

## Overview

**Creative North Star: "The verification desk"**

A job seeker should be able to paste an offer, check it and identify the next safe action on a small phone. Keep the message field prominent. Place sample offers alongside the form when space permits.

Show the most urgent request first. Keep the quoted evidence close to the advice and show which parts of the offer the checker could verify. Use Indian English, rupees for local examples and India Standard Time for saved records.

**Key Characteristics**

- One primary action per form.
- Evidence beside the advice it supports.
- Explicit consent for saving and sharing.

## Colors

The light palette uses cool paper, dark navy type and blue actions. CSS custom properties in `frontend/src/styles.css` map directly to the colour names above. The initial theme follows the device. The header toggle changes the current session.

| Role | Application | Dark override |
| --- | --- | --- |
| page, surface, field | Canvas, raised work area, editable field | #0c1421, #151f30, #111a28 |
| ink, muted | Main text, instructions and metadata | #f0f5ff, #b0bed3 |
| line, edge | Separators, interactive boundaries | #303e54, #76869e |
| accent, wash, cta | Links and focus, selected surface, submit button | #95baff, #20385e, #2460d7 |
| danger, warn, good | Urgent action or mismatch, caution, individual match | #ff9a9f, #ffc185, #65dcbc |

Use white type on primary buttons in both themes. Field edges against their fill measure 3.55:1 in light mode and 4.72:1 in dark mode. Keep text at 4.5:1 or better and interactive boundaries at 3:1 or better. Include an icon and words for every verification state.

## Typography

Use the device sans-serif stack throughout. Headings scale down to 27px on small phones. Section titles use 20px with tight tracking, and subheadings use 16px. Keep editable text at 16px. Supporting text uses 14–15px, with 13px reserved for compact controls and metadata. Use tabular numerals for counters, times and point totals. Keep quoted messages in the same font and preserve line breaks.

## Layout

The desktop frame is 1072px wide with up to 32px side gutters. The checker has a 2.1 to 1 grid. The report uses 1.7 to 1 with a 330px minimum verification column. History and review use a single 780px reading column.

- At 1030px and 900px, reduce gaps and remove redundant icons and shortcuts.
- At 820px, stack reports, cap the workspace at 680px and replace the example list with a native selector.
- At 640px, stack screenshot and URL inputs. Keep accessible names on icon-only navigation and reserve 44px touch targets.
- At 420px and 360px, tighten gutters, headings and controls. Long labels wrap. Check 320 × 568 with the settings closed and the form empty.

## Elevation & Depth

Use a fine border and a shallow shadow on the composer and report sections. The light shadow is `0 4px 14px #14243e08, 0 1px 2px #14243e04`. Dark mode uses `0 4px 14px #0001`. Use a native modal dialog for help. Button colours transition over 140ms. Reduced motion disables transitions and spinner animation while keeping the loading label visible.

## Shapes

Use rounded sheets for a full task or report section. Compact sheets use the smaller radius at 640px and below. Keep controls slightly squarer than their container. The upload target uses a dashed outline until a screenshot is attached. Keyboard focus uses a 3px outline with a 3px offset.

## Components

Shared React components live in `frontend/src/ui.jsx`. Page-specific controls live with their screen.

| Component | Behaviour |
| --- | --- |
| PageTitle, Icon | Pair one page heading with short guidance. Hide decorative SVGs from assistive technology. |
| Action | Defaults to a non-submitting button. Use the primary style for a form submission, tinted buttons for report tools and explicit names for icon controls. |
| Notice | Use an alert for errors and status for success. Place recovery beside the failed input. Offer retry on configuration and history errors. |
| Attachment, Toggle | Keep the native file input and checkbox. Show the file name, size and removal action. A rejected replacement clears the prior file and blocks submission until resolved. |
| Disclosure | Use native details and summary. Mount expensive content on demand. Expand the full assessment for print and restore the on-screen state afterwards. |
| Status, ScoreRows, Steps, Versions | Share wording and hierarchy between the assessment, history and review queue. Keep sources with the corresponding checks. |
| DeferredView | Load history, review and assessment code when needed. Retain access to the checker when a deferred view fails. |
| Guide, Theme | Keep help and appearance available on every screen. Escape dismisses the guide. |

## Do's and Don'ts

### Do:

- **Do** distinguish a recorded listing from a current vacancy. Pair each match with the specific field it covers.
- **Do** protect the original draft when loading examples and leave saving off by default.
- **Do** test both colour modes, keyboard navigation, long messages, rejected files, unavailable checks and print output when changing shared controls.

### Don't:

- **Don't** describe screening points as a probability or guarantee that an offer is genuine.
- **Don't** include original messages or contact details in the redacted JSON export. Explain the full printout includes them.
- **Don't** show review or sharing controls unless the API enables them.

## Shared animated background

A single decorative WebGL1 canvas spans the viewport behind every page. The supplied Plasma fragment source lives in `frontend/src/plasma.frag`. Its 174° hue rotation gives the warm input palette a blue appearance. The canvas ignores input, pauses in hidden tabs, caps pixel density at 2 and renders one still frame under reduced motion. A dark gradient remains when WebGL is unavailable. Keep controls on solid surfaces and exposed headings, captions and navigation legible in white. Printing omits the canvas.

The verdict leads with direct evidence. A calibrated estimate appears only for the pinned grouped model. Label categories in text and keep the study limitation adjacent. Keep historical records, current matches and identity authentication distinct.
