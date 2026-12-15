/* KORA request generator: builds the request text in the browser.
   Nothing is stored or sent; the mailto link opens the visitor's own email app. */
(function () {
  var form = document.getElementById("kora-form");
  if (!form) return;
  var data = JSON.parse(document.getElementById("kora-data").textContent);
  var out = document.getElementById("kora-output");
  var mail = document.getElementById("kora-mailto");
  var status = document.getElementById("kora-status");
  var note = document.getElementById("kora-recipient-note");

  function val(name) { var el = form.elements[name]; return el ? String(el.value || "").trim() : ""; }
  function recipient() {
    var id = val("recipient");
    for (var i = 0; i < data.recipients.length; i++) if (data.recipients[i].id === id) return data.recipients[i];
    return data.recipients[0];
  }
  function niceDate(iso) {
    if (!iso) return "";
    var p = iso.split("-");
    var d = new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
    return d.toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  }
  function today() {
    return new Date().toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" });
  }

  function subjectLine() {
    var s = val("subject");
    return "Kansas Open Records Act request" + (s ? " — " + s : "");
  }

  function build() {
    var r = recipient();
    var name = val("name") || "[Your name]";
    var contact = val("contact");
    var records = val("records") || "[Describe the records you are requesting]";
    var from = niceDate(val("from")), to = niceDate(val("to"));
    var range = from ? from + " through " + (to || "the date of your response")
                     : (to ? "any date through " + to : "");
    var fee = val("fee");
    var format = val("format");
    var lines = [];
    lines.push(today(), "");
    lines.push("To: " + r.name + ", " + r.title);
    lines.push((r.mailOffice || r.office) + ", Gray County, Kansas");
    lines.push(data.address);
    if (r.email) lines.push(r.email);
    lines.push("", "Re: " + subjectLine() + " (K.S.A. 45-215 et seq.)", "");
    lines.push("Dear " + (r.name.indexOf(",") === -1 ? r.name : "County officials") + ":", "");
    lines.push("I'm writing with a request under the Kansas Open Records Act (KORA), K.S.A. 45-215 et seq. I request to inspect and obtain copies of the following records:", "");
    records.split(/\n+/).forEach(function (item, i, all) {
      item = item.trim();
      if (item) lines.push(all.length > 1 ? (i + 1) + ". " + item.replace(/^\d+[.)]\s*/, "") : item);
    });
    lines.push("");
    if (range) lines.push("Period: " + range + ".", "");
    lines.push("\"Records\" has the meaning given in K.S.A. 45-217: recorded information, regardless of form, characteristics or location, made, maintained or kept by or in the possession of the County or any of its officers or employees in their official duties. This includes email, letters, memoranda and attachments.", "");
    lines.push("Delivery, fees, and timing", "");
    lines.push("1. Format. If it's workable on your end, I'd prefer " + format + ". For anything that exists only on paper, I'm happy to inspect it in person.");
    lines.push("2. Fees. If fulfilling this request will involve fees under K.S.A. 45-219, please send me an estimate first, with a rough breakdown of staff time and any copy or export cost." +
      (fee !== "" ? " If it will run over $" + fee + ", please let me know before you begin, and I'll narrow the request." : "") +
      " I also request an itemized statement of any costs charged (K.S.A. 45-219(c)(4)).");
    lines.push("3. In stages is fine. If some records are easy to pull and others take longer, please send what's ready and tell me roughly when the rest will follow.");
    lines.push("4. Denials and redactions. If any record or part of a record is withheld, please identify it and provide a written statement of the grounds for denial that cites the specific provision of law relied on, as K.S.A. 45-218(d) provides. Where only part of a record is exempt, please release the rest, as K.S.A. 45-221(d) requires.");
    lines.push("");
    lines.push("K.S.A. 45-218(d) requires that a request be acted on as soon as possible, and no later than the end of the third business day after it is received. If access can't be granted by then, please tell me the reason for the delay and the earliest date the records will be available.", "");
    lines.push("If any part of this request belongs to another office, please tell me the name and location of the right custodian (K.S.A. 45-218(c)), or pass the request along to them.", "");
    lines.push("Thank you for your help. I know records requests add to a full workload, and I appreciate it." + (contact ? " Please send the estimate and any questions to me at the contact information below." : " Please reply with the estimate and any questions."), "");
    lines.push("Respectfully,", "", name);
    if (contact) contact.split(/\n+/).forEach(function (c) { if (c.trim()) lines.push(c.trim()); });
    return lines.join("\n");
  }

  function update() {
    var r = recipient();
    var text = build();
    out.value = text;
    note.textContent = r.email ? "Email: " + r.email
      : "This office has no published email address. Copy or download the request and deliver it by mail or in person, or send it to the County Clerk.";
    var href = "mailto:" + (r.email ? r.email : "") +
      "?subject=" + encodeURIComponent(subjectLine()) + "&body=" + encodeURIComponent(text);
    mail.setAttribute("href", href);
  }

  form.addEventListener("input", update);
  form.addEventListener("change", update);
  mail.addEventListener("click", function (e) {
    if (!val("name") || !val("records")) {
      e.preventDefault();
      status.textContent = "Please add your name and the records you want first.";
    }
  });
  document.getElementById("kora-copy").addEventListener("click", function () {
    var text = out.value;
    function done() { status.textContent = "Copied."; }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { out.select(); document.execCommand("copy"); done(); });
    } else { out.select(); document.execCommand("copy"); done(); }
  });
  document.getElementById("kora-download").addEventListener("click", function () {
    var blob = new Blob([out.value.replace(/\n/g, "\r\n")], { type: "text/plain;charset=utf-8" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "kora-request-" + recipient().id + ".txt";
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    status.textContent = "Downloaded.";
  });
  // Only fixed, editable prompts. Never interpolate visitor data from a link.
  var prompts = {
    agreements: ["county-clerk", "Development agreements",
      "Executed contribution, payment in lieu of tax and development agreements for [project], including amendments, exhibits, payment schedules and conditions that change or end payments."],
    assessment: ["appraiser", "Project assessment records",
      "Public appraisal records for [project or parcels] for [tax year], showing tax units, classifications, assessed values, exempt amounts and any exemption orders held by this office."],
    receipts: ["treasurer", "Project receipts and distributions",
      "Existing receipts and distribution reports for [project or parcels] for [tax year] showing property tax amounts collected, refunds and distributions by taxing body, and any separately recorded contributions."]
  };
  var key = new URLSearchParams(window.location.search).get("template");
  if (Object.prototype.hasOwnProperty.call(prompts, key) && !val("records") && !val("subject")) {
    var preset = prompts[key];
    form.elements.recipient.value = preset[0];
    form.elements.subject.value = preset[1];
    form.elements.records.value = preset[2];
  }
  update();
})();
