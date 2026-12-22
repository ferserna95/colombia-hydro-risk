# 0019. A public dashboard on GitHub Pages

- Status: Accepted
- Date: 2026-12-22

## Context
The AI/BI dashboard is the working view of the project, but it opens only for users of the Databricks workspace.
Anyone else sees the images in the README, which are redrawn by hand and age from the day they are committed. The
results come from public data and are meant to be read by anyone.

Options considered:
- **Embed or share the AI/BI dashboard.** Needs a workspace account or an embedding service with credentials.
- **An app with a backend** (Databricks Apps, or Lambda behind an API). Live queries, but it adds compute, an attack
  surface and a login for a page that changes once a day.
- **A static page rebuilt every day.** No server and no credentials in the browser. Chosen.

## Decision
- **One export, one file.** `hydro_site.export` runs a few read-only queries on Gold through the SQL warehouse and
  writes `data.json`. The page (`site/`) only draws that file: no business rules in JavaScript.
- **Checked before publishing.** The export stops if a section is empty, storage is outside 0-110%, the forecast band is
  out of order or the forecast does not start from the newest day. A failed export leaves the previous page online.
- **Published by GitHub Actions** (`publish-site.yml`) at 07:40 Bogotá, after the daily job, and after CI passes on
  `main`. The site goes to Pages as a workflow artifact, so there are no bot commits and no data in git.
- **Honest about its age.** The page shows the day of the data and warns when it is more than four days old, which
  the browser works out on each visit. It says it is an analytical estimate, not an XM or CREG indicator.

- **Map.** `site/map.json` holds department borders from Natural Earth (public domain) and one point per reservoir from
  OpenStreetMap (ODbL, credited on the page). It is a fixed file: borders and dams do not change daily.
  The interactive map (MapLibre, `site/map.js`) adds relief, rivers and reservoir outlines from OpenFreeMap and the AWS
  Terrain Tiles, both free and without keys. It loads only when the reader reaches it; if those services or WebGL are
  not available, the page keeps the static drawing.

## Consequences
- Anyone can open the current risk level, history and forecast without an account.
- The page is a daily picture. Filters, model health and data-quality history stay in the AI/BI dashboard.
- It reuses the `DATABRICKS_TOKEN` secret of ADR 0016, so it stops updating when that token expires. The token is
  used only inside the workflow and never reaches the page.
- GitHub may start scheduled runs late, and disables them after 60 days without activity in a public repository.
- About seven short queries a day on the 2X-Small warehouse; Pages and Actions are free for public repositories.
