# live/dashboard/flow_assets

Front-end of the dashboard's **Live flow** tab, loaded by [`../flow_view.py`](../README.md) as a
Streamlit components v2 component (rendered in the page, no iframe, no build step, no extra
Python packages).

| File | Purpose |
|---|---|
| `flow.js` | Draws the SVG diagram (waiting queue → scheduler → workers → done), animates one dot per new scheduling decision / finished task / requeued task, renders the pinned failure alerts and the decision log. Keeps its state on the root element so the animation continues across dashboard refreshes |
| `flow.css` | Styles; uses Streamlit's theme variables, so it follows the light and dark themes |

The data it draws is built in Python by `cluster_flow_data` / `website_flow_data` in
[`../api.py`](../README.md); edit those to change what is shown, and these files to change how.
Changes need a dashboard restart (Docker: rebuild the `dashboard` image).

macOS / Linux:

```bash
cd cloudpulse-scheduler
docker compose -f compose.yaml -f compose.monitoring.yaml up -d --build dashboard
```

Windows (PowerShell):

```powershell
cd cloudpulse-scheduler
docker compose -f compose.yaml -f compose.monitoring.yaml up -d --build dashboard
```
