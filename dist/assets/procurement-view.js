(() => {
  const section = document.getElementById("procurement-risk");
  if (!section) return;
  const samples = JSON.parse(section.querySelector("#procurement-series").textContent);
  const selector = section.querySelector("#procurement-period");
  const rows = section.querySelectorAll("#procurement-outcomes tbody tr");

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
  }

  selector.addEventListener("change", showPeriod);
  showPeriod();
  section.querySelector("#procurement-controls").hidden = false;
})();
