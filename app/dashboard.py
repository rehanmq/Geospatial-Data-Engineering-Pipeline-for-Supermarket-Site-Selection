"""Streamlit UI for the last committed PostGIS snapshot."""
import pandas as pd
import psycopg
import pydeck as pdk
import streamlit as st

from src.config import settings
from src.ranking import BREAKS, CRITERIA, PALETTE, color, rerank, shortlist
from src.warehouse import read_dashboard

st.set_page_config(page_title="Dallas | Supermarket site explorer", layout="wide")
st.markdown("""<style>
.block-container{padding-top:2.7rem;padding-bottom:2rem;max-width:1560px}
[data-testid="stMetricValue"]{font-weight:600;color:#085C58}
.eyebrow{letter-spacing:.13em;font-size:.75rem;font-weight:700;color:#08786c}
.legend{display:flex;flex-wrap:wrap;gap:12px;align-items:center;font-size:.82rem}
.key{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px}
</style>""", unsafe_allow_html=True)
st.markdown('<div class="eyebrow">DALLAS, TX &nbsp; / &nbsp; RETAIL LOCATION ANALYSIS</div>',
            unsafe_allow_html=True)
st.title("Where could a new supermarket fit?")
try:
    meta, sites, stores, roads, outline, excluded = read_dashboard(settings())
except psycopg.Error:
    st.error("Cannot read the published dataset. Check the database connection and run the pipeline.")
    st.stop()

demo = meta["source"] == "demo"
if demo:
    st.warning("Synthetic demo · The study window, stores, roads and population are simulated. "
               "Run live ingestion before evaluating Dallas locations.")
else:
    st.caption(f"ACS {meta['acs_year']} five-year estimates · TIGER/Line · © OpenStreetMap "
               f"contributors (ODbL) · Snapshot created {meta['created'][:10]}")

with st.sidebar:
    st.header("Explore a scenario")
    st.caption("Adjust relative importance. Applied weights are scaled to 100 points.")
    with st.form("weights"):
        weights = {k: st.slider(label, 0, 60, default, 5) for k, (label, default) in CRITERIA.items()}
        st.form_submit_button("Apply weights", type="primary", use_container_width=True)
    if not sum(weights.values()):
        st.error("Set at least one weight above zero.")
        st.stop()
    spacing = st.slider("Minimum shortlist spacing (km)", 0, 8, 0)
    pins = st.checkbox("Show existing stores", True)
    lines = st.checkbox("Show arterial roads", True)
    zoom = st.checkbox("Zoom to selected candidate")
    st.caption("Weights change this view only. Refresh the page after publishing a new snapshot.")

ranked = rerank(sites, weights)
top = shortlist(ranked, spacing)
labels = [f"#{s['rank']}   ·   {s['h3_id']}   ·   {s['score']:.1f} pts" for s in top]
choice = labels.index(st.selectbox("Inspect a shortlisted cell", labels))
focus = top[choice]
stats = st.columns(4)
stats[0].metric("Eligible H3 cells", f"{len(ranked):,}")
stats[1].metric("Selected score", f"{focus['score']:.1f} / 100")
stats[2].metric("Residents in 5 mi", f"{focus['population']:,.0f}")
stats[3].metric("Nearest Walmart", f"{focus['walmart_m']/1000:.2f} km")

def build_map():
    cells = [dict(polygon=s["polygon"], rgb=color(s["score"]),
                  tip=f"{s['h3_id']} · {s['score']:.1f} pts · {s['population']:,.0f} residents")
             for s in ranked]
    layers = [
        pdk.Layer("PolygonLayer", data=cells, get_polygon="polygon", get_fill_color="rgb",
                  get_line_color=[255, 255, 255, 95], line_width_min_pixels=0.45,
                  stroked=True, pickable=True, auto_highlight=True),
        pdk.Layer("GeoJsonLayer", data={"type": "Feature", "properties": {}, "geometry": outline},
                  filled=False, stroked=True, get_line_color=[28, 58, 78], line_width_min_pixels=1.4)
    ]
    if lines:
        layers.append(pdk.Layer("PathLayer", data=roads, get_path="path",
                                get_color=[46, 62, 81, 135], width_min_pixels=1.1))
    if pins:
        points = [dict(lon=s["lon"], lat=s["lat"], tip=s["name"],
                       rgb=[27, 87, 225] if s["walmart"] else [212, 63, 59]) for s in stores]
        layers.append(pdk.Layer("ScatterplotLayer", data=points, get_position="[lon, lat]",
                                get_fill_color="rgb", get_radius=5, radius_units="pixels",
                                stroked=True, get_line_color=[255,255,255], line_width_min_pixels=1,
                                pickable=True))
    markers = [dict(lon=s["lon"], lat=s["lat"], label=str(s["rank"]),
                    tip=f"#{s['rank']} · {s['score']:.1f} pts") for s in top]
    layers += [
        pdk.Layer("PolygonLayer", data=[dict(polygon=focus["polygon"])], get_polygon="polygon",
                  filled=False, stroked=True, get_line_color=[255, 116, 32], line_width_min_pixels=4),
        pdk.Layer("ScatterplotLayer", data=markers, get_position="[lon, lat]", get_radius=10,
                  radius_units="pixels", get_fill_color=[15,36,54], get_line_color=[255,255,255],
                  stroked=True, line_width_min_pixels=1.5, pickable=True),
        pdk.Layer("TextLayer", data=markers, get_text="label", get_position="[lon, lat]",
                  get_color=[255,255,255], get_size=12)
    ]
    view = pdk.ViewState(latitude=focus["lat"] if zoom else (32.785 if demo else 32.80),
                         longitude=focus["lon"] if zoom else -96.799,
                         zoom=12.6 if zoom else (10.4 if demo else 8.9), pitch=0)
    # Inline style has no external tiles, fonts or sprites.
    style = {"version": 8, "sources": {}, "layers": [{"id": "ground", "type": "background",
             "paint": {"background-color": "#EDF2F4"}}]}
    return pdk.Deck(layers=layers, initial_view_state=view, map_style=style,
                    tooltip={"text": "{tip}"}, height=510)


left, right = st.columns([2.3, 1])
with left:
    st.pydeck_chart(build_map(), use_container_width=True, height=510)
    legend = "".join(f'<span><i class="key" style="background:{c}"></i>{b}+</span>'
                     for c, b in zip(PALETTE, BREAKS))
    st.markdown(f'<div class="legend">Score {legend}</div>', unsafe_allow_html=True)
    st.caption("Blue dots mark Walmart stores. Red dots mark competitors. Numbers show shortlist ranks. "
               "Orange outlines the selected cell. Blank areas have no eligible center.")
with right:
    st.subheader(f"#{choice+1} · Score breakdown")
    for key, (label, _) in CRITERIA.items():
        maximum = 100 * weights[key] / sum(weights.values())
        ratio = focus[key] / maximum if maximum else 0.0
        st.progress(min(1.0, float(ratio)), text=f"{label}  ·  {focus[key]:.1f} / {maximum:.1f}")
    st.write(f"**Nearest competitor**  {focus['competitor_m']:,.0f} m")
    st.text(focus["competitor"])
    st.write(f"**Major road**  {focus['road_m']:,.0f} m")
    st.caption(f"Center {focus['lat']:.5f}, {focus['lon']:.5f}")
    if focus["income"] is None:
        st.caption("Income unavailable. Half credit applied.")

st.subheader("Top 10 candidate hexagons")
st.caption("Adjacent sites can share much of their catchment. Increase minimum spacing to compare distinct areas.")
cols = ["rank", "h3_id", "score", *CRITERIA, "population", "income", "hh_size",
        "competitor_m", "walmart_m", "road_m", "lat", "lon"]
table = pd.DataFrame(top)[cols].rename(columns={
    "rank": "#", "h3_id": "H3", "score": "Score", "population": "Residents",
    "income": "Income proxy ($)", "hh_size": "HH size", "competitor_m": "Rival (m)",
    "walmart_m": "Walmart (m)", "road_m": "Road (m)", "lat": "Latitude", "lon": "Longitude",
    **{key: label + " (pts)" for key, (label, _) in CRITERIA.items()}})
st.dataframe(table.round({k: 5 if k in ("Latitude", "Longitude") else 2 for k in table.columns}),
             hide_index=True, use_container_width=True)
table["snapshot"] = meta["snapshot"]
table["spacing_km"] = spacing
for key in weights:
    table[key + "_weight_pct"] = round(weights[key]*100/sum(weights.values()), 3)
st.download_button("Download shortlist CSV", table.to_csv(index=False).encode(),
                   file_name=f"dallas-{meta['snapshot']}.csv", mime="text/csv")
with st.expander("How to interpret this ranking"):
    st.write("Centers are screened against a 1 km store buffer. Any cell touching mapped water or "
             "park polygons is removed. Five-mile demand uses tract area shares. Income is a "
             "household-weighted average of tract medians. Road proximity does not guarantee access.")
    st.write("This is an area screening tool. Verify parcels, zoning, site area, traffic, "
             "drive times, flood exposure and data coverage before making a real estate decision.")
    st.write(f"H3 resolution {meta['resolution']} · " +
             " · ".join(f"{x['reason']} excluded {x['n']:,}" for x in excluded))
    st.code(meta["snapshot"])
    if not demo:
        st.markdown("[OpenStreetMap attribution and license](https://www.openstreetmap.org/copyright)")
