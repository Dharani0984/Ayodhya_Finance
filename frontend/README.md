# React frontend

The React JS application will live in this directory. It will consume the FastAPI
backend through the API gateway.

## Case workspace layout

The case page uses a compact global navigation rail and a workflow panel beside
the case content. At desktop sizes, the global navigation is 184 px expanded or
56 px collapsed. The stage panel is 232 px in accordion mode or 44 px in tracker
mode. Tracker mode is the default through 1440 px; the accordion is the default
above 1440 px. The global navigation defaults to its 56 px rail on case pages
and 184 px on other pages. Both choices persist in local storage per employee
and page type, with safe defaults when storage is unavailable.

The collapsed stage tracker uses workflow master items and their configured
steps. Keyboard users can move between stage nodes with the arrow keys, open a
stage with Enter or Space, and dismiss its flyout with Escape. On narrow screens
the tracker moves above the content and lays out horizontally. Reduced-motion
preferences disable the pulse and transition effects.

The Documents tab presents a checklist and a full-height image/PDF preview. Drag
the splitter to resize the checklist; its width is saved per employee. The case
summary remains a single row, and clipped values expose their full text through
tooltips.

## Frontend checks

Run `npm test` and `npm run build` from this directory. The Playwright case
layout smoke test runs with `npm run test:e2e` and checks 1366 px and 1920 px
desktop widths.
