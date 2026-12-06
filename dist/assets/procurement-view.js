(() => {
  const section = document.getElementById("procurement-risk");
  if (!section) return;
  const samples = JSON.parse(section.querySelector("#procurement-series").textContent);
  const selector = section.querySelector("#procurement-period");
  const rows = section.querySelectorAll("#procurement-outcomes tbody tr");
  const slices = section.querySelectorAll(".proc-slice g");

  function showPeriod() {
    const index = Number(selector.value);
    const sample = samples[index];
    if (!sample) return;
    rows.forEach((row, model) => {
      sample.rows[model].forEach((value, column) => {
        row.cells[column + 1].textContent = value;
      });
    });
    section.querySelector("#procurement-period-label").textContent = sample.label;
    slices.forEach((slice) => {
      slice.setAttribute("visibility", index ? "visible" : "hidden");
      if (index) {
        const fraction = (index - 1) / Math.max(1, samples.length - 2);
        slice.setAttribute("transform", "translate(" + fraction * Number(slice.dataset.timeWidth) + " 0)");
      }
    });
  }

  selector.addEventListener("change", showPeriod);
  showPeriod();
  section.querySelector("#procurement-controls").hidden = false;
})();
