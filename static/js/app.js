// MailShield front end.
// The server renders the report; this script only adds interaction.

(() => {
  "use strict";

  const ALLOWED_EXTENSIONS = [".eml", ".txt", ".html"];
  const MAX_BYTES = 5 * 1024 * 1024; // Same as MAX_CONTENT_LENGTH in app.py

  // The UI is English, so dates use English formatting regardless of browser language
  const LOCALE = "en-GB";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  // ==============================
  // UPLOAD
  // ==============================

  const form = $("#scan-form");
  const input = $("#file-input");
  const dropzone = $("#dropzone");
  const chip = $("#file-chip");
  const errorBox = $("#scan-error");
  const scanButton = $("#scan-btn");

  function formatSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = !message;
  }

  function validate(file) {
    if (!file) return "Please select a file.";

    const dot = file.name.lastIndexOf(".");
    const extension = dot >= 0 ? file.name.slice(dot).toLowerCase() : "";

    if (!ALLOWED_EXTENSIONS.includes(extension)) {
      return "Unsupported file type. Use .eml, .txt or .html.";
    }
    if (file.size > MAX_BYTES) {
      return "File is larger than 5 MB.";
    }
    return "";
  }

  function updateSelection() {
    const file = input.files[0];

    chip.hidden = !file;
    scanButton.disabled = !file;

    if (!file) return;

    $("#file-name").textContent = file.name;
    $("#file-size").textContent = formatSize(file.size);
    showError(validate(file));
  }

  function setupUpload() {
    if (!form) return;

    // JS handles validation, so the hidden input doesn't need native tooltips
    form.noValidate = true;
    scanButton.disabled = !input.files.length;

    input.addEventListener("change", updateSelection);

    $("#file-clear").addEventListener("click", () => {
      input.value = "";
      showError("");
      updateSelection();
      input.focus();
    });

    // Drag and drop
    ["dragenter", "dragover"].forEach((type) =>
      dropzone.addEventListener(type, (event) => {
        event.preventDefault();
        dropzone.classList.add("is-dragging");
      })
    );

    ["dragleave", "dragend", "drop"].forEach((type) =>
      dropzone.addEventListener(type, () => dropzone.classList.remove("is-dragging"))
    );

    dropzone.addEventListener("drop", (event) => {
      event.preventDefault();

      const files = event.dataTransfer?.files;
      if (!files || !files.length) return;

      // Keep only the first file
      const transfer = new DataTransfer();
      transfer.items.add(files[0]);
      input.files = transfer.files;
      updateSelection();
    });

    // Stop the browser from opening files dropped outside the zone
    window.addEventListener("dragover", (event) => event.preventDefault());
    window.addEventListener("drop", (event) => event.preventDefault());

    form.addEventListener("submit", (event) => {
      const file = input.files[0];
      const problem = validate(file);

      if (problem) {
        event.preventDefault();
        showError(problem);
        return;
      }

      setBusy(scanButton, "Scanning…");
      showSkeleton();
    });
  }

  // ==============================
  // LOADING STATES
  // ==============================

  // Show progress on the button that was pressed
  function setBusy(button, label) {
    const target = button.querySelector(".btn__label, .inbox__action");

    button.classList.add("is-loading");
    if (target) {
      target.dataset.idle = target.innerHTML;
      target.textContent = label;
    }

    // Avoid a second submission while the server works
    $$("form button").forEach((other) => (other.disabled = true));
  }

  // Replace the report with a skeleton while a scan runs
  function showSkeleton() {
    $("#report")?.setAttribute("hidden", "");
    $("#empty-state")?.setAttribute("hidden", "");
    $("#loading-state").hidden = false;
  }

  // Gmail forms: connect, scan an inbox email
  function setupBusyForms() {
    $$("form[data-busy]").forEach((busyForm) =>
      busyForm.addEventListener("submit", () => {
        setBusy(busyForm.querySelector("button[type='submit']"), busyForm.dataset.busy);
        if (busyForm.hasAttribute("data-skeleton")) showSkeleton();
      })
    );
  }

  // Coming back with the Back button restores the page from cache
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;

    $$(".is-loading").forEach((button) => {
      button.classList.remove("is-loading");
      const target = button.querySelector("[data-idle]");
      if (target) target.innerHTML = target.dataset.idle;
    });
    $$("form button").forEach((button) => (button.disabled = false));

    $("#loading-state").hidden = true;
    $("#report")?.removeAttribute("hidden");
    $("#empty-state")?.removeAttribute("hidden");
    if (form) updateSelection();
  });

  // ==============================
  // REPORT
  // ==============================

  function applyFilter(report, filter) {
    $$("[data-filter]", report).forEach((button) =>
      button.setAttribute("aria-pressed", String(button.dataset.filter === filter))
    );

    $$("[data-group]", report).forEach((group) => {
      const checks = $$(":scope > .check", group);
      let visible = 0;

      checks.forEach((check) => {
        const show = filter === "all" || check.dataset.bucket === filter;
        check.hidden = !show;
        if (show) visible += 1;
      });

      $(".group__empty", group).hidden = visible > 0;
    });
  }

  function setupReport() {
    const report = $("#report");
    if (!report) return;

    // Filters
    const filters = $("[data-filters]", report);
    filters.hidden = false;
    filters.addEventListener("click", (event) => {
      const button = event.target.closest("[data-filter]");
      if (button) applyFilter(report, button.dataset.filter);
    });

    // Expand and collapse
    const expand = $("[data-expand]", report);
    expand.hidden = false;

    const setOpen = (open) =>
      $$("details.check", report).forEach((check) => {
        if (!check.hidden) check.open = open;
      });

    $("[data-expand-all]", report).addEventListener("click", () => setOpen(true));
    $("[data-collapse-all]", report).addEventListener("click", () => setOpen(false));

    // Bring the report into view on small screens, where it sits below the form
    if (window.matchMedia("(max-width: 900px)").matches) {
      $("#main").focus({ preventScroll: true });
      report.scrollIntoView({ block: "start" });
    }
  }

  // ==============================
  // DATES
  // ==============================

  // Turn ISO timestamps into "12 Dec 2026, 21:54"
  function formatDates() {
    $$("time[data-format]").forEach((element) => {
      const date = new Date(element.getAttribute("datetime"));
      if (Number.isNaN(date.getTime())) return;

      element.title = date.toLocaleString(LOCALE, { dateStyle: "full", timeStyle: "medium" });
      element.textContent = date.toLocaleString(LOCALE, {
        dateStyle: "medium",
        timeStyle: "short",
      });
    });
  }

  setupUpload();
  setupBusyForms();
  setupReport();
  formatDates();
})();
