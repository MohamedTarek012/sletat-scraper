"""Drag-and-drop column order strip (Streamlit custom component v2, no extra package).

Shows the chosen columns as chips. Drag a chip (mouse or touch), or focus it and use
the arrow keys, to move it. The new order is written back into the Columns
multiselect, so everything that reads that list (table, filters, CSV, Excel) follows it.
"""
import streamlit as st

_HTML = """
<div class="wrap">
  <span class="hint">Column order - drag to rearrange:</span>
  <div class="chips" role="list"></div>
</div>
"""

_CSS = """
.wrap { display: flex; flex-wrap: wrap; align-items: center; gap: 0.4rem;
        font-family: var(--st-font); font-size: 0.875rem; color: var(--st-text-color); }
.hint { opacity: 0.7; margin-right: 0.25rem; }
.chips { display: flex; flex-wrap: wrap; gap: 0.35rem; }
.chip { display: inline-flex; align-items: center; gap: 0.3rem; padding: 0.15rem 0.6rem 0.15rem 0.4rem;
        border: 1px solid var(--st-border-color); border-radius: var(--st-base-radius);
        background: var(--st-secondary-background-color); cursor: grab; user-select: none;
        touch-action: none; line-height: 1.6; }
.chip:hover { border-color: var(--st-primary-color); }
.chip:focus-visible { outline: 2px solid var(--st-primary-color); outline-offset: 1px; }
.chip .grip { opacity: 0.5; font-size: 0.8em; letter-spacing: -2px; }
.chip .num { opacity: 0.55; font-size: 0.8em; }
.chip.dragging { cursor: grabbing; border-color: var(--st-primary-color); color: var(--st-primary-color);
                 box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18); }
"""

_JS = """
export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const list = parentElement.querySelector(".chips")
  if (!list) return
  const columns = (data && data.columns) || []
  const chips = () => Array.from(list.querySelectorAll(".chip"))
  const order = () => chips().map(c => c.dataset.col)
  const renumber = () => chips().forEach((c, i) => { c.querySelector(".num").textContent = i + 1 })
  const emit = () => {
    const next = order()
    if (JSON.stringify(next) !== JSON.stringify(columns)) setTriggerValue("order", next)
  }

  // rebuild only when Python sends a different list
  if (list.dataset.cols !== JSON.stringify(columns)) {
    list.dataset.cols = JSON.stringify(columns)
    list.replaceChildren(...columns.map((col) => {
      const chip = document.createElement("span")
      chip.className = "chip"
      chip.dataset.col = col
      chip.tabIndex = 0
      chip.setAttribute("role", "listitem")
      chip.setAttribute("aria-label", col + ". Use the arrow keys to move it")
      chip.innerHTML = '<span class="grip">⋮⋮</span><span class="num"></span><span class="name"></span>'
      chip.querySelector(".name").textContent = col
      return chip
    }))
    renumber()
    const focus = list.dataset.focus
    if (focus) {
      const target = chips().find(c => c.dataset.col === focus)
      if (target) target.focus()
      delete list.dataset.focus
    }
  }

  // keyboard: arrows move the focused chip one place
  list.onkeydown = (e) => {
    const chip = e.target.closest(".chip")
    if (!chip) return
    const back = e.key === "ArrowLeft" || e.key === "ArrowUp"
    const fwd = e.key === "ArrowRight" || e.key === "ArrowDown"
    if (!back && !fwd) return
    e.preventDefault()
    if (back && chip.previousElementSibling) list.insertBefore(chip, chip.previousElementSibling)
    else if (fwd && chip.nextElementSibling) list.insertBefore(chip.nextElementSibling, chip)
    else return
    renumber()
    list.dataset.focus = chip.dataset.col
    chip.focus()
    emit()
  }

  // pointer drag (mouse + touch); listeners live on window so moving the chip is safe
  let drag = null
  const onMove = (e) => {
    if (!drag) return
    if (!drag.moved && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4) return
    drag.moved = true
    drag.chip.classList.add("dragging")
    let best = null, bestDist = Infinity
    for (const c of chips()) {
      if (c === drag.chip) continue
      const r = c.getBoundingClientRect()
      const d = Math.hypot(e.clientX - (r.left + r.width / 2), e.clientY - (r.top + r.height / 2))
      if (d < bestDist) { best = c; bestDist = d }
    }
    if (!best) return
    const r = best.getBoundingClientRect()
    const before = e.clientY < r.top || (e.clientY <= r.bottom && e.clientX < r.left + r.width / 2)
    list.insertBefore(drag.chip, before ? best : best.nextElementSibling)
    renumber()
  }
  const onUp = () => {
    if (!drag) return
    drag.chip.classList.remove("dragging")
    const moved = drag.moved
    drag = null
    window.removeEventListener("pointermove", onMove)
    window.removeEventListener("pointerup", onUp)
    if (moved) emit()
  }
  list.onpointerdown = (e) => {
    const chip = e.target.closest(".chip")
    if (!chip || e.button > 0) return
    e.preventDefault()
    drag = { chip, x: e.clientX, y: e.clientY, moved: false }
    window.addEventListener("pointermove", onMove)
    window.addEventListener("pointerup", onUp)
  }

  return () => {
    window.removeEventListener("pointermove", onMove)
    window.removeEventListener("pointerup", onUp)
  }
}
"""

_COMPONENT = st.components.v2.component("column_order", html=_HTML, css=_CSS, js=_JS)


def column_order(widget_key, *, key="column_order"):
    """Draggable chips for the columns currently chosen in the multiselect `widget_key`."""
    def apply():
        new = st.session_state[key].order
        current = st.session_state.get(widget_key, [])
        if new and sorted(new) == sorted(current):   # only a reorder, never add/remove
            st.session_state[widget_key] = list(new)

    columns = st.session_state.get(widget_key, [])
    if len(columns) < 2:
        return
    _COMPONENT(key=key, data={"columns": list(columns)}, on_order_change=apply)
