// Show or hide passwords
document.querySelectorAll(".reveal").forEach(function (button) {
  button.addEventListener("click", function () {
    var input = button.parentElement.querySelector("input");
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    button.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
});

// Live password checklist
document.querySelectorAll("[data-rules]").forEach(function (input) {
  var items = document.getElementById(input.dataset.rules).querySelectorAll("[data-rule]");
  input.addEventListener("input", function () {
    items.forEach(function (item) {
      item.classList.toggle("met", new RegExp(item.dataset.rule).test(input.value));
    });
  });
});

// Filters apply as soon as they change
document.querySelectorAll("[data-autosubmit]").forEach(function (select) {
  select.addEventListener("change", function () { select.form.submit(); });
});

// Stop double submissions
document.querySelectorAll('form[method="post"]').forEach(function (form) {
  form.addEventListener("submit", function (event) {
    if (form.dataset.sent) { event.preventDefault(); return; }
    form.dataset.sent = "1";
    // Disable after the browser has read the clicked button's value.
    setTimeout(function () {
      form.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = true; });
      if (form.id) {
        document.querySelectorAll('button[form="' + form.id + '"]').forEach(function (b) { b.disabled = true; });
      }
    }, 0);
  });
});
window.addEventListener("pageshow", function () {
  document.querySelectorAll("button[form]").forEach(function (b) { b.disabled = false; });
  document.querySelectorAll("form").forEach(function (form) {
    delete form.dataset.sent;
    form.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = false; });
  });
});

// Show chosen subjects as chips under a multi-select
document.querySelectorAll(".picker").forEach(function (picker) {
  var chips = picker.parentElement.querySelector(".chips");
  function draw() {
    chips.textContent = "";
    picker.querySelectorAll("input:checked").forEach(function (box) {
      var chip = document.createElement("span");
      chip.textContent = box.parentElement.textContent.trim();
      chips.appendChild(chip);
    });
  }
  picker.addEventListener("change", draw);
  draw();
});

// Announcement text buttons
document.querySelectorAll("[data-editor]").forEach(function (bar) {
  var box = document.getElementById(bar.dataset.editor);
  bar.querySelectorAll("button").forEach(function (button) {
    button.addEventListener("click", function () {
      var start = box.selectionStart, end = box.selectionEnd, text = box.value;
      var chosen = text.slice(start, end);
      if (button.dataset.wrap) {
        var mark = button.dataset.wrap;
        box.setRangeText(mark + (chosen || "text") + mark, start, end, "end");
      } else if (button.dataset.prefix) {
        var first = text.lastIndexOf("\n", start - 1) + 1;
        var lines = text.slice(first, end).split("\n");
        box.setRangeText(lines.map(function (line) { return button.dataset.prefix + line; }).join("\n"), first, end, "end");
      } else {
        box.setRangeText(button.dataset.insert, start, end, "end");
      }
      box.focus();
    });
  });
});

// Drag a file onto the attachment box
document.querySelectorAll(".dropzone").forEach(function (zone) {
  var input = zone.querySelector("input[type=file]");
  ["dragenter", "dragover"].forEach(function (name) {
    zone.addEventListener(name, function (event) { event.preventDefault(); zone.classList.add("over"); });
  });
  zone.addEventListener("dragleave", function () { zone.classList.remove("over"); });
  zone.addEventListener("drop", function (event) {
    event.preventDefault();
    zone.classList.remove("over");
    if (event.dataTransfer.files.length) { input.files = event.dataTransfer.files; }
  });
  zone.addEventListener("click", function (event) { if (event.target !== input) { input.click(); } });
});

// Show extra fields only while their switch is on
document.querySelectorAll("[data-shows]").forEach(function (box) {
  var target = document.getElementById(box.dataset.shows);
  function draw() { target.hidden = !box.checked; }
  box.addEventListener("change", draw);
  draw();
});
