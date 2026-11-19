"use strict";
const byId = (id) => document.getElementById(id);
const form = byId("review-form");
const status = byId("form-status");
const demoStatus = byId("demo-status");
const reportStatus = byId("report-status");
const dropzone = byId("dropzone");
const fileInput = byId("resume-file");
const jobDescription = byId("job-description");
const results = byId("results");
const actions = [
  byId("browse"),
  byId("submit"),
  byId("export"),
  byId("delete"),
  ...document.querySelectorAll("[data-sample]"),
];
const order = [
  ["content", "Content"],
  ["structure", "Structure"],
  ["skills", "Skills"],
  ["impact", "Impact"],
  ["ats", "ATS"],
];
let file = null;
let current = null;
let pending = false;

function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}
function say(box, text, alert = false) {
  box.textContent = text;
  box.classList.toggle("error", alert);
}
function busy(value) {
  pending = value;
  actions.forEach((button) => {
    button.disabled = value;
  });
}
function select(selected) {
  if (pending) return;
  file = null;
  byId("file-name").textContent = "Drag & drop your resume";
  if (byId("ocr-option")) byId("ocr-option").hidden = true;
  if (byId("ocr")) byId("ocr").checked = false;
  if (!selected) return;
  if (
    !/\.(pdf|docx)$/i.test(selected.name) ||
    selected.size > 5 * 1024 * 1024 ||
    !selected.size
  ) {
    say(status, "Choose a non-empty PDF or DOCX up to 5 MB.", true);
    return;
  }
  file = selected;
  if (byId("ocr-option"))
    byId("ocr-option").hidden = !/\.pdf$/i.test(file.name);
  byId("file-name").textContent = selected.name;
  say(status, "File selected. Ready to analyze.");
}
byId("browse").addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  select(fileInput.files[0]);
  fileInput.value = "";
});
jobDescription.addEventListener("input", () => {
  byId("jd-count").textContent =
    `${jobDescription.value.length.toLocaleString("en")} / 8,000`;
});
for (const event of ["dragenter", "dragover"])
  dropzone.addEventListener(event, (e) => {
    e.preventDefault();
    if (!pending) dropzone.classList.add("dragging");
  });
for (const event of ["dragleave", "drop"])
  dropzone.addEventListener(event, (e) => {
    e.preventDefault();
    if (event === "drop" || !dropzone.contains(e.relatedTarget))
      dropzone.classList.remove("dragging");
  });
dropzone.addEventListener("drop", (e) => {
  if (pending) return;
  if (e.dataTransfer.files.length !== 1) {
    select(null);
    say(status, "Drop exactly one resume.", true);
    return;
  }
  select(e.dataTransfer.files[0]);
});

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    cache: "no-store",
    signal: options.signal || AbortSignal.timeout(65000),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const error = new Error(
      body?.error?.message ||
        `The request couldn't be completed (HTTP ${response.status}).`,
    );
    error.code = body?.error?.code;
    error.status = response.status;
    throw error;
  }
  return response;
}
function headerArray(response, name) {
  try {
    return JSON.parse(response.headers.get(name) || "[]");
  } catch {
    return [];
  }
}
function chips(values) {
  if (!values.length) return node("p", "None identified.", "empty-copy");
  const list = node("ul", undefined, "chips");
  values.forEach((value) => list.append(node("li", value, "chip")));
  return list;
}
function drawRadar(scores) {
  const svg = byId("radar");
  svg.replaceChildren();
  const svgNode = (tag, attributes) => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attributes).forEach(([key, value]) =>
      el.setAttribute(key, value),
    );
    return el;
  };
  const point = (i, radius) => {
    const angle = (i * 2 * Math.PI) / 5 - Math.PI / 2;
    return [150 + Math.cos(angle) * radius, 105 + Math.sin(angle) * radius];
  };
  const polygon = (radii, cls) =>
    svgNode("polygon", {
      points: radii.map((radius, i) => point(i, radius).join(",")).join(" "),
      class: cls,
    });
  [19, 38, 57, 76].forEach((radius) =>
    svg.append(polygon(Array(5).fill(radius), "radar-grid")),
  );
  order.forEach(([, label], i) => {
    const [x2, y2] = point(i, 76);
    svg.append(
      svgNode("line", { x1: 150, y1: 105, x2, y2, class: "radar-grid" }),
    );
    const [x, y] = point(i, 102);
    const name = svgNode("text", {
      x,
      y: Math.max(13, y),
      class: "radar-label",
    });
    name.textContent = label;
    svg.append(name);
  });
  svg.append(
    polygon(
      order.map(([key]) => (76 * scores[key]) / 100),
      "radar-data",
    ),
  );
  byId("score-values").replaceChildren(
    ...order.map(([key, label]) => {
      const li = node("li", `${label} `);
      li.append(node("b", scores[key]));
      return li;
    }),
  );
}
function render(report, mode, warnings, notes) {
  const labels = {
    sample: "SAMPLE data · Rules-only demo",
    rules: "Rules-only review · No AI provider used",
    partial: "Partial AI review · Rules fill unavailable checks",
    ai: "AI-assisted review · Fixed rubric + model judgment",
  };
  byId("report-subtitle").textContent = labels[mode] || "Resume evaluation";
  const warningList = byId("warnings");
  warningList.replaceChildren(...warnings.map((item) => node("li", item)));
  warningList.hidden = !warnings.length;
  byId("score-value").textContent = report.overall;
  byId("gauge").setAttribute(
    "aria-label",
    `Overall score: ${report.overall} out of 100`,
  );
  byId("score-ring").setAttribute("stroke-dasharray", `${report.overall} 100`);
  byId("score-label").textContent =
    report.overall >= 80
      ? "Strong fundamentals"
      : report.overall >= 60
        ? "Clear room to improve"
        : "Start with the high-priority edits";
  drawRadar(report.subscores);
  const jd = byId("jd-result");
  if (report.jd_match) {
    jd.replaceChildren(
      node("strong", `${report.jd_match.score}%`, "jd-number"),
      node(
        "p",
        "Exact-match coverage of extracted terms. This is not a hiring prediction.",
      ),
    );
    if (report.jd_match.missing_skills.length)
      jd.append(
        node("p", "Missing from the resume:"),
        chips(report.jd_match.missing_skills),
      );
    else jd.append(node("p", "No extracted terms were missing."));
  } else
    jd.replaceChildren(
      node(
        "p",
        "No match available. Paste a job description with explicit skill requirements to compare.",
      ),
    );
  const rewrites = byId("rewrites");
  rewrites.replaceChildren();
  for (const item of report.suggestions) {
    const card = node("article", undefined, "rewrite");
    const top = node("header");
    top.append(
      node("span", item.priority, `priority ${item.priority}`),
      node("h3", item.section),
    );
    const sides = node("div", undefined, "comparison");
    for (const [label, text] of [
      ["ORIGINAL", item.original],
      ["REWRITE EXAMPLE", item.rewrite],
    ]) {
      const side = node("div");
      side.append(node("b", label), node("p", text));
      sides.append(side);
    }
    card.append(top, node("p", item.issue), sides);
    rewrites.append(card);
  }
  if (!report.suggestions.length)
    rewrites.append(
      node("p", "No evidence-backed rewrite was identified.", "empty-copy"),
    );
  byId("skills").replaceChildren(
    ...Object.entries(report.skills).map(([group, values]) => {
      const card = node("div");
      card.append(
        node("h3", group.charAt(0).toUpperCase() + group.slice(1)),
        chips(values),
      );
      return card;
    }),
  );
  byId("structure").replaceChildren(...notes.map((note) => node("li", note)));
  byId("ats").replaceChildren(
    ...(report.ats_issues.length
      ? report.ats_issues
      : ["No basic ATS issues were flagged."]
    ).map((note) => node("li", note)),
  );
  results.hidden = false;
  byId("results-title").focus({ preventScroll: true });
  results.scrollIntoView({ block: "start" });
}
async function review(path, data, box) {
  if (pending) return;
  busy(true);
  say(box, "Analyzing the resume…");
  say(reportStatus, "");
  try {
    const response = await api(path, { method: "POST", body: data });
    const report = await response.json();
    const old = current;
    current = report.id;
    if (old && old !== current) {
      try {
        await api(`/api/report/${old}`, {
          method: "DELETE",
          signal: AbortSignal.timeout(5000),
        });
      } catch (error) {
        if (error.status !== 404)
          say(
            reportStatus,
            "The previous report could not be deleted. It will expire automatically.",
            true,
          );
      }
    }
    render(
      report,
      response.headers.get("X-Report-Mode"),
      headerArray(response, "X-Report-Warnings"),
      headerArray(response, "X-Report-Structure"),
    );
    say(box, "Review ready.");
  } catch (error) {
    if (error.code === "scanned_pdf" && byId("ocr-option")) {
      byId("ocr-option").hidden = false;
      byId("ocr").focus();
    }
    say(
      box,
      error.name === "TimeoutError"
        ? "The review took too long. Please try again."
        : error.message,
      true,
    );
  } finally {
    busy(false);
  }
}
form.addEventListener("submit", (e) => {
  e.preventDefault();
  if (!file) {
    say(status, "Select a PDF or DOCX resume first.", true);
    byId("browse").focus();
    return;
  }
  const consent = byId("consent");
  const payload = new FormData(form);
  if (consent) payload.set("ai_consent", consent.checked ? "1" : "0");
  payload.set("file", file, file.name);
  review("/api/evaluate", payload, status);
});
document
  .querySelectorAll("[data-sample]")
  .forEach((button) =>
    button.addEventListener("click", () =>
      review(`/api/demo/${button.dataset.sample}`, undefined, demoStatus),
    ),
  );
byId("export").addEventListener("click", async () => {
  if (pending || !current) return;
  busy(true);
  say(reportStatus, "Preparing your PDF…");
  try {
    const response = await api(`/api/report/${current}/pdf`);
    const href = URL.createObjectURL(await response.blob());
    const link = node("a");
    link.href = href;
    link.download = "resume-evaluation.pdf";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(href), 2000);
    say(reportStatus, "PDF ready. Check your downloads.");
  } catch (error) {
    say(reportStatus, error.message, true);
  } finally {
    busy(false);
  }
});
byId("delete").addEventListener("click", async () => {
  if (pending || !current) return;
  busy(true);
  say(reportStatus, "Deleting the report…");
  try {
    await api(`/api/report/${current}`, { method: "DELETE" }).catch((error) => {
      if (error.status !== 404) throw error;
    });
    current = null;
    results.hidden = true;
    for (const id of [
      "warnings",
      "rewrites",
      "skills",
      "structure",
      "ats",
      "jd-result",
      "score-value",
      "score-values",
      "radar",
    ])
      byId(id).replaceChildren();
    select(null);
    file = null;
    fileInput.value = "";
    byId("file-name").textContent = "Drag & drop your resume";
    if (byId("ocr-option")) byId("ocr-option").hidden = true;
    jobDescription.value = "";
    byId("jd-count").textContent = "0 / 8,000";
    if (byId("consent")) byId("consent").checked = false;
    say(demoStatus, "");
    say(
      status,
      "Report removed from the server. Exported copies are unchanged.",
    );
    busy(false);
    byId("browse").focus();
    byId("workspace").scrollIntoView({ block: "start" });
  } catch (error) {
    say(reportStatus, error.message, true);
  } finally {
    busy(false);
  }
});
