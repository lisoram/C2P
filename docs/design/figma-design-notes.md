# Design notes (from Figma)

Source: Figma file "C2P-Design", key `BXo2GVkChoEwOEaf5SJCPa`
(https://www.figma.com/design/BXo2GVkChoEwOEaf5SJCPa/C2P-Design).
Everything here was read from that file. Values marked *(frame X)* were
measured on that frame only. Check the other frames before relying on them.

The design uses the brand name **Rocetri**; the app is currently called **C2P**.
Which name to use is an open decision.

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
  (the design's dissolve). Nothing animates for people who ask for reduced motion.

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
  the title row, so it never covers "Approve plan". On windows 1536 px or wider, the page
  moves left to make room for it.
- The signed-in header and left icon rail are a later step. Until then the old light top
  bar stays above the dark page.
