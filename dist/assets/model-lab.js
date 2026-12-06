(() => {
  function openLinkedSection() {
    const section = document.getElementById(location.hash.slice(1));
    if (section instanceof HTMLDetailsElement) section.open = true;
  }
  openLinkedSection();
  window.addEventListener("hashchange", openLinkedSection);
  const picker = document.getElementById("lab-figure-select");
  if (!picker) return;
  const grid = JSON.parse(document.getElementById("lab-figure-data").textContent);
  const image = document.getElementById("lab-figure-image");
  const rows = document.querySelectorAll("#lab-month-table tbody tr");
  function selectModel() {
    const model = grid.models[picker.value];
    if (!model) return;
    const url = "/assets/model-error-" + picker.value + ".png";
    image.src = url;
    image.alt = "Monthly mean absolute error by delivery month and Norwegian price area for " + model.label + ".";
    document.getElementById("lab-figure-download").href = url;
    rows.forEach((row, month) => {
      model.mae[month].forEach((value, area) => {
        row.cells[area + 2].textContent = value == null ? "Unavailable" : Number(value).toFixed(2);
      });
    });
  }
  picker.addEventListener("change", selectModel);
  document.getElementById("lab-figure-control").hidden = false;
})();
