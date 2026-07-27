"""Programmatic navigation between registered Streamlit pages."""

from pathlib import Path

import streamlit as st


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OVERVIEW_PAGE = PROJECT_ROOT / "app.py"
CALCULATION_PAGE = PROJECT_ROOT / "pages" / "1_Factor_Calculation.py"
HISTORICAL_SIMULATION_PAGE = PROJECT_ROOT / "pages" / "3_Historical_Simulation.py"
FACTOR_LAB_PAGE = PROJECT_ROOT / "pages" / "4_Factor_Lab.py"


def switch_to_registered_page(page_path: Path) -> None:
    """Switch pages through the public API or Streamlit 1.29's native rerun."""
    relative_page = page_path.relative_to(PROJECT_ROOT).as_posix()
    if hasattr(st, "switch_page"):
        st.switch_page(relative_page)
        return

    # Streamlit 1.29 predates st.switch_page. Resolve the exact registered
    # target and request the same page-specific rerun used by its runtime.
    from streamlit.runtime.scriptrunner import RerunData, get_script_run_ctx
    from streamlit.source_util import get_pages

    target_path = page_path.resolve()
    registered_pages = get_pages(str(OVERVIEW_PAGE))
    target_hash = next(
        (
            page_hash
            for page_hash, page in registered_pages.items()
            if Path(page["script_path"]).resolve() == target_path
        ),
        None,
    )
    if target_hash is None:
        st.error(f"The requested page is not registered: {relative_page}")
        return

    context = get_script_run_ctx()
    if context is None or context.script_requests is None:
        st.error("Streamlit could not open the requested page.")
        return

    accepted = context.script_requests.request_rerun(
        RerunData(
            query_string=context.query_string,
            page_script_hash=target_hash,
        )
    )
    if not accepted:
        st.error("Streamlit could not schedule the requested page change.")
        return

    # Provide the yield point that processes the targeted page rerun.
    st.empty()
