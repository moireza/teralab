(() => {
  const picker = document.getElementById("lab-figure-select");
  if (!picker) return;
  const grid = JSON.parse(document.getElementById("lab-figure-data").textContent);
  const rows = document.querySelectorAll("#lab-month-table tbody tr");
  function selectModel() {
    const model = grid.models[picker.value];
    if (!model) return;
    rows.forEach((row, month) => {
      model.mae[month].forEach((value, area) => {
        row.cells[area + 2].textContent = value == null ? "Ikke tilgjengelig" : Number(value).toFixed(2).replace('.', ',');
      });
    });
  }
  picker.addEventListener("change", selectModel);
  document.getElementById("lab-figure-control").hidden = false;
})();
