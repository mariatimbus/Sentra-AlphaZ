---
name: SENTRA Command Center
description: Offline-first festival emergency coordination, dressed in the Beach Please night identity.
colors:
  night: "#050505"
  surface: "#0c0d0c"
  surface-2: "#161816"
  surface-3: "#232523"
  edge: "#ffffff17"
  edge-2: "#ffffff24"
  label: "#ffffff"
  label-2: "#ffffffa8"
  label-3: "#ffffff7a"
  acid-green: "#00ff00"
  acid-green-hover: "#56ff50"
  ai-magenta: "#e24cf8"
  warning-gold: "#ffc94d"
  critical-red: "#ff453a"
  unknown-grey: "#8b908b"
  priority-normal: "#e8ece8"
  priority-low: "#8a8f8a"
typography:
  display:
    fontFamily: "Anton, Impact, Arial Narrow, sans-serif"
    fontSize: "34px"
    fontWeight: 400
    lineHeight: 1
    letterSpacing: "0.01em"
  headline:
    fontFamily: "Anton, Impact, Arial Narrow, sans-serif"
    fontSize: "26px"
    fontWeight: 400
    lineHeight: 1
  title:
    fontFamily: "Anton, Impact, Arial Narrow, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1
    letterSpacing: "0.04em"
  body:
    fontFamily: "Montserrat, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.45
  body-sm:
    fontFamily: "Montserrat, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.45
  label:
    fontFamily: "Montserrat, system-ui, sans-serif"
    fontSize: "10.5px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "0.08em"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, monospace"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "tnum"
rounded:
  hairline: "2px"
  check: "4px"
  field: "8px"
  row: "10px"
  card: "12px"
  popover: "14px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "6px"
  md: "8px"
  lg: "12px"
  xl: "18px"
  xxl: "26px"
components:
  button:
    backgroundColor: "{colors.surface-2}"
    textColor: "{colors.label}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "32px"
  button-hover:
    backgroundColor: "{colors.surface-3}"
  button-primary:
    backgroundColor: "{colors.acid-green}"
    textColor: "{colors.night}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "32px"
  button-primary-hover:
    backgroundColor: "{colors.acid-green-hover}"
  button-ack:
    backgroundColor: "{colors.label}"
    textColor: "{colors.night}"
    rounded: "{rounded.pill}"
    height: "28px"
  button-ack-hover:
    backgroundColor: "{colors.acid-green}"
  icon-button:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.label}"
    rounded: "{rounded.pill}"
    size: "34px"
  chip:
    backgroundColor: "transparent"
    textColor: "{colors.label-2}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.pill}"
    padding: "0 11px"
    height: "28px"
  chip-on:
    backgroundColor: "{colors.label}"
    textColor: "{colors.night}"
  input:
    backgroundColor: "{colors.night}"
    textColor: "{colors.label}"
    rounded: "{rounded.field}"
    padding: "8px 10px"
  ticker:
    backgroundColor: "{colors.acid-green}"
    textColor: "{colors.night}"
    height: "34px"
  severity-pill:
    textColor: "{colors.night}"
    rounded: "{rounded.pill}"
    padding: "3px 10px"
  ai-card:
    backgroundColor: "#e24cf80d"
    rounded: "{rounded.card}"
    padding: "12px 14px"
  popover:
    backgroundColor: "{colors.surface-2}"
    rounded: "{rounded.popover}"
    padding: "18px"
    width: "320px"
---

# Design System: SENTRA Command Center

## Overview

**Creative North Star: "The Festival After Dark"**

The command center wears the Beach Please festival's own night identity so staff recognise it as theirs: a near-black, film-grained ground, acid green that reads as "live", and a condensed poster face shouting the few words that matter. It deliberately refuses the generic blue ops dashboard. Everything sits on one dark plane; hierarchy comes from luminance steps, signal color, and the jump between a heavy condensed display face and a quiet geometric UI face.

Density is high and operational: a fixed three-column shell (rail, 3D map, panel) under a top bar and a scrolling green ticker band, with nothing scrolling the page itself on desktop. Color is a signal language, not decoration. Green means live, available, or focused; magenta means the AI is speaking; gold warns; red is critical. Unknown has its own grey and is never painted healthy.

The 3D map is the stage. Zones extrude by crowd load, stage light beams sweep in green and magenta with additive blending, incident beacons pulse, and mesh packets travel the relay lines. HUD chrome floats over it on translucent, blurred surfaces.

**Key Characteristics:**
- Near-black grain ground (#050505 with a 14% overlay noise layer) and three tonal surface steps.
- White hairline edges at 9% and 14% alpha instead of grey borders.
- Four signal colors with fixed meanings; status always paired with a word or shape.
- Anton (stand-in for the site's licensed display face) in uppercase for names, titles and numbers; Montserrat for all UI; JetBrains Mono for timestamps, coordinates and versions.
- Pills everywhere interactive or stateful; rounded rectangles for containers.
- A full-bleed scrolling ticker band that changes color with network health.

## Colors

A night palette: four greys of near-black, translucent white for text and edges, and four saturated signal colors that each carry exactly one meaning.

### Primary
- **Acid Green** (acid-green): live, available, on-site, selected-and-confirmed, and the focus ring. Fills the ticker band, the primary button, checked checkboxes, and the brand mark. Hover brightens to acid-green-hover.

### Secondary
- **AI Magenta** (ai-magenta): reserved for machine output. The AI Commander card (5% fill, 30% border), AI timeline events, the simulation badge and SIM tags, mesh relay lines and half of the stage beams.

### Tertiary
- **Warning Gold** (warning-gold): urgent priority, stale network, moderate crowd load, missing information in AI proposals, "reported/reviewed" status.
- **Critical Red** (critical-red): critical priority, hub lost, high crowd load, escalation, errors. Escalated states invert to solid red with black text.

### Neutral
- **Night** (night): page ground, input fields, top bar, text on every signal fill.
- **Surface / Surface 2 / Surface 3** (surface, surface-2, surface-3): rail and panel, raised rows and buttons, hover and track fills.
- **Edge / Edge 2** (edge, edge-2): structural dividers and control outlines respectively.
- **Label / Label 2 / Label 3** (label, label-2, label-3): primary text, secondary text, tertiary metadata and placeholders.
- **Unknown Grey** (unknown-grey): no-data and offline-unknown states, always with a word ("Unknown", "no data").
- **Priority Normal / Low** (priority-normal, priority-low): the two non-alarm priority dots and pills.

### Named Rules
**The One Meaning Rule.** Each signal color means one thing everywhere, in the DOM and in the 3D scene alike (both read from the same palette). Never use green, magenta, gold or red decoratively.

**The Unknown Is Not Healthy Rule.** Missing data renders in unknown-grey with a word, never in green and never as an empty bar.

**The Black On Signal Rule.** Text on any solid signal fill (ticker, primary button, severity pill, beacon tag, escalated status) is night black, not white.

## Typography

**Display Font:** Anton (with Impact, Arial Narrow)
**Body Font:** Montserrat (with system-ui)
**Label/Mono Font:** JetBrains Mono (with ui-monospace)

**Character:** A condensed poster face lifted from the festival site's lineup posters, paired with a sturdy geometric sans that does all the reading. Mono is reserved for time and machine values so numbers align and read as data.

### Hierarchy
- **Display** (400, 34px, 1): the selected incident's title, uppercase, single line with ellipsis. The brand mark uses the same face at 30px in acid green.
- **Headline** (400, 26px, 1): KPI numbers in the top bar, tabular; the denominator drops to 15px in label-3. Popover titles at 20px.
- **Title** (400, 13-17px, 1, 0.04-0.05em, uppercase): section headings (15px), panel subheadings (14px), zone and beacon tags, severity pills (13px).
- **Body** (500, 13px, 1.45): descriptions and AI reasoning, max 60ch. Secondary body at 12px with 600 weight for buttons, chips and list text.
- **Label** (700, 10.5px, 0.08em, uppercase): simulation badge and small status words; KPI captions at 10.5px regular in label-2.
- **Mono** (400, 11-12px, tabular): every timestamp, clock, crowd percentage, version and AI footer.

### Named Rules
**The Shout Sparingly Rule.** Anton is uppercase and only carries names, titles and numbers. Sentences are always Montserrat.

**The Data Is Mono Rule.** Times, coordinates, percentages and versions use JetBrains Mono with tabular numerals.

## Layout

Desktop is an app shell, not a page: a grid of 248px rail, fluid map, 400px panel, under a 64px top bar and a 34px ticker. The map column splits into the 3D canvas and a 150px horizontal timeline. Rail and panel scroll internally; the body never scrolls. At 1280px the side columns shrink to 210px and 360px and the clock and event subtitle drop out.

Below 1000px the shell stacks into one column: top bar (wrapping), ticker, map at 70vh, incident panel, then the rail. The map legend collapses behind an icon toggle.

Spacing runs on a small set of steps (4, 6, 8, 12, 18, 26px). 18px is the panel and rail gutter; 26px separates rail groups and KPIs; 8px is the default gap between controls. The incident queue is sized to exactly three 54px rows so no row is ever cut in half.

## Elevation & Depth

Mostly flat tonal layering: depth comes from stepping night to surface to surface-2, plus hairline white edges. Floating map HUD controls and the legend use a translucent surface (85% alpha) with an 8px backdrop blur. Only the popover lifts, with an inset-lit bevel and a long, soft, black drop shadow. Real depth lives in the 3D scene: extruded zones, shadows, beams.

### Shadow Vocabulary
- **Bevel lift** (`inset 0 1px 0 #ffffff21, inset 0 -1px 0 #00000080, 0 1px 2px #0000008c, 0 18px 40px -22px #000`): the depth token; used on the report popover, extended with `0 24px 60px -10px #000`.
- **Focus ring** (`0 0 0 2px #000, 0 0 0 4px var(--green)`): the global focus-visible treatment, a black gap then an acid-green ring.

### Named Rules
**The Flat Shell Rule.** Panels, rows and cards are flat. A drop shadow is reserved for things that float above the shell (popovers).

**The Grain Is Always On Rule.** The fixed film-grain overlay (fractal noise at 14%, overlay blend) sits over the whole UI, as on the festival site.

## Shapes

Two families. Anything interactive or stateful is a full pill (999px): buttons, icon buttons, chips, status tags, severity pills, zone and beacon tags, the network badge. Containers are rounded rectangles that grow with their size: 8px fields and small rows, 10px list rows and candidate cards, 12px AI card and legend, 14px popover. Bars and checkboxes keep tight 2px and 4px corners. Dashed edges mark the demo area of the rail and the venue boundary on the map. Map legend glyphs use real shapes (diamond, triangle, dot) so status is never color alone.

## Components

### Buttons
- **Shape:** full pill (999px), 32px tall, 12px horizontal padding, 12px/600 Montserrat with a leading icon.
- **Default:** surface-2 fill, edge-2 outline; hover moves to surface-3 with a label-3 outline; press nudges down 1px. Transitions 0.2s on the house ease.
- **Primary:** acid green fill, black text; hover brightens.
- **Acknowledge:** white fill, black text, 28px; hover turns acid green. Used for alert acknowledgement.
- **Warn / Ghost:** gold text with 40% gold outline; transparent fill.
- **Icon button:** 34px circle, translucent surface with blur, hover outlines and tints acid green.
- **Disabled:** 40% opacity, not-allowed cursor.

### Chips
- **Style:** 28px pill, edge-2 outline, label-2 text, optional leading 8px severity dot.
- **State:** on inverts to white fill with black text.

### Cards / Containers
- **Corner Style:** 10-12px.
- **Background:** surface-2 on surface, or a 5-7% tint of the signal color they carry (AI magenta, assigned green, error red).
- **Shadow Strategy:** none (see Flat Shell Rule).
- **Border:** edge, or the signal color at 30% (AI) or 100% (assigned, error).
- **Internal Padding:** 8-14px.

### Inputs / Fields
- **Style:** night fill, edge-2 outline, 8px radius, 8px 10px padding; labels stacked above at 11.5px/600 in label-2.
- **Focus:** the global black-gap acid-green ring.
- **Checkbox:** 16px, 4px radius, label-3 outline; checked fills acid green with a black tick.
- **Error:** red-tinted container with red border and a red icon.

### Navigation
- **Top bar:** night ground, brand mark in acid green Anton, event name in Anton with a Montserrat subtitle, a pill network badge (green / gold / red per hub state), Anton KPIs, mono clock, primary "Report incident" button.
- **Ticker:** a 34px full-bleed acid green band with uppercase 11.5px/700 items scrolling right to left over 70s. It turns gold when the hub is stale and red when lost. Stops under reduced motion.

### Status and severity pills
Status tags are small uppercase pills outlined in their signal color at 35-40% (gold for reported/reviewed, green for assigned/acknowledged/in progress, solid red for escalated, label-3 for closed). Severity pills are solid signal fills with black Anton text.

### Incident queue row
54px rows with a 10px radius, transparent border at rest, surface-2 on hover or selection, a 35% red outline when alerting, half opacity when closed. Main line 12.5px bold with ellipsis; sub-line carries severity dot and word, status pill and a right-aligned mono time.

### 3D venue map (signature)
Black ground and sea, zones extruded and tinted by crowd load (green / gold / red), stage rigs edged in acid green with alternating green and magenta additive light beams, pulsing incident beacons with Anton beacon tags, magenta mesh relay lines carrying packets, and a dashed label-3 venue boundary. HUD overlays sit in the corners: simulation badge top-left, map controls top-right, legend bottom-left.

## Do's and Don'ts

### Do:
- **Do** take every color from the shared palette (index.css custom properties and theme.ts) so the DOM and the 3D scene agree.
- **Do** pair every status color with a word, number or shape (dot, diamond, triangle).
- **Do** put black text on solid signal fills and white or label-2 text on surfaces.
- **Do** set times, coordinates and percentages in JetBrains Mono with tabular numerals.
- **Do** make interactive and stateful elements full pills, and containers 8-14px rounded rectangles.
- **Do** label simulated data with the magenta simulation badge or SIM tag.
- **Do** respect reduced motion: the ticker stops and animations collapse to instant.

### Don't:
- **Don't** paint unknown or missing data green; use unknown-grey with a word.
- **Don't** use magenta for anything that is not AI output, simulation or the mesh.
- **Don't** set sentences or body copy in Anton.
- **Don't** introduce a blue or a light theme; the world is night-only.
- **Don't** add drop shadows to panels, rows or cards.
