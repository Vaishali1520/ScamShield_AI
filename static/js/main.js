/* ScamShield AI - front-end logic (final: scanners, OCR/QR review, dashboard, history and analytics). */
(function () {
  "use strict";

  var csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  var $ = function (id) { return document.getElementById(id); };

  /* ---------- mobile menu ---------- */
  var sidebar = $("sidebar"), backdrop = $("backdrop"), menuBtn = $("menu-btn");
  function toggleMenu(open) {
    sidebar.classList.toggle("open", open);
    backdrop.classList.toggle("show", open);
    if (menuBtn) { menuBtn.setAttribute("aria-expanded", open ? "true" : "false"); }
  }
  if (menuBtn) {
    menuBtn.addEventListener("click", function () { toggleMenu(!sidebar.classList.contains("open")); });
    backdrop.addEventListener("click", function () { toggleMenu(false); });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && sidebar.classList.contains("open")) { toggleMenu(false); menuBtn.focus(); }
    });
  }

  /* ---------- show stored UTC times in the visitor's local time ---------- */
  document.querySelectorAll("time.localtime").forEach(function (el) {
    var d = new Date(el.getAttribute("datetime"));
    if (!isNaN(d)) {
      el.textContent = d.toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
    }
  });

  /* ---------- history: confirm before clearing ---------- */
  var clearForm = $("clear-history-form");
  if (clearForm) {
    clearForm.addEventListener("submit", function (e) {
      if (!window.confirm("Delete ALL scan history? This cannot be undone.")) { e.preventDefault(); }
    });
  }

  /* ---------- history: confirm before deleting a single scan ---------- */
  document.querySelectorAll("form.delete-scan-form").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      var id = f.dataset.scanId || "";
      if (!window.confirm("Delete scan #" + id + "? This cannot be undone.")) { e.preventDefault(); }
    });
  });

  /* ---------- shared scanner state ---------- */
  var MAX_BYTES = 5 * 1024 * 1024;
  var TYPES = ["image/png", "image/jpeg", "image/webp"];
  var state = { kind: null, form: null, file: null, previewUrl: null, busy: false, modelReady: true, ocr: null };
  var modelWatcher = null;
  var engineStatusEl = $("engine-status");
  var defaultFileName = $("file-name") ? $("file-name").textContent : "Choose an image or drop it here";

  function showError(msg) {
    var box = $("error-box");
    if (!box) { return; }
    box.textContent = msg;
    box.hidden = false;
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  function resetOutput() {
    if ($("error-box")) { $("error-box").hidden = true; }
    if ($("result-panel")) { $("result-panel").hidden = true; }
  }
  function setLoading(on, text) {
    var box = $("loading");
    if (!box) { return; }
    if (on && text && $("loading-text")) { $("loading-text").textContent = text; }
    box.hidden = !on;
  }
  function setBusy(on) {
    state.busy = on;
    refreshControls();
  }
  function refreshControls() {
    var busy = state.busy, ready = state.modelReady;
    if ($("analyze-btn")) { $("analyze-btn").disabled = busy || !ready; }
    if ($("extract-btn")) { $("extract-btn").disabled = busy; }
    if ($("scan-text-btn")) { $("scan-text-btn").disabled = busy || !ready; }
    if ($("clear-btn")) { $("clear-btn").disabled = busy; }
    if ($("ocr-engine")) { $("ocr-engine").disabled = busy; }
  }
  function beginWork(text) {
    setBusy(true);
    setLoading(true, text);
  }
  function endWork() {
    setLoading(false);
    setBusy(false);
  }

  /* ---------- AI model status (loading / ready / error) ---------- */
  function watchModels(keys) {
    var banner = document.querySelector(".model-status");
    if (!banner) {
      state.modelReady = true;
      refreshControls();
      return;
    }
    var textEl = banner.querySelector(".model-status-text");
    var spin = banner.querySelector(".model-spinner");
    var retry = banner.querySelector(".model-retry");
    var timer = null;

    function stopTimer() { if (timer) { clearTimeout(timer); timer = null; } }
    function showLoading(msg) {
      state.modelReady = false;
      refreshControls();
      banner.hidden = false;
      banner.classList.remove("error");
      spin.hidden = false;
      retry.hidden = true;
      textEl.textContent = msg || "Preparing the AI model...";
    }
    function showError(msg) {
      state.modelReady = false;
      refreshControls();
      stopTimer();
      banner.hidden = false;
      banner.classList.add("error");
      spin.hidden = true;
      retry.hidden = false;
      textEl.textContent = msg;
    }
    function start() {
      showLoading("Starting to load the AI model...");
      return Promise.all(keys.map(function (k) {
        return fetch("/api/models/" + encodeURIComponent(k) + "/load", {
          method: "POST", headers: { "X-CSRF-Token": csrf }
        }).then(readJson).catch(function () { return null; });
      })).then(function (results) {
        if (results.some(function (r) { return !r || r.ok === false; })) {
          showError("Could not start the AI model. Check that the app is still running and press 'Try again'.");
          return;
        }
        var map = {};
        keys.forEach(function (k, i) { map[k] = results[i]; });
        apply(map, false);
      });
    }
    function apply(all, allowStart) {
      var infos = keys.map(function (k) { return (all && all[k]) || { state: "not_loaded" }; });
      if (infos.every(function (i) { return i.state === "ready"; })) {
        state.modelReady = true;
        stopTimer();
        banner.hidden = true;
        refreshControls();
        return;
      }
      var errored = infos.filter(function (i) { return i.state === "error"; })[0];
      if (errored) {
        showError(errored.message || "The AI model could not be loaded.");
        return;
      }
      var waiting = infos.filter(function (i) { return i.state === "loading"; })[0];
      if (waiting) {
        showLoading(waiting.message);
        stopTimer();
        timer = setTimeout(check, 3000);
        return;
      }
      if (allowStart) {
        start();
      } else {
        showError("The AI model could not be started. Please press 'Try again'.");
      }
    }
    function check() {
      stopTimer();
      fetch("/api/models/status").then(function (r) { return r.json(); }).then(function (all) {
        if (all && typeof all === "object") { apply(all, true); }
      }).catch(function () {
        showError("Cannot reach the server to check the AI model. Check that the app is still running.");
      });
    }
    retry.addEventListener("click", function () {
      retry.hidden = true;
      start();
    });
    modelWatcher = { recheck: check };
    showLoading("Checking the AI models...");
    check();
  }

  /* ---------- OCR / QR engine status banner (honest availability) ---------- */
  function engineLabel(code) {
    return { tesseract: "Tesseract OCR", easyocr: "EasyOCR", opencv: "OpenCV", pyzbar: "pyzbar" }[code] || code || "";
  }
  function engineItem(name, level, detail) {
    var row = document.createElement("div");
    row.className = "engine-item " + level;
    var dot = document.createElement("span");
    dot.className = "engine-dot";
    dot.setAttribute("aria-hidden", "true");
    row.appendChild(dot);
    var body = document.createElement("div");
    body.className = "engine-body";
    var strong = document.createElement("strong");
    strong.textContent = name;
    body.appendChild(strong);
    if (detail) {
      var span = document.createElement("span");
      span.className = "engine-detail";
      span.textContent = detail;
      body.appendChild(span);
    }
    row.appendChild(body);
    return row;
  }
  function renderEngineStatus(status, kind) {
    if (!engineStatusEl || !status) { return; }
    engineStatusEl.hidden = false;
    engineStatusEl.textContent = "";
    var head = document.createElement("div");
    head.className = "engine-status-head";
    var msg = document.createElement("span");
    msg.textContent = status.message || "Status of the detection engines";
    head.appendChild(msg);
    var recheck = document.createElement("button");
    recheck.type = "button";
    recheck.className = "btn btn-ghost btn-small";
    recheck.textContent = "Re-check";
    recheck.addEventListener("click", function () { loadEngineStatus(true); });
    head.appendChild(recheck);
    engineStatusEl.appendChild(head);
    var list = document.createElement("div");
    list.className = "engine-list";
    if (kind === "qr") {
      var cv = status.opencv || {};
      var pz = status.pyzbar || {};
      list.appendChild(engineItem("OpenCV QRCodeDetector", cv.available ? "ok" : "bad", cv.message || ""));
      list.appendChild(engineItem("pyzbar", pz.available ? "ok" : "bad", pz.message || ""));
    } else {
      var t = status.tesseract || {};
      var tLevel = t.available ? "ok" : "bad";
      var tDetail = t.message || "";
      if (t.available) {
        var requested = status.languages_requested || [];
        var have = t.languages || [];
        var missing = requested.filter(function (c) { return have.indexOf(c) === -1; });
        if (missing.length) {
          tLevel = "warn";
          tDetail += " Missing requested language data: " + missing.join(", ") +
            " (Hindi needs hin.traineddata - see docs/TESSERACT_SETUP.md).";
        }
      }
      list.appendChild(engineItem("Tesseract OCR", tLevel, tDetail));
      var e = status.easyocr || {};
      var eLevel = e.ready ? "ok" : (e.state === "error" || e.state === "not_installed" ? "bad" : "warn");
      list.appendChild(engineItem("EasyOCR", eLevel, e.message || ""));
      var opencv = status.opencv || {};
      list.appendChild(engineItem("OpenCV image preprocessing", opencv.available ? "ok" : "warn", opencv.message || ""));
    }
    engineStatusEl.appendChild(list);
  }
  function loadEngineStatus(refresh) {
    if (!engineStatusEl) { return; }
    var kind = engineStatusEl.dataset.kind;
    fetch("/api/ocr/status" + (refresh ? "?refresh=1" : ""))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        renderEngineStatus(kind === "qr" ? data.qr : data.ocr, kind);
      })
      .catch(function () {
        engineStatusEl.hidden = false;
        engineStatusEl.textContent = "";
        var head = document.createElement("div");
        head.className = "engine-status-head";
        var msg = document.createElement("span");
        msg.textContent = "Could not check the OCR / QR libraries. Check that the app is still running.";
        head.appendChild(msg);
        engineStatusEl.appendChild(head);
      });
  }
  if (engineStatusEl) { loadEngineStatus(false); }

  /* ---------- request helpers ---------- */
  function readJson(res) {
    return res.json().catch(function () {
      return { ok: false, error: "Unexpected server response. Please try again." };
    });
  }
  function postJson(url, payload) {
    return fetch(url, {
      method: "POST",
      headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }).then(readJson);
  }
  function handleFailure(data) {
    showError(data.error || "Something went wrong.");
    if (data.model_state && modelWatcher) { modelWatcher.recheck(); }
    if (data.ocr_status && engineStatusEl && engineStatusEl.dataset.kind === "ocr") {
      renderEngineStatus(data.ocr_status, "ocr");
    }
    if (data.qr_status && engineStatusEl && engineStatusEl.dataset.kind === "qr") {
      renderEngineStatus(data.qr_status, "qr");
    }
  }

  /* One id per submitted scan: the server reuses the first saved result when the same id
     arrives twice, so a repeated request never creates a duplicate history record. */
  function newRequestId() {
    var rnd;
    if (window.crypto && window.crypto.getRandomValues) {
      var buf = new Uint32Array(2);
      window.crypto.getRandomValues(buf);
      rnd = buf[0].toString(36) + buf[1].toString(36);
    } else {
      rnd = Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
    }
    return "req-" + Date.now().toString(36) + "-" + rnd;
  }

  /* ---------- image picking, validation and preview ---------- */
  function formatBytes(n) {
    if (n >= 1024 * 1024) { return (n / (1024 * 1024)).toFixed(1) + " MB"; }
    return Math.max(1, Math.round(n / 1024)) + " KB";
  }
  function checkImage(file) {
    var name = (file.name || "").toLowerCase();
    var typeOk = TYPES.indexOf(file.type) !== -1 || (!file.type && /\.(png|jpe?g|webp)$/.test(name));
    if (!typeOk) { return "Unsupported file type. Please choose a PNG, JPG, JPEG or WEBP image."; }
    if (file.size === 0) { return "The selected file is empty. Please choose another image."; }
    if (file.size > MAX_BYTES) { return "The image is too large. Maximum size is 5 MB."; }
    return "";
  }
  function clearPreview() {
    state.file = null;
    if (state.previewUrl) { URL.revokeObjectURL(state.previewUrl); state.previewUrl = null; }
    if ($("preview")) { $("preview").hidden = true; }
    if ($("preview-img")) { $("preview-img").removeAttribute("src"); }
    if ($("file-name")) { $("file-name").textContent = defaultFileName; }
  }
  function initFilePicker(input, onNewFile) {
    function handle(file) {
      resetOutput();
      clearPreview();
      if (!file) { refreshControls(); return; }
      var problem = checkImage(file);
      if (problem) { input.value = ""; showError(problem); refreshControls(); return; }
      state.file = file;
      state.previewUrl = URL.createObjectURL(file);
      $("preview-img").src = state.previewUrl;
      $("preview").hidden = false;
      $("file-name").textContent = file.name + " (" + formatBytes(file.size) + ")";
      if (onNewFile) { onNewFile(file); }
      refreshControls();
    }
    input.addEventListener("change", function () { handle(input.files[0]); });
    var zone = document.querySelector(".dropzone");
    if (!zone) { return; }
    ["dragenter", "dragover"].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add("dragover"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.remove("dragover"); });
    });
    zone.addEventListener("drop", function (e) {
      var files = e.dataTransfer && e.dataTransfer.files;
      if (files && files.length) {
        try { input.files = files; } catch (err) { /* older browsers: state.file is still used */ }
        handle(files[0]);
      }
    });
  }

  /* ---------- screenshot OCR review helpers ---------- */
  function updateOcrCount() {
    var t = $("ocr-text");
    if (t && $("ocr-char-count")) { $("ocr-char-count").textContent = t.value.length + " / " + t.maxLength; }
  }
  function resetReview() {
    state.ocr = null;
    if (!$("ocr-review")) { return; }
    $("ocr-review").hidden = true;
    if ($("ocr-text")) { $("ocr-text").value = ""; }
    if ($("ocr-meta")) { $("ocr-meta").textContent = ""; }
    updateOcrCount();
  }
  function showReview(data) {
    var ocr = data.ocr || {};
    var image = data.image || {};
    /* keep only the non-personal OCR metadata so the reviewed-text scan can save it */
    state.ocr = {
      engine_used: ocr.engine_used || "",
      languages_used: (ocr.languages_used || []).slice(0, 10),
      languages_missing: (ocr.languages_missing || []).slice(0, 10)
    };
    var parts = [];
    if (ocr.engine_used) { parts.push("Engine: " + engineLabel(ocr.engine_used)); }
    if (ocr.languages_used && ocr.languages_used.length) { parts.push("Languages used: " + ocr.languages_used.join(", ")); }
    if (ocr.languages_missing && ocr.languages_missing.length) {
      parts.push("Language data missing: " + ocr.languages_missing.join(", "));
    }
    if (typeof ocr.ocr_confidence === "number") { parts.push("OCR confidence: " + pct(ocr.ocr_confidence)); }
    if (image.format) { parts.push("Image: " + image.format + " " + image.width + " x " + image.height); }
    if (ocr.variant_used) { parts.push("Prepared image: " + String(ocr.variant_used).replace(/_/g, " ")); }
    var metaText = parts.join(" \u00b7 ");
    if (ocr.notes && ocr.notes.length) { metaText += (metaText ? " \u2014 " : "") + ocr.notes.join(" "); }
    var text = data.text || "";
    var ta = $("ocr-text");
    if (ta && ta.maxLength > 0 && text.length > ta.maxLength) {
      text = text.slice(0, ta.maxLength);
      metaText += (metaText ? " " : "") + "The OCR text was longer than " + ta.maxLength +
        " characters and was shortened - edit it below if needed.";
    }
    if (!text) {
      metaText += (metaText ? " " : "") + "OCR ran but found no readable text in this image. " +
        "Try another OCR engine or type the text manually below.";
    }
    if ($("ocr-meta")) { $("ocr-meta").textContent = metaText; }
    if (ta) { ta.value = text; }
    updateOcrCount();
    $("ocr-review").hidden = false;
    $("ocr-review").scrollIntoView({ behavior: "smooth", block: "nearest" });
    refreshControls();
  }

  /* ---------- scanner page wiring ---------- */
  var form = $("scan-form");
  if (form) { initScanner(form); }

  function initScanner(f) {
    var kind = f.dataset.kind;
    state.kind = kind;
    state.form = f;
    var input = $("text-input") || $("url-input") || $("file-input");
    var clearBtn = $("clear-btn");
    var isImage = (kind === "screenshot" || kind === "qr" || kind === "file");

    if (f.dataset.model) {
      watchModels(f.dataset.model.split(",").filter(function (k) { return !!k; }));
    } else {
      state.modelReady = true;
    }
    refreshControls();

    if (kind === "json" && $("char-count") && input.maxLength > 0) {
      input.addEventListener("input", function () {
        $("char-count").textContent = input.value.length + " / " + input.maxLength;
      });
    }
    if (isImage) {
      initFilePicker(input, function () {
        if (kind === "screenshot") { resetReview(); }
      });
    }
    if (kind === "screenshot" && $("ocr-text")) {
      $("ocr-text").addEventListener("input", updateOcrCount);
      resetReview();
    }

    clearBtn.addEventListener("click", function () {
      f.reset();
      if ($("char-count")) { $("char-count").textContent = "0 / " + input.maxLength; }
      if (isImage) { clearPreview(); }
      if (kind === "screenshot") { resetReview(); }
      resetOutput();
      refreshControls();
    });

    f.addEventListener("submit", function (e) {
      e.preventDefault();
      if (state.busy) { return; }
      resetOutput();
      if (kind === "json") {
        submitJson(f, input);
      } else if (kind === "screenshot") {
        submitScreenshot(f, input);
      } else {
        submitQr(f, input);
      }
    });

    if (kind === "screenshot" && $("scan-text-btn")) {
      $("scan-text-btn").addEventListener("click", function () {
        if (state.busy) { return; }
        resetOutput();
        submitReviewedText(f);
      });
    }
  }

  function submitJson(f, input) {
    var field = f.dataset.field;
    var value = input.value.trim();
    if (!value) {
      showError(field === "url" ? "Please enter a URL first." : "Please enter a message first.");
      input.focus();
      return;
    }
    var body = {};
    body[field] = value;
    body.request_id = newRequestId();
    beginWork(field === "url" ? "Checking the link with the AI model, please wait..."
      : "Analysing the message with the AI model, please wait...");
    postJson(f.dataset.endpoint, body).then(function (data) {
      if (!data.ok) { handleFailure(data); return; }
      renderResult(data);
    }).catch(function () {
      showError("Could not reach the server. Check that the app is still running and try again.");
    }).then(endWork);
  }

  function submitScreenshot(f, input) {
    if (!state.file) { showError("Please choose a screenshot first."); input.focus(); return; }
    var fd = new FormData();
    fd.append("image", state.file);
    fd.append("engine", $("ocr-engine") ? $("ocr-engine").value : "auto");
    resetReview();
    beginWork("Extracting text with OCR, please wait... (EasyOCR can take longer on its first run)");
    fetch(f.dataset.extractEndpoint, { method: "POST", headers: { "X-CSRF-Token": csrf }, body: fd })
      .then(readJson)
      .then(function (data) {
        if (!data.ok) { handleFailure(data); return; }
        showReview(data);
      })
      .catch(function () {
        showError("Could not reach the server. Check that the app is still running and try again.");
      })
      .then(endWork);
  }

  function submitReviewedText(f) {
    var ta = $("ocr-text");
    var text = ta ? ta.value.trim() : "";
    if (!text) {
      showError("Please extract the text first, or type it in the box, before scanning.");
      if (ta) { ta.focus(); }
      return;
    }
    beginWork("Analysing the extracted text with the AI models, please wait...");
    postJson(f.dataset.scanEndpoint, { text: text, request_id: newRequestId(), ocr: state.ocr }).then(function (data) {
      if (!data.ok) { handleFailure(data); return; }
      renderResult(data);
    }).catch(function () {
      showError("Could not reach the server. Check that the app is still running and try again.");
    }).then(endWork);
  }

  function submitQr(f, input) {
    if (!state.file) { showError("Please choose a QR code image first."); input.focus(); return; }
    var fd = new FormData();
    fd.append("image", state.file);
    fd.append("request_id", newRequestId());
    beginWork("Detecting QR codes and analysing the content, please wait...");
    fetch(f.dataset.endpoint, { method: "POST", headers: { "X-CSRF-Token": csrf }, body: fd })
      .then(readJson)
      .then(function (data) {
        if (!data.ok) { handleFailure(data); return; }
        renderResult(data);
      })
      .catch(function () {
        showError("Could not reach the server. Check that the app is still running and try again.");
      })
      .then(endWork);
  }

  /* ---------- result rendering (textContent only, so user text can never run as HTML) ---------- */
  function addRow(meta, k, v) {
    var dt = document.createElement("dt"); dt.textContent = k;
    var dd = document.createElement("dd"); dd.textContent = v;
    meta.appendChild(dt); meta.appendChild(dd);
  }
  function pct(x) { return (x * 100).toFixed(1) + "%"; }
  function node(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) { el.className = cls; }
    if (text !== undefined && text !== null) { el.textContent = text; }
    return el;
  }

  function appendActionBox(host, verdict, action, steps, note, compact) {
    if (!action) { return; }
    var box = node("div", "action-box act-" + (verdict || "not_analyzed") + (compact ? " action-box-compact" : ""));
    box.appendChild(node("h4", "", "Recommended safety action"));
    box.appendChild(node("p", "", action));
    if (steps && steps.length) {
      var ul = node("ul", "plain-list");
      steps.forEach(function (s) { ul.appendChild(node("li", "", s)); });
      box.appendChild(ul);
    }
    if (note) { box.appendChild(node("p", "hint small", note)); }
    host.appendChild(box);
  }

  function buildAnalysisCard(item, index, r) {
    var card = node("div", "analysis-card a-" + (item.verdict || "not_analyzed"));
    var head = node("div", "analysis-head");
    head.appendChild(node("span", "type-chip " + (item.content_type === "url" ? "chip-url" : "chip-text"),
      item.content_type === "url" ? "LINK" : "TEXT"));
    head.appendChild(node("span", "badge badge-" + (item.verdict || "not_analyzed"), item.label || item.verdict || ""));
    if (index === r.primary_index) { head.appendChild(node("span", "overall-tag", "Overall result")); }
    card.appendChild(head);
    card.appendChild(node("pre", "analysis-content", item.content || ""));

    if (item.analyzed) {
      if (item.model_prediction) {
        card.appendChild(node("p", "analysis-model", "Model prediction: " + item.model_prediction +
          (item.model_id ? " (" + item.model_id + ")" : "")));
      }
      if (typeof item.confidence === "number") {
        var confRow = node("div", "conf-row");
        confRow.appendChild(node("span", "", "Confidence"));
        confRow.appendChild(node("strong", "", pct(item.confidence)));
        card.appendChild(confRow);
        var prog = document.createElement("progress");
        prog.max = 100;
        prog.value = Math.round(item.confidence * 1000) / 10;
        card.appendChild(prog);
      }
      if (item.explanation) { card.appendChild(node("p", "explanation", item.explanation)); }
      var inds = item.indicators || [];
      if (inds.length) {
        var ul = node("ul", "reason-list");
        inds.forEach(function (t) { ul.appendChild(node("li", "", t)); });
        card.appendChild(ul);
        if (item.indicators_note) { card.appendChild(node("p", "hint small", item.indicators_note)); }
      }
      var dl = node("dl", "meta-list");
      if (item.language) { addRow(dl, "Detected script", item.language); }
      if (item.domain) { addRow(dl, "Domain", item.domain); }
      if (item.content_type === "url" && item.url_opened === false) { addRow(dl, "Link opened?", "No - never opened"); }
      Object.keys(item.probabilities || {}).forEach(function (k) {
        addRow(dl, "Probability: " + k, pct(item.probabilities[k]));
      });
      (item.notes || []).forEach(function (n) { addRow(dl, "Note", n); });
      if (dl.childNodes.length) { card.appendChild(dl); }
    } else if (item.reasons && item.reasons.length) {
      var rlist = node("ul", "reason-list");
      item.reasons.forEach(function (t) { rlist.appendChild(node("li", "", t)); });
      card.appendChild(rlist);
    }
    appendActionBox(card, item.verdict, item.recommended_action, item.recommended_steps, item.guidance_note, true);
    return card;
  }

  function renderResult(data) {
    var r = data.result || {};
    var isAI = r.is_demo === false;
    var card = document.querySelector(".result-card");
    card.className = "card result-card v-" + r.verdict;
    $("demo-tag").hidden = isAI;
    $("ai-tag").hidden = !isAI;
    var badge = $("result-badge");
    badge.className = "badge badge-" + r.verdict;
    badge.textContent = data.verdict_label || r.label || "";
    $("result-label").textContent = (isAI && r.model_prediction)
      ? ("Model prediction: " + r.model_prediction)
      : (r.label || "");
    var noticeEl = $("result-notice");
    noticeEl.textContent = r.notice || "";
    noticeEl.hidden = !r.notice;

    /* original screenshot / QR image (the file the user picked; never fetched from the server) */
    var imgBox = $("result-image");
    if (imgBox) {
      if (state.previewUrl && (r.scan_kind === "screenshot" || r.scan_kind === "qr" || r.image)) {
        $("result-image-el").src = state.previewUrl;
        imgBox.hidden = false;
      } else {
        $("result-image-el").removeAttribute("src");
        imgBox.hidden = true;
      }
    }

    var analyses = r.analyses || [];
    var primary = (typeof r.primary_index === "number" && analyses[r.primary_index]) ? analyses[r.primary_index] : null;
    var showCards = analyses.length > 1;

    /* top-level model box (single analysis) */
    var box = $("result-model");
    if (!showCards && isAI && typeof r.confidence === "number") {
      $("result-confidence-text").textContent = pct(r.confidence);
      $("result-confidence").value = Math.round(r.confidence * 1000) / 10;
      $("result-explanation").textContent = r.explanation || "";
      box.hidden = false;
    } else {
      $("result-explanation").textContent = "";
      box.hidden = true;
    }

    /* details: separate analysis cards (multiple pieces of content) or one details list */
    var list = $("result-reasons");
    var reasonsTitle = $("result-reasons-title");
    var reasonsNote = $("result-reasons-note");
    var analysesBox = $("result-analyses");
    var analysesTitle = $("result-analyses-title");
    list.textContent = "";
    analysesBox.textContent = "";
    if (showCards) {
      reasonsTitle.hidden = true;
      reasonsNote.hidden = true;
      list.hidden = true;
      analysesTitle.textContent = "Separate analyses (" + analyses.length + ")";
      analysesTitle.hidden = false;
      analysesBox.hidden = false;
      analyses.forEach(function (item, idx) { analysesBox.appendChild(buildAnalysisCard(item, idx, r)); });
    } else {
      analysesTitle.hidden = true;
      analysesBox.hidden = true;
      reasonsTitle.hidden = false;
      list.hidden = false;
      var items;
      if (isAI && typeof r.confidence === "number") {
        items = r.indicators || [];
        reasonsTitle.textContent = "Important suspicious indicators";
        reasonsNote.textContent = items.length ? (r.indicators_note || "")
          : "No extra suspicious indicators were found by the simple checks. This does not guarantee safety.";
        reasonsNote.hidden = false;
      } else {
        items = r.reasons || [];
        reasonsTitle.textContent = "What happened";
        reasonsNote.hidden = true;
      }
      items.forEach(function (t) { list.appendChild(node("li", "", t)); });
    }

    /* meta */
    var meta = $("result-meta");
    meta.textContent = "";
    if (!showCards && isAI) {
      if (r.model_prediction) { addRow(meta, "Model prediction", r.model_prediction); }
      if (r.model_id) { addRow(meta, "Model", r.model_id); }
      Object.keys(r.probabilities || {}).forEach(function (k) {
        addRow(meta, "Probability: " + k, pct(r.probabilities[k]));
      });
    }
    var language = r.language || (primary && primary.language);
    var domain = r.domain || (primary && primary.domain);
    var urlOpened = (typeof r.url_opened === "boolean") ? r.url_opened
      : (primary && typeof primary.url_opened === "boolean" ? primary.url_opened : null);
    if (language) { addRow(meta, "Detected script", language); }
    if (domain) { addRow(meta, "Domain", domain); }
    if (urlOpened === false) { addRow(meta, "Link opened?", "No - never opened"); }
    if (r.links_found && r.links_found.length) { addRow(meta, "Links found", r.links_found.join(", ")); }
    if (r.image && r.image.format) {
      addRow(meta, "Image", r.image.format + (r.image.width ? " (" + r.image.width + " x " + r.image.height + ")" : ""));
    }
    if (r.ocr) {
      if (r.ocr.engine_used) { addRow(meta, "OCR engine", engineLabel(r.ocr.engine_used)); }
      if (r.ocr.languages_used && r.ocr.languages_used.length) {
        addRow(meta, "OCR languages", r.ocr.languages_used.join(", "));
      }
      if (r.ocr.languages_missing && r.ocr.languages_missing.length) {
        addRow(meta, "OCR languages missing", r.ocr.languages_missing.join(", "));
      }
      if (typeof r.ocr.ocr_confidence === "number") {
        addRow(meta, "OCR confidence", pct(r.ocr.ocr_confidence));
      }
    }
    if (r.qr) {
      addRow(meta, "QR codes detected", String(r.qr.count || 0));
      if (r.qr.backends_used && r.qr.backends_used.length) {
        addRow(meta, "QR decoders used", r.qr.backends_used.join(", "));
      }
    }
    (r.notes || []).forEach(function (n) { addRow(meta, "Note", n); });
    if (data.scan_id) { addRow(meta, "Saved as scan", "#" + data.scan_id); }

    /* recommended safety action (fixed advice, clearly separate from the AI model output) */
    var actionEl = $("result-action");
    if (actionEl) {
      var actionText = $("result-action-text");
      var actionSteps = $("result-action-steps");
      var actionNote = $("result-action-note");
      actionEl.className = "action-box act-" + (r.verdict || "not_analyzed");
      if (r.recommended_action) {
        actionText.textContent = r.recommended_action;
        actionSteps.textContent = "";
        (r.recommended_steps || []).forEach(function (s) { actionSteps.appendChild(node("li", "", s)); });
        actionSteps.hidden = !(r.recommended_steps && r.recommended_steps.length);
        actionNote.textContent = r.guidance_note || "";
        actionNote.hidden = !r.guidance_note;
        actionEl.hidden = false;
      } else {
        actionText.textContent = "";
        actionSteps.textContent = "";
        actionNote.textContent = "";
        actionEl.hidden = true;
      }
    }

    /* extracted OCR text / QR content */
    var ex = $("result-extracted");
    var exTitle = $("result-extracted-title");
    var exText = $("result-extracted-text");
    var extracted = r.extracted_text || "";
    if (r.scan_kind === "qr" && r.qr_items && r.qr_items.length) {
      extracted = r.qr_items.map(function (it) { return it.content; }).join("\n\n");
      exTitle.textContent = "Extracted QR content" + (r.qr_items.length > 1 ? " (" + r.qr_items.length + " QR codes)" : "");
    } else if (r.scan_kind === "screenshot") {
      exTitle.textContent = "Extracted OCR text (reviewed before scanning)";
    } else {
      exTitle.textContent = "Extracted content preview";
    }
    if (extracted) {
      exText.textContent = extracted;
      ex.hidden = false;
    } else {
      exText.textContent = "";
      ex.hidden = true;
    }

    $("result-panel").hidden = false;
    if (data.scan_id) {
      try { window.localStorage.setItem("scamshield:last-scan", String(Date.now())); } catch (err) { /* storage disabled */ }
    }
    $("result-panel").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  /* ---------- dashboard: live statistics and Chart.js charts (Phase 4) ---------- */
  var CHART_COLORS = {
    safe: "#1fb86a", suspicious: "#e0a526", scam: "#c0392b", notAnalyzed: "#9aa8bd",
    navy: "#13315c", navy3: "#1d4478", green: "#1fb86a", blue: "#3b82c4", purple: "#7a5cc4"
  };

  var dashEl = $("dashboard-data");
  if (dashEl) { initDashboard(dashEl); }

  function initDashboard(host) {
    var stats = null;
    try { stats = JSON.parse(host.dataset.stats || "null"); } catch (e) { stats = null; }
    if (!stats || typeof stats.total !== "number") { return; }
    var charts = { results: null, types: null, daily: null };

    function setText(id, value) {
      var el = $(id);
      if (el) { el.textContent = String(value); }
    }

    function dayLabel(d) {
      // The database stores UTC dates (YYYY-MM-DD); show a short day + month label.
      var date = new Date((d.date || "") + "T00:00:00Z");
      if (isNaN(date)) { return d.date || ""; }
      return date.toLocaleDateString(undefined, { day: "2-digit", month: "short", timeZone: "UTC" });
    }

    function toggleChart(id, empty) {
      var wrap = $(id + "-wrap"), msg = $(id + "-empty");
      if (wrap) { wrap.hidden = empty; }
      if (msg) { msg.hidden = !empty; }
    }

    function applyStats(s) {
      ["total", "safe", "suspicious", "scam", "not_analyzed"].forEach(function (k) {
        if (typeof s[k] === "number") { setText("stat-" + k.replace("_", "-"), s[k]); }
      });
      var byType = s.by_type || {};
      ["message", "url", "screenshot", "qr"].forEach(function (k) {
        if (typeof byType[k] === "number") { setText("stat-" + k, byType[k]); }
      });
      var note = $("not-analyzed-note");
      if (note) { note.hidden = !s.not_analyzed; }
      var total = s.total || 0;
      toggleChart("chart-results", !total);
      toggleChart("chart-types", !total);
      if (charts.results && charts.types && charts.daily) {
        charts.results.data.datasets[0].data = [s.safe || 0, s.suspicious || 0, s.scam || 0, s.not_analyzed || 0];
        charts.results.update();
        charts.types.data.datasets[0].data = [byType.message || 0, byType.url || 0, byType.screenshot || 0, byType.qr || 0];
        charts.types.update();
        var days = s.last_7_days || [];
        charts.daily.data.labels = days.map(dayLabel);
        charts.daily.data.datasets[0].data = days.map(function (d) { return d.count || 0; });
        charts.daily.update();
      }
    }

    function markUpdated() {
      var el = $("dash-updated");
      if (!el) { return; }
      el.textContent = "Updated at " + new Date().toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    }

    function refresh() {
      fetch("/api/stats", { headers: { "Accept": "application/json" }, cache: "no-store" })
        .then(function (r) { return r.json(); })
        .then(function (s) {
          if (s && typeof s.total === "number") { applyStats(s); markUpdated(); }
        })
        .catch(function () { /* keep showing the last known numbers */ });
    }

    toggleChart("chart-results", !stats.total);
    toggleChart("chart-types", !stats.total);

    if (typeof window.Chart === "undefined") {
      ["chart-results", "chart-types", "chart-daily"].forEach(function (id) {
        var canvas = $(id);
        if (!canvas) { return; }
        var wrap = canvas.parentNode;
        wrap.textContent = "";
        wrap.appendChild(node("p", "empty", "Charts could not be loaded. Check that static/js/vendor/chart.umd.js exists."));
      });
      return;
    }

    window.Chart.defaults.font.family = '"Segoe UI", system-ui, -apple-system, "Nirmala UI", Arial, sans-serif';
    window.Chart.defaults.color = "#5d6b82";

    charts.results = new window.Chart($("chart-results"), {
      type: "doughnut",
      data: {
        labels: ["Likely Safe", "Suspicious", "Potential Scam", "Not analysed"],
        datasets: [{
          data: [stats.safe, stats.suspicious, stats.scam, stats.not_analyzed],
          backgroundColor: [CHART_COLORS.safe, CHART_COLORS.suspicious, CHART_COLORS.scam, CHART_COLORS.notAnalyzed],
          borderColor: "#ffffff", borderWidth: 2, hoverOffset: 6
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false, cutout: "62%",
        plugins: {
          legend: { position: "bottom", labels: { usePointStyle: true, boxWidth: 10, padding: 14 } },
          tooltip: { callbacks: { label: function (ctx) { return " " + ctx.label + ": " + ctx.parsed; } } }
        }
      }
    });

    charts.types = new window.Chart($("chart-types"), {
      type: "bar",
      data: {
        labels: ["Message", "URL", "Screenshot", "QR Code"],
        datasets: [{
          label: "Scans",
          data: [stats.by_type.message, stats.by_type.url, stats.by_type.screenshot, stats.by_type.qr],
          backgroundColor: [CHART_COLORS.navy, CHART_COLORS.green, CHART_COLORS.blue, CHART_COLORS.purple],
          borderRadius: 6, maxBarThickness: 34
        }]
      },
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (ctx) { return " " + ctx.parsed.x + " scan(s)"; } } }
        },
        scales: {
          x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: "#e4e9f1" } },
          y: { grid: { display: false } }
        }
      }
    });

    charts.daily = new window.Chart($("chart-daily"), {
      type: "bar",
      data: {
        labels: (stats.last_7_days || []).map(dayLabel),
        datasets: [{
          label: "Scans per day",
          data: (stats.last_7_days || []).map(function (d) { return d.count || 0; }),
          backgroundColor: CHART_COLORS.navy3, hoverBackgroundColor: CHART_COLORS.green,
          borderRadius: 6, maxBarThickness: 46
        }]
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (ctx) { return " " + ctx.parsed.y + " scan(s)"; } } }
        },
        scales: {
          y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: "#e4e9f1" } },
          x: { grid: { display: false } }
        }
      }
    });

    /* keep the dashboard fresh: while this tab is visible, when it regains focus, and when
       another tab saves a scan (localStorage event) */
    window.setInterval(function () { if (!document.hidden) { refresh(); } }, 15000);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { refresh(); } });
    window.addEventListener("focus", refresh);
    window.addEventListener("storage", function (e) {
      if (e.key === "scamshield:last-scan") { refresh(); }
    });
  }
})();
