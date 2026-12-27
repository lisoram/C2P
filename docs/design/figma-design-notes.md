# Design notes (from Figma)

Source: Figma file "C2P-Design", key `BXo2GVkChoEwOEaf5SJCPa`
(https://www.figma.com/design/BXo2GVkChoEwOEaf5SJCPa/C2P-Design).
Everything here was read from that file. Values marked *(frame X)* were
measured on that frame only. Check the other frames before relying on them.

The design uses the brand name **Rocetri**. Decided: the app shows **Rocetri** to users;
the code, repository and docs keep the name C2P.

## Colours

Figma variables (names as in the file):

| Variable | Value | Used for |
|---|---|---|
| `--bg-dark` | `#0f0e15` | page background, input boxes |
| `--surface-dark` | `#1a1921` | cards, header, panels |
| `--border-dark` | `#2b2a35` | card, input, table-row and header borders |
| `--text-light` | `#f2f0f7` | main text, text on red buttons |
| `--text-muted` | `#9a98a8` | subtitles, labels, table headers, breadcrumbs, placeholders |
| `--accent-red` | `#dc2626` | primary buttons ("Approve plan", "Log in"), logo red, the accent squares |
| `--accent-red-light` | `#ff6b63` | links ("Sign up"), "Waiting" status, warning box border, "You stay in control" |
| `--button-black` | `#111111` | landing-page "Get started" button |
| `--nav-text` | `#14131a` | dark text on the light landing hero |
| `--hero-top` | `#ee9a92` | landing hero gradient, top |
| `--hero-middle` | `#f6dedf` | landing hero gradient, at 26% |
| `--hero-bottom` | `#f4e2e8` | landing hero gradient, bottom |

Other values in the design without a variable:

- Active rail item: background `#342227`, border `#733a41`.
- Landing product-preview card shadow: `0 30px 45px #ff6b638c`.

The signed-in app is dark throughout. Only the landing hero is light.

## Fonts

- **Space Grotesk Bold**: logo, page titles, card and form headings.
- **Inter**: everything else (Regular, Medium, Semi Bold).

| Role | Font | Size | Weight | Where measured |
|---|---|---|---|---|
| Logo word | Space Grotesk | 22 | Bold | *(Process plan)* |
| Page title | Space Grotesk | 30 | Bold | *(Process plan)* |
| Form card title ("Welcome back") | Space Grotesk | 28 | Bold | *(Log in)* |
| Landing headline | Space Grotesk | 76, line-height 1.02, tracking −3% | Bold | *(Home)* |
| Landing intro paragraph | Inter | 19, line-height 1.55 | Regular | *(Home)* |
| Landing eyebrow | Inter | 14 | Semi Bold | *(Home)* |
| Subtitle under page title | Inter | 14 | Regular, muted | *(Process plan)* |
| Breadcrumbs | Inter | 13 | Regular, muted | *(Process plan)* |
| Button label | Inter | 14 | Semi Bold | *(Process plan, Log in)* |
| Landing "Get started" label | Inter | 16 | Semi Bold | *(Home)* |
| Card heading (setup name) | Inter | 15 | Semi Bold | *(Process plan)* |
| Table header | Inter | 11 | Semi Bold, muted | *(Process plan)* |
| Table row | Inter | 13 | Regular | *(Process plan)* |
| Status text ("Ready", "Waiting") | Inter | 13 | Semi Bold | *(Process plan)* |
| Input label | Inter | 13 | Medium, muted | *(Log in)* |
| Input text / placeholder | Inter | 14 | Regular | *(Log in)* |
| Small link line ("New to Rocetri? Sign up") | Inter | 13 | Regular | *(Log in)* |

Line height is "normal" unless given above.

## Spacing, sizes and corners (px)

App shell *(Process plan)*:

- Frames are 1440 wide.
- Header: padding 32 horizontal, 10 vertical; gap 24; bottom border `--border-dark`.
- Left icon rail: 68 wide. Icon buttons 44 × 44, radius 8, gap 6.
  Profile button at the bottom of the rail: 44 × 44, radius 10.
- Content area: padding 32 horizontal, 28 vertical; gap 20 between blocks.
- Title block (title + subtitle): gap 6.

Buttons:

- Action button (red primary / secondary): padding 20 × 12, radius 8.
- Landing "Get started": padding left 28, right 22, vertical 17; radius 8;
  gap 22 to a 10 × 10 red square.

Cards and tables *(Process plan)*:

- Card: radius 12, 1 px border `--border-dark`, background `--surface-dark`.
- Card heading: padding 16 × 12.
- Table header row: padding 16 × 8.
- Table rows: padding 16 × 11, gap 8 between columns, 1 px row borders.
- Process-plan step table columns: Step 60, Operation flexible, Feature 190,
  Tool 280, Status 130.
- Warning box ("Check before approving"): radius 10, 1 px border
  `--accent-red-light`, padding 16 × 12.

Forms *(Log in)*:

- Form card: 424 wide, padding 32, gap 18, radius 16, background
  `--surface-dark`, border `--border-dark`.
- Input field: label above with gap 6; box padding 14 × 13, radius 8,
  background `--bg-dark`, border `--border-dark`.
- Submit button full width.

Landing *(Home)*:

- Hero: padding top 129, bottom 72, sides 24; gap 44.
- Headline block gap 22. Intro paragraph 640 wide.
- Product preview card: 940 wide, padding 18, gap 14, radius 18,
  background `--bg-dark`. Inner cards radius 12; rows padding 14 vertical.

## Components in the file

Section "Components" (node `2:36`): Logo, Button/Nav, Button/Primary,
Nav link, Step card, Button/Action (Primary, Secondary), Input field,
App header (`5:63`), Step bar (`5:149`), Workflow icons (Upload, Verify,
Part model, Shop setup, Process plan, Report), Step disclosure,
Symbol/Gear (`33:1078`), Empty state (`57:1235`), Landing navigation
(`90:1009`), App sidebar (`90:1224`), Profile controls.

Notes written on the components in Figma:

- App header: the signed-in header sits on the dark surface; the profile
  button lives in the rail.
- Gear symbol: use the small version below about 64 px, the full version above.
- Profile icon button: opens Profile from the rail.

Behaviour shown in the prototype:

- Buttons change to a hover variant (smart animate, 0.2 s, ease out).
- Page changes dissolve (0.25 s, ease out).
- Clicking the icon rail opens a wider "Workflow" sidebar with the step
  list; clicking the workspace or header closes it.

## Screens

All on "Page 1". "Page 2" is empty.

| Screen | Node |
|---|---|
| Home · dark | `2:37` |
| Home · dark (entrance) | `2:109` |
| Log in | `5:150` |
| Sign up | `5:172` |
| Projects | `5:198` |
| New project | `5:230` |
| Project · drawings | `5:255` |
| Project · empty | `48:1285` |
| Upload | `5:321` |
| Verify | `5:357` |
| Part model | `5:496` |
| Shop setup | `5:572` |
| Process plan | `5:670` |
| Report history | `5:757` |
| Profile | `5:817` |

## How the app uses these

Code: `frontend/tailwind.config.js` (colours, fonts, transitions),
`frontend/app/globals.css` (font files), `frontend/components/ui/` (buttons, inputs,
cards, dialogs, message boxes, icons).

Page size: the whole site is drawn at 90% (`--ui-scale: 0.9` in `globals.css`, applied as
`html { zoom: var(--ui-scale) }`), so at 100% browser zoom it looks as it did at 90%. The
user can still zoom the browser. Window widths in these notes are real window widths at
100% browser zoom. Every other px or rem size (the Figma sizes, columns, panels, the
1440 px frame, the 440 px chat, the 68 px icon bar) is a size in the page and is written as
in Figma, unchanged; only window widths (breakpoints, `innerWidth`) are real-window values.
For new pages:

- Heights: use `var(--full-h)` (the full window height in the zoomed page), never `100vh`
  or `h-screen`, which come out 10% short. A part of it: `calc(var(--full-h)*0.7)`.
  Widths: `calc(45vw/var(--ui-scale))` instead of `45vw` (no spaces in a Tailwind class).
- Breakpoints look at the real window: the `screens` in `tailwind.config.js` are 90% of
  Tailwind's defaults (sm 576, md 691, lg 922, xl 1152, 2xl 1382), and `min-[…px]` and
  `window.innerWidth` checks use 90% numbers too (`min-[1710px]`, `innerWidth < 1152`).
- Mouse positions (`clientX`/`clientY`), `getBoundingClientRect`, `window.innerWidth` and
  `window.innerHeight` are in window pixels; style values, `clientWidth` and `offsetTop`
  are in the page's. From window pixels to a page value, divide by
  `element.currentCSSZoom || 1` (as in `DrawingPanel.tsx` and the process plan's chat top);
  the other way (a page value to window pixels, e.g. to compare with a `clientX`), multiply
  by it. `|| 1` covers browsers without `currentCSSZoom`.
- To change the size, change `--ui-scale` and, by the same factor, the screens and the
  `min-[…px]` / `innerWidth` numbers.

Tailwind colour names:

| Tailwind | Figma variable |
|---|---|
| `canvas` | `--bg-dark` |
| `surface` | `--surface-dark` |
| `line` | `--border-dark` |
| `ink` | `--text-light` |
| `muted` | `--text-muted` |
| `accent`, `accent-light` | `--accent-red`, `--accent-red-light` |
| `button-black`, `nav-ink`, `hero-*`, `rail-*` | as named |

Fonts: `font-sans` is Inter, `font-display` is Space Grotesk Bold. Both are stored in
`frontend/app/fonts/` (latin and latin-ext, from Google Fonts, SIL Open Font
License; licence files beside them), so a build needs no network.

Buttons (from the Figma variants):

- Primary: red; on hover light red with dark text.
- Secondary: surface with a border; on hover the border turns red.
- Hover changes take 0.2 s, ease out. Pages and panels fade in over 0.25 s, ease out
  (the design's dissolve). Nothing moves for people who ask for reduced motion: animations and
  sliding are turned off (`motion-reduce:`), and code that scrolls asks `lib/motion.ts`.
- A page change fades the new page in; the old one is not faded out. Between Log in and Sign
  up only the form fades, as the brand panel is the same on both.

### Not in the design (our choices)

States, chosen to look clearly different from the brand red, and always shown with an
icon and a word, never by colour alone:

| State | Colour | Icon and word |
|---|---|---|
| Warning, needs review | `caution` amber `#fbbf24` | triangle, "Warning" / "Needs review" |
| Note | `info` sky `#7dd3fc` | circle "i", "Note" |
| Done | `ok` green `#6ee7b7` | circle with tick |
| Error | `error` `#fca5a5` | octagon "×", "Error" |

Process plan page:

- The step status follows the design: "Ready" in white, "Waiting" in light red.
  "Needs review" is amber with an icon.
- A step with something to check has an amber bar and "⚠ N to check" under its number.
  On an approved plan those items were acknowledged at approval: the step shows a grey
  "✓ N checked" and no bar (the bar stays only if its status is still "Needs review").
- The design's "Check before approving" box is the "Needs review" list. It sits below the
  steps as in the design, but amber instead of light red. A one-line amber summary at the
  top gives the count and jumps to the list.
- Extra columns not in the design: "Tolerance to check" and "Notes". To make room for them
  on a laptop, the design's column widths are a little narrower (Step 84, Operation 170,
  Feature 170, Tool 240, Status 124). Below the minimum width the card scrolls sideways
  instead of squeezing the text.
- The design's "Edit steps" button turns on the edit controls of each step (move, move to
  another setup, change tool, delete).
- Chat panel (not in the design): it keeps its layout, in the new colours. It starts below
  the title row, and never above the app header, so it never covers "Approve plan", the
  header or the icon bar. On windows 1512 px or wider, the page moves left to make room for
  it; on narrower windows it lies over the right part of the table.

## App frame: floating top bar and side bar

Code: `frontend/components/shell/AppShell.tsx` (in `app/layout.tsx`), `UserMenu.tsx`,
`steps.ts`. Icons: `frontend/public/rocetri/`. Design: Figma file `w3E3jIbSWecKSGeNuvM0Rw`,
page "Floating bars v3 (plain)", frame "Plain grey" and component "Step bar · Collapsible"
(`14:159`). Tokens: `bar` (#24252c), `bar-line` (#383944), `bar-tile` (#2d2e36),
`bar-soft` (#c2c2cf), `bar-avatar` (#15151b), `shadow-bar` (0 8px 24px -4px rgba(0,0,0,.5)).

- **Top bar:** 56 px, fully rounded, 16 px from the top, sticky. Its edges line up with the
  page content (`max-w-[1440px]`, `px-8`, after the 68 px left column). Logo + "Rocetri" +
  breadcrumb (truncates); right: the user's name and a 42 px round profile button with the
  first letter (one link to `/profile`, red border there; the profile icon while the user is
  unknown or the server unreachable). `#app-header` is its 72 px sticky wrapper
  (`--app-header-h`), which lets clicks through beside the bar; a fade in the page colour
  behind it ends at 84 px.
- **Side bar:** fixed, 23 px from the left, centred in the window but at least 12 px below
  the top bar. 64 × 522 collapsed, 192 × 522 expanded, radius 32 (the design's 459 plus one
  row). Projects (our addition, `projects.svg`, never locked) is always the first row, with a
  1 px `bar-line` divider under it, 9 px from both rows. Then the six 44 px step rows (radius
  14, 20 px icons; Shop setup's spanner-and-screwdriver at 23 px; 18 px apart); the current step is a solid accent tile, others `bar-tile` on
  hover. The arrow button at the bottom widens it (0.2 s ease-in-out, names fade; none with
  reduced motion); expanded it lies over the page. The arrow, a click outside, Escape or a new
  page closes it. One list for both widths. Short windows: the gaps shrink, then the list
  scrolls; the arrow stays visible. The 68 px column stays empty, so the page never moves.
- **Locked steps** (step lock, `stepRules.ts`): shown only by colour, the icon and name at 35%
  (no padlock), no hover background and a normal cursor; not a link, `aria-disabled`, still
  focusable, the reason in the tooltip and for screen readers. The same while the facts load.
  A step that opens fades to full white in 0.2 s (`animate-unlock`), without a reload.
  With no drawing chosen, inside a project that has no drawings, only Upload and Shop setup
  are open ("Upload a drawing to this project first."); with no project, the list pages open. A locked page shows a lock screen: the reason and
  one button to the first missing step.
- **Assistant button** (Verify, Part model, Process plan; `components/assistant/AssistantButton.tsx`):
  a 60 px `accent` circle (hover like the primary buttons) with the robotic arm
  (`robot-arm.svg`, 36 px), and an "Assistant" pill 6 px under it (11 px medium, `bar` fill,
  `bar-line` border), one button. The pill is 14 px from the bottom, the right edge 24 px from
  the side; hidden while the panel is open. These pages have 128 px bottom padding so it never
  covers the last row.
- Removed with the old design: the WORKFLOW heading, step descriptions, Return arrows, the
  hidden "Show step names" button and the System status link (the page stays at `/status`).
- The landing page, Log in and Sign up have no bars. Projects and New project (`/projects`,
  `/projects/new`) have no side bar and no 68 px column, so the page and the top bar are
  centred; inside a project (`/projects/{id}`) the side bar shows.
- **"Are you sure?"** questions use our own dialog (`components/ui/ConfirmDialog.tsx`,
  `askConfirm`), never the browser's confirm box: `bar` card, title (the question), a short
  explanation, Cancel (focused first) and a red button named after the action. Escape or a
  click outside cancels.
- Verify and Part model show the file name, not the drawing's long id. Generating a part
  model shows "Processing" with three pulsing dots (`animate-dot`; the seconds in its tooltip).
- **Log out** (Profile) ends on the landing page with a full load; a 401 from another request
  meanwhile does not send the user to Log in.

## Next step buttons

Design: Figma file https://www.figma.com/design/w3E3jIbSWecKSGeNuvM0Rw, page "Next step
buttons" (screens 1 to 6 and 2c; the component "Button / Next step" is on page "Parts").
Code: `frontend/components/ui/NextStep.tsx`; the step names and links come from
`components/shell/steps.ts` ("Go to " + the step's name), never typed on a page.

Rules: after a step is done, a link to the next step sits at the far right of the page's title
row. It is the only red button there, with the label and an arrow (`ArrowRightIcon`). Until the
step is done, the page's own main button keeps that place. It is a normal link: nothing opens by
itself, and no page jumps on after a step.

| Page | Shown when | Button | Other changes |
|---|---|---|---|
| Upload | the drawing on screen has been read (`extracted` or `verified`) | Go to verify | "Upload and read" turns secondary; the old "Verify the extraction →" is gone |
| Verify | the verification is confirmed, not while editing it again or viewing an older version | Go to part model | |
| Part model | the latest version is confirmed, not while a new one is being generated | Go to shop setup | "Generate new version" turns secondary; the status box's "Process plan →" is gone |
| Shop setup, opened from a drawing (`?drawing=`) | always | Go to process plan | was "Plan the process"; plain `/shop` has none |
| Process plan | the version on screen is approved | Go to report | "Download process sheet (PDF)" turns secondary; approving stays on the page with its message |
| Report | at least one version is approved | Back to <project name> (secondary: the work is finished) | |
| Verified drawings list | a confirmed drawing's row | Go to part model (red outline, small) | "Open" is a quiet grey link beside it |

- Variants: `primary` (red, `ui.primary`), `secondary` (`ui.secondary`), `row`
  (`ui.outline`: red 1 px border, 13 px, 36 px high; hover red). `ui.quiet` is the grey
  "Open".
- Narrow windows and the assistant open: the title block keeps at least 320 px (`basis-80`)
  and the buttons are in a block that wraps to its own line, at the right (`ml-auto
  justify-end`), no wider than the row. A long label (a project name) is cut with "…"; the full
  text stays the link's name and is its tooltip when longer than 40 characters. Below 1152 px
  the assistant lies over the page (as before), title row included.
- Screen readers and keyboard: when the user's own action finishes the step (Upload read,
  Confirm, Discard on Verify, Confirm part model, Approve), the user is told once. If focus was
  lost (the focused button or the approve dialog went away), it moves to the link, which is
  read out; otherwise a polite status line says "Next step ready: …". That status line is in
  the page (empty) before the button appears, so screen readers notice the change: those pages
  render NextStep all the time and show the link only once the step is done (`shown`). A button
  that is there when the page opens takes no focus and says nothing. Only those pages have the
  status line (not the list rows).
- Not used from the design: the faded "Not yet" state (the button is not shown before the step
  is done).

## Other pages: what matches the design and what differs

Shared parts for these pages are in `frontend/components/ui/design.ts` (tables, chips,
heading actions) and `globals.css` (`.dark-page`: dark form controls, scrollbars and
borders inside a dark page).

### Shop setup (`5:572`)

Matches: title row with the red "Go to process plan" button (the design's "Plan the process",
renamed by the next-step buttons), the five totals as cards
(Space Grotesk 22 numbers), the two steps as tabs (the chosen one red), the Tools and
Machines tables as cards (15 px heading, 11 px header row, 13 px rows), "+ Add tools from
the catalogue" in the Tools heading, "0" free in light red.

Differences:

- Subtitle: the design says "Check what is free today. Your last selection is already
  filled in."; the app has no saved selection, so it keeps the shop name and "Availability
  last updated …".
- "Go to process plan" shows only when the page is opened from a drawing (it opens that
  drawing's process plan); without a drawing there is nothing to plan.
- The design shows read-only numbers. The app keeps its controls in the same style: owned
  number boxes and Remove, the free −/+ buttons with the reason and "all free", search and
  category filters, the save bar (Discard, Mark everything free, Save changes), the starter
  kit button, the warnings box, the catalogue, the tool detail panel and the "machine isn't
  in the list" form.
- Extra columns: "Why not free" on step 2; tool codes under the names. Category names are
  the catalogue's own (for example "boring").
- Partly free counts are amber (not in the design); a changed, unsaved row is blue with the
  words "changed, not saved".
- The Machines heading has no "+ Add a machine" link: the add row is at the bottom of the
  card, with the custom machine form under it.
- The "Editing as …" name chip (needed to record who changed what) sits in the title row.
- The lists are read again when you come back to the tab. A box you are typing in keeps its
  text, and leaving the tab does not save a half-typed number. The data and the two cards
  are shared with Profile (`components/shop/useShop.ts`, `ToolCollection.tsx`).

### Profile (`5:817`, `/profile`)

Matches: title and subtitle, the "Personal details" card (Name, Email, Company or workshop,
"Save details"), "Tool collection" with its subtitle, the Tools and Machines cards, and the
empty state ("No tools or machines yet", "Add from the catalogue").

Differences:

- Opened from the header, not the icon bar. **Log out** is in the title row.
- A "Current password" box appears when the email is changed.
- The Tools and Machines cards are Shop setup's own, so they differ from this frame as that
  page does (see "Shop setup"): editable owned counts, "3 of 4 free", Remove, search, the
  starter kit button, and the machine add row at the bottom. What is free is changed in
  Shop setup.

### Part model (`5:496`)

Matches: title "Part model" with the subtitle "The features to be machined, and the stock
they are cut from. Draft version N.", "Regenerate" (secondary) and "Confirm part model"
(red) in the title row, the Features table as a card with "+ Add feature" in its heading
and the design's columns (Feature, Params, Tolerances: drawing text, Surface finish,
Location, Confidence, Edit), the Stock card.

Differences:

- Layout: the design has the features table full width with the Stock card under it. The
  app keeps Material, Bounding box, Stock and Generation notes in a column on the right on
  wide windows (1152 px and up), and under the table on narrower ones.
- When something blocks confirming, the button reads "Confirm (N problems)" and is a
  secondary button (it still opens the list of problems); "Confirm part model" is red only
  when nothing blocks it. A confirmed model shows "Generate new version" (secondary) and the
  red next-step button "Go to shop setup" (see "Next step buttons"); the status box no longer
  has a "Process plan →" link.
- The design's stock card shows one large line ("Round bar Ø46 × 16, C45") and two buttons;
  the app's stock card keeps its fields (suggest, allowance, choose from catalogue, enter
  by hand).
- Extra, in the same style: a status card (version, source, revision, what blocks
  confirming), the inch-drawing warning, low-confidence rows (red bar), problems and
  warnings under each feature (icon and word: "Blocks confirming:", "Warning:"), feature
  ids and type codes, "Built from N verified facts", the edit row, the add-feature form,
  rejected features, unassigned facts and generation notes.
- Confidence is a small badge ("⚠ low" in red, "medium" in amber, "high" in green) instead
  of plain text, so low confidence stands out.

### Verify (`5:357`)

Matches: title "Verify drawing" with "Check what was read from the drawing, fix mistakes,
then confirm.", "Confirm drawing" in the title row, the "Must fix" box, section chips with
counts, one card per section (15 px heading, "+ Add", 11 px header row, 13 px rows, "Edit"
and "Delete" in semibold), the Assistant card on the right (your messages in a grey
bubble, proposed changes in a bordered box with red "Accept" and grey "Reject", the
"Describe a correction…" box with "Send").

Differences:

- "Confirm drawing" is red when it can be used and faded when it can't (the design shows
  only the faded state). Confirmed drawings show "✎ Edit verified data" and the red next-step
  button "Go to part model" (not while editing again or viewing an older version); while editing
  verified data there is also "Discard changes".
- The "Must fix" box is in the error colour (light pink) with an icon and the words
  "Must fix:", not the design's brand light red with a square, so it does not look like
  the brand or a button.
- Section chips that hold problems get an icon and a coloured border (red ⊗ if something
  blocks confirming, amber ⚠ otherwise); the design marks the chosen chip in red. Chips are
  links that jump to the section.
- Columns are the extractor's own fields (for example "key", "raw text", "source"), so
  they differ from the design's example columns (ID, Type, Value, Unit, On the drawing).
- Extra, in the same style: file name, id and status under the title; a status card
  (version, revision, what blocks confirming); the "Worth checking" and "References to
  check" boxes; flags and messages under rows; rows the assistant's proposal touches in
  blue; the row editor; "Verified versions"; "Extractor's own check".

### Upload (`5:321`)

Matches: title and subtitle, the dashed red drop zone (surface, radius 16) with "Drop your
drawing here", the formats line and "Choose a file", then "Upload and read" (red) with
"Reading usually takes under a minute."

Differences:

- The formats line is built from the server's list, so it reads "JPEG, JPG, PNG, PDF, DXF,
  DWG, DWT, STEP or STP. Up to 25 MB." (the design leaves out JPEG and STP).
- A dropped file is accepted (the design says "Drop"); the zone turns darker red while a
  file is held over it. The chosen file's name and size show under the button.
- Extra, in the same style: the upload's status card (reading, failed, read). Once the
  drawing is read, the title row shows the red "Go to verify" and "Upload and read" turns
  secondary (see "Next step buttons"); the card's old "Verify the extraction →" is gone.
- The drop zone has less padding than the design (48 px instead of 64 px on laptops) so
  the button stays on the first screen.


### Log in (`5:150`) and Sign up (`5:172`, `/login`, `/signup`)

Built as designed, with the design's text. Added or different:

- The logo on the light half uses the design's light-background symbol
  (`public/rocetri/rocetri-symbol-light.svg`).
- Below the large breakpoint the two halves stack (the design is desktop only).
- States the design doesn't have: an error under each field, a message box above the button
  (wrong email or password, too many tries, no backend) and a loading button.
- No app header or icon bar. On every other page the header shows the user's name and
  **Profile**; **Log out** is on the Profile page.

### Drawing panel (Verify and Part model, not in these frames)

"Show drawing" in the title row opens the uploaded file beside the data, to compare them.
Code: `frontend/components/drawing/DrawingPanel.tsx` (one component for both pages),
`frontend/lib/api/preview.ts`; backend `app/api/v1/preview.py`, `app/services/preview.py`.

- Zoom (buttons, mouse wheel, `+` `-`), Fit (`0`), drag or arrow keys to move, and for a PDF
  with several pages `‹` `›` or Page Up / Page Down. Escape closes it and returns to the
  button.
- From 1152 px wide it is a 520 px column that stays on screen; narrower, it sits above the
  data. With the assistant open too, the drawing takes the tables' place below 1710 px (only a
  very wide window has room for all three); "Show drawing" below 1152 px folds the assistant
  away (its chat is kept). On Part model, Material, Bounding box, Stock and notes move under
  the features.
- The tables are narrower then and may scroll sideways; a row's Edit and Delete stay at the
  right edge.
- JPEG and PNG are shown as uploaded: zooming can't add detail to them, or to a scanned PDF.
  A PDF page is drawn by the server, and the part on screen is drawn again, larger, after a
  zoom or move. The PDF itself is never sent to the browser.
- DWG, DXF, DWT and STEP say "There is no preview for … files."
- On Part model the button appears once there is a part model.

#### Pop out (a floating window, like a video call's)

Code: `frontend/components/drawing/DrawingWindow.tsx` (owner, in `AppShell`), `DrawingPanel.tsx`
(the button). Not in the design.

- A 42 px button at the top right of the picture (dark see-through, picture-in-picture icon;
  name and tooltip "Pop out", then "Put back") opens the same panel in its own small window
  (Document Picture-in-Picture) at once: 460 x 380, on top of other tabs and programs, moved by
  its title bar and resized by its edges. Zoom, position, PDF page, keys and the sharp PDF part
  stay as they were. Pressing the button starts no drag. No button when there is nothing to
  show (no preview, still loading, an error).
- In the window, "Bigger" / "Smaller" switches between 460 x 380 and about 980 x 760. Browsers
  limit how big a page may make it (Chrome and Edge: about a quarter of the screen's area, so
  on a 1280 x 720 screen "Bigger" is only a little bigger; if the browser refuses, the button
  keeps saying "Bigger"); any size by hand still works, as far as the browser allows. The
  panel's ✕ is not shown there.
- Put back: the button, Escape, or the window's own X. The drawing goes back to its column and
  the focus to "Pop out".
- Meanwhile the page counts the drawing as closed: the column goes, the tables use the full
  width (beside the assistant if it is open; the assistant stays open), and "Bring drawing
  back" takes the place of "Show / Hide drawing" in the title row, in every state of the page.
  Put back below 1152 px with the assistant open folds the assistant away, like "Show
  drawing". Typed text in forms stays.
- It stays open between Verify and Part model of the same drawing. Another drawing, any other
  page, or a full page load (log out) closes it. One at a time. Brought back while the page
  has no column for it yet (still loading, or no part model), it waits and shows up in the
  column later.
- The window gets the page's styles as text, its fonts and its dark page classes, and the same
  `--ui-scale` (90%) and `var(--full-h)`; mouse positions still divide by `currentCSSZoom`. It
  uses its own ResizeObserver and timers (the page's stop while another tab is in front).
- A browser without Document Picture-in-Picture (checked by the feature, not the name), or one
  that refuses to open it, gets a frame floating over the page instead (z-index 45: above the
  header and the assistant, under dialogs): it starts at 460 x 380 at the bottom right, above
  the assistant's round button, moves by its "DRAWING" bar, resizes from every edge and
  corner, never smaller than 280 x 230 nor outside the window (in a window smaller than that,
  the minimum wins). "Bigger" / "Smaller" are there too (980 x 760, kept inside the window, and
  460 x 380). Sizes in the page's pixels.

## Projects (`5:198`, `5:230`, `5:255`, `48:1285`)

Built from the design, with its text. The empty Projects page uses the design's hidden
"Empty state · Projects". Differences and additions:

- "Rename" (secondary) beside a project's title, opening a small dialog. No delete.
- Status "Failed" (with an icon) and next step "Upload again" for a drawing that could not
  be read; next step "Process plan" for a verified drawing with a confirmed part model and no
  approved plan. "Wait" is not a link.
- "Planned" means the drawing has an approved plan.
- A card's "Updated …" is the latest rename, upload or work on any of its drawings.
- The description is saved but not shown.
- Upload (`/upload?project=`) has a "Back to" link. The "Open a drawing" box is gone: the
  project page lists the drawings.

## Landing page (`2:37`, entrance `2:109`, `/`)

Code: `frontend/components/landing/`. Public, without the app header and icon bar. It asks
the API only who is logged in (no model call); a logged-in user goes on to Projects, after
seeing the page for a moment.

Matches: the design's text, the light hero, "How it works", "About",
the footer, the hover states, and the links that scroll to their section. "Get started" opens
Sign up; "Log in / Sign up" opens Log in.

Differences:

- **Hero order** (differs from the Figma): the animation comes first, then the headline on one line
  (two on a phone), then "Get started". On a phone all three fit the first screen; wider, the
  animation takes most of it and "Get started" may fall just below. The animation's height is what
  the window has left (`HeroAnimation.tsx`). "Computer-Aided Process Planning" and the sentence
  under the headline are gone from the hero, and so is the preview card ("Dimension / Value read",
  "You stay in control").
- **Hero animation** (not in the Figma file): at the top of the page, a gear
  goes from sketch to blueprint, is cut on a gear hobbing machine and runs in an engine, and the
  engine drives a car (30 s, looped). Code: `frontend/components/landing/hero/`; start with `timeline.ts` (when things
  happen), then `player.ts`. Plain WebGL 2 and canvas, no library. Clicking it
  pauses and plays it (also Enter or Space); nothing on screen says so. Reduced motion: a still
  picture until it is clicked. No WebGL 2: the finished blueprint. The canvas colours are in `hero/palette.ts`; the cream of the
  tolerances is not in the design.
- **How it works** (the design has three text cards): five cards, one for each page from Upload to
  Process plan, play by themselves in a loop (37 s; `SECONDS` in `HowItWorks.tsx` is the speed), only
  while on screen. Clicking pauses and plays. Words and card swap sides each time. Code: `frontend/components/landing/steps/`: `HowItWorks.tsx` (order, speed, entrances), `pages/` (one
  file per page), `content.ts` (all words and example data). The pages are small copies made for
  this section, not the app's own components: when a page of the app changes, change its copy.
  The example is the Figma's locknut, because the app can plan it (gears end in manual review).
  Reduced motion: the finished cards stand under each other.
- **The gear is an example**, not a real part: 24 teeth, module 2, C45. Its sizes are in
  `hero/gear.ts`, its tolerances in `hero/blueprint.ts`. A machinist has not
  checked the tolerances yet.
- The top bar stays on screen and is dark over the hero, light over the dark sections. This
  stands in for the design's blend layers ("adaptive surface"), with the app's two logo files.
- Narrower than 1440 px the blocks stack. On a phone the bar has only the logo and
  "Log in / Sign up".
- The animation starts at once; the headline rises in after 0.9 s and the button after 1.4 s. Only
  the hero moves; the sections under it stay where they end up.
- Scrolling uses the browser's own smooth scroll, so its length is not the design's 0.4 s.
- With reduced motion there is no entrance and no smooth scroll.

What the page says that the product does not fully do (the text is the design's, kept as it is):

- "planned around your own tools and machines": the plan uses the shop's tools; it chooses no
  machine and only warns when no owned machine can do an operation.
- "Dimensions, threads, material and notes are read from it": a STEP file gives geometry only,
  normally without notes or material.
- "download the report": only after the plan is approved.

## Pages with no design

These pages have no Figma screen. They use the same dark style, following the design's
list screen "Project · drawings" (`5:255`): title row with the red button on the right,
then a card holding the table. Header row 12 px semibold grey, rows 14 px with the file
name semibold, outlined status pills, and a light red "Next step" link at the end of the
row (`ui.listTh`, `ui.listTd`, `ui.pill`, `ui.nextStep` in `components/ui/design.ts`).
Text, columns and behaviour are the app's own and unchanged.

### Verified drawings (`/verified`)

- Filter chips above the table (red when chosen, like the design's tabs), with counts; the
  search box sits at the right of the chips.
- State pills: verified white (the design's "Verified"), editing amber, problems to fix
  pink, in review light red (the design's "To verify").
- Columns: Drawing (with file type), State, Last verified, Last change, then the links. A
  confirmed drawing has a quiet grey "Open" and the red-outlined next-step button "Go to part
  model →" (the design's "In a table row" state); the others keep "Continue editing →" or
  "Review →".
- The card scrolls sideways when the window is too narrow for the table (it used to cut the
  right-hand columns off).

### Part models (`/part-models`)

- The list is now a table in a card: Drawing (with "verified version N" and "being
  edited" under it), Part model (status badge and version, "not generated" or "could not
  load"), then "Open →".
- The empty state (no verified drawings) is a card with the "Upload one" link and the red
  "Upload a drawing" button.

### Process plans (`/process-plans`)

- Same table: Drawing (with the latest part model's version and status badge), Process
  plan (pill: approved green with who approved it, draft amber; "no plan yet", "…" while
  loading, "could not load"), then "Open →".
- The empty state is a card with the "Confirm one" link and the red "Upload a drawing"
  button.

### System status (`/status`)

- Left-aligned title and subtitle like the other pages (the old page was centred), then
  the overall banner (green all working, pink degraded, amber backend unreachable), the
  four services as rows in one card (name, coloured dot and state), the red "Upload and
  verify a drawing →" button and the fetch time.
- Every load of this page makes the backend send one small request to Gemini (its health
  check). The screenshots for the redesign were taken from a scratch build pointed at a
  fake health answer, so they cost no model calls.
- With this page done, the page body is dark too: no light page is left.

### Report history (`5:757`, `/drawings/[id]/report`)

Matches: title "Reports" and its subtitle, "Plan again" (secondary, leads to Shop setup) in
the title row, one card with a row per report: name, date line, outlined status pill
(approved white, draft grey), "Open" (secondary) and "Download" (red; faded when it
can't be used). Newest first. The design's "Go to process plan" (red) is the next action
when there is no plan yet. "Approve plan" on the process plan page no longer leads here, as
the design's prototype did: the process plan page stays and shows "Go to report" (see "Next
step buttons"). The page still shows "vN approved. The process sheet can be downloaded." when
opened with `?approved=N`, but nothing links there now.

Differences:

- Rows are named "Version N" (with "edited from vM" when it was), followed by the name the
  user gave the version: "Version 3 · Fewer setups". The design's "Report 3" is our version
  number. The app never makes a name up; an unnamed version stays "Version N".
- Names are typed on the process plan page ("Add a name" / "Rename"), not on this page.
- The date line also says who planned it, who approved or discarded it and when, and the
  part model version it was made from.
- Discarded versions are listed too, with a struck-through "Discarded" pill.
- A faded Download has the reason under the row: "Needs approval to download." (draft) or
  "Discarded: it can't be approved or downloaded."
- "Go to process plan" is also in the title row (secondary) when there are versions.
- Once a version is approved, the title row ends with "Back to <project name> →" (secondary),
  leading to the project (the next-step button's "Finish" state).
- "Open" shows that version on the process plan page (`?version=N`); an older one is
  read-only there, as before.
- With no drawing chosen, `/reports` says so and offers "Choose a drawing" (Process plans).

## Needs backend work (for the handover)

- Nothing open for Report history: versions can be named, and the list returns who planned
  and discarded each. No record is kept of the preference a plan was made with.
