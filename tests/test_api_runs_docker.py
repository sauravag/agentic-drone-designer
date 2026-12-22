"""A full-depth run through the API streams the aero/CAD (and, with SITL, flight) stages. Docker image only."""
import pytest

from src import pipeline
from src.ui.examples import G2_VTAIL_PUSHER_VTOL
from src.ui.presenters import form_defaults
from tests.api_helpers import api_client, api_settings, job_events


@pytest.mark.docker
@pytest.mark.skipif(not pipeline.aero_cad_available(), reason="needs the Docker image (OpenVSP)")
def test_a_full_run_streams_the_aero_and_flight_stages(tmp_path, catalog):
    depth = "full" if pipeline.sitl_available() else "full_no_flight"
    # Gust-flutter master merge: the G1 example (the NextVision Raptor since payload placement Task 11c) no longer
    # converges under the V_C gust (as-built agreement +3.1 %, merge-logs/runs/g1), so it never reaches the flight
    # stage; the G2 V-tail example converges and flies (merge-logs/runs/g2_vtail)
    with api_client(api_settings(tmp_path, catalog)) as client:
        start = client.post("/api/runs", json={"requirements": form_defaults(G2_VTAIL_PUSHER_VTOL), "depth": depth})
        assert start.status_code == 202
        events = job_events(client, start.json()["job_id"])
    assert events[-1][0] == "done"
    stages = {d["name"] for k, d in events if k == "stage"}
    assert {"aero.json", "cad.json", "viewer.html"} <= stages
    steps = [d for k, d in events if k == "step"]
    assert {s["total"] for s in steps} == {6 if depth == "full" else 5}
    if depth == "full":
        assert "sitl_report.json" in stages and any(s["step_id"] == "flight" for s in steps)
