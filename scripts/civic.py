#!/usr/bin/env python3
"""Sidebar, county directory (/directory/) and KORA request generator (/kora/).

The directory comes from data/directory.json. The KORA page is static HTML plus
js/kora.js, which builds the request text in the browser. Nothing is stored or sent.
"""
from __future__ import annotations

import json
from html import escape
from typing import Callable

from common import DATA, asset_url, long_date, public_url

STATUTE = "https://ksrevisor.gov/statutes/chapters/ch45/045_002_{:04d}.html"


def ksa(section: int, sub: str = "") -> str:
    return f'<a href="{STATUTE.format(section)}" rel="external">K.S.A. 45-{200 + section}{sub}</a>'


def load_directory() -> dict:
    return json.loads((DATA / "directory.json").read_text(encoding="utf-8"))


FB_ICON = ('<svg class="fb-icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">'
           '<path fill="currentColor" d="M24 12.07C24 5.4 18.63 0 12 0S0 5.4 0 12.07C0 18.1 4.39 23.1 10.13 24v-8.44H7.08v-3.49h3.05V9.41'
           'c0-3.02 1.79-4.69 4.53-4.69 1.31 0 2.69.24 2.69.24v2.97h-1.52c-1.49 0-1.96.93-1.96 1.89v2.25h3.33l-.53 3.49h-2.8V24'
           'C19.61 23.1 24 18.1 24 12.07z"/></svg>')
STRIP_MARKER = "<!--related-strip-->"


def _related(config: dict) -> list[dict]:
    return [r for r in (config.get("related") or []) if r.get("url")]


def related_strip_html(config: dict) -> str:
    """Compact Related pages strip, shown near the top of the content on narrow screens."""
    links = "".join(
        f'<a href="{escape(r["url"])}" rel="external">{FB_ICON if r["url"].startswith("https://www.facebook.com/") else ""}<span>{escape(r["label"])}</span></a>'
        for r in _related(config)
    )
    title = escape((config.get("sidebar") or {}).get("relatedTitle") or "Related pages")
    return f'<div class="related-strip" role="navigation" aria-label="{title}"><strong>{title}</strong>{links}</div>'


def sidebar_html(config: dict) -> str:
    side = config.get("sidebar") or {}
    u = lambda rel: escape(public_url(rel, config))  # noqa: E731
    related = "".join(
        f'<li><a href="{escape(r["url"])}" rel="external">{FB_ICON if r["url"].startswith("https://www.facebook.com/") else ""}<span>{escape(r["label"])}</span></a>'
        + (f'<small>{escape(r["blurb"])}</small>' if r.get("blurb") else "") + "</li>"
        for r in _related(config)
    )
    socials = "".join(
        f'<li><a href="{escape(s["url"])}" rel="me external">{escape(s.get("followLabel") or s.get("label") or "Follow")}</a></li>'
        for s in (config.get("socials") or []) if s.get("url")
    )
    contact = config.get("contactEmail")
    if contact:
        socials += f'<li><a href="mailto:{escape(contact)}">{escape(contact)}</a></li>'
    socials += f'<li><a href="{u("feed.xml")}">Atom feed</a></li>'
    quick = "".join(
        f'<li><a href="{u(q["path"])}">{escape(q["label"])}</a></li>' for q in side.get("quickLinks") or []
    )
    return f"""
    <aside class="sidebar" aria-label="Related pages and quick links">
      <section class="side-block side-related" id="related-pages">
        <h2>{FB_ICON}{escape(side.get("relatedTitle") or "Related pages")}</h2>
        <ul>{related}</ul>
      </section>
      <section class="side-block">
        <h2>{escape(side.get("followTitle") or config["name"])}</h2>
        <ul>{socials}</ul>
      </section>
      <section class="side-block">
        <h2>{escape(side.get("quickTitle") or "Quick links")}</h2>
        <ul>{quick}</ul>
      </section>
    </aside>"""


def kora_role(c: dict) -> str:
    return {
        "custodian": "<strong>Default KORA recipient</strong> (Freedom of Information Officer)",
        "office": "Records of this office",
        "via-clerk": "Send through the County Clerk",
    }.get(c.get("kora"), "")


def build_directory(config: dict, write: Callable, html_page: Callable) -> None:
    d = load_directory()
    u = lambda rel: escape(rel if rel.startswith("http") else public_url(rel, config))  # noqa: E731
    rows = []
    for c in d["contacts"]:
        if c.get("email"):
            email = f'<a href="mailto:{escape(c["email"])}">{escape(c["email"])}</a>'
        elif c.get("contactForm"):
            email = f'<span class="muted">No published address</span><br><a href="{u(c["contactForm"])}" rel="external">Contact page</a>'
        else:
            email = '<span class="muted">Not published</span>'
        status = ('<span class="badge ok">Verified</span>' if c.get("verified") else
                  '<span class="badge">No email listed</span>' if not c.get("email") else
                  '<span class="badge warn">From county correspondence</span>')
        sources = "; ".join(f'<a href="{u(s["url"])}" rel="external">{escape(s["label"])}</a>' for s in c.get("sources") or [])
        ksrc = c.get("koraSource")
        kora_src = f' (<a href="{u(ksrc["url"])}" rel="external">{escape(ksrc["label"])}</a>)' if ksrc else ""
        rows.append(
            f'<tr id="{escape(c["id"])}"><td><strong>{escape(c["office"])}</strong><br>{escape(c["name"])}<br><span class="muted">{escape(c["title"])}</span></td>'
            f'<td>{email}<br><span class="muted">{escape(c.get("phone") or "")}</span></td>'
            f'<td>{status}<div class="dir-src">{sources}</div></td>'
            f'<td>{kora_role(c)}<div class="dir-note">{escape(c.get("koraNote") or "")}{kora_src}</div></td></tr>'
        )
    body = f"""
  <main>
    <div class="wrap">
      <p class="kicker">Gray County, Kansas</p>
      <h1>County directory</h1>
      <p>Official Gray County offices that keep public records, with their published email addresses. To ask for records under the Kansas Open Records Act, start with the <strong>County Clerk</strong>, who is the county's Freedom of Information Officer. You can also write directly to the office that keeps the records. The <a href="{u('kora/')}">KORA request generator</a> fills in the recipient for you.</p>
      <p class="muted">Last verified: {escape(long_date(d["lastVerified"]))}. Each address was checked against a public page, either on grayco.org or on a state or professional association directory. Offices with no published email link to the county's contact page instead. Mailing address for all offices: 300 S. Main Street, P.O. Box 487, Cimarron, KS 67835.</p>
      <div class="table-scroll">
      <table class="dir-table">
        <thead><tr><th>Office and official</th><th>Email and phone</th><th>Verification</th><th>KORA requests</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
      </div>
      <p class="callout">This list covers county offices only. School districts, cities and state agencies have their own records custodians. If you see an out-of-date entry, please tell us at <a href="mailto:{escape(config.get("contactEmail") or "")}">{escape(config.get("contactEmail") or "")}</a>.</p>
    </div>
  </main>
"""
    write(DATA.parent / "directory" / "index.html", html_page(
        config, "County directory", body,
        description="Official Gray County, Kansas offices and email addresses, including who receives Kansas Open Records Act requests.",
        path="directory/index.html",
    ))


def build_kora(config: dict, write: Callable, html_page: Callable) -> None:
    d = load_directory()
    u = lambda rel: escape(public_url(rel, config))  # noqa: E731
    recipients = [
        {"id": c["id"], "office": c["office"], "mailOffice": c.get("mailOffice") or c["office"], "name": c["name"], "title": c["title"], "email": c.get("email") or "",
         "default": c.get("kora") == "custodian"}
        for c in d["contacts"] if c.get("kora") in ("custodian", "office")
    ]
    options = "".join(
        f'<option value="{escape(r["id"])}"{" selected" if r["default"] else ""}>{escape(r["office"])} — {escape(r["name"])}'
        f'{"" if r["email"] else " (no published email)"}</option>'
        for r in recipients
    )
    data = json.dumps({"recipients": recipients, "address": "300 S. Main Street, P.O. Box 487, Cimarron, KS 67835"},
                      ensure_ascii=False).replace("</", "<\\/")
    body = f"""
  <main>
    <div class="wrap kora">
      <p class="kicker">Kansas Open Records Act</p>
      <h1>KORA request generator</h1>
      <p><a href="counties.html">Find county and district court forms, email addresses and procedures for 17 Kansas counties</a></p>
      <p class="notice"><a href="{u('projects/')}">Project reviews and request log</a> · Choose records across Kansas projects and draft a separate request for each office.</p>
      <p>Fill in the form to get a ready-to-send open records request to a Gray County office. Then open it in your own email app, copy it, or download it. <strong>Everything stays in your browser.</strong> Nothing you type is stored or sent anywhere by this site.</p>

      <section class="kora-explainer" id="what-is-kora">
        <h2>What is KORA?</h2>
        <ul>
          <li>The Kansas Open Records Act ({ksa(15)} through 45-223) says public records are open for inspection by <strong>any person</strong> unless a law closes them, and the act is to be "liberally construed" to promote that policy ({ksa(16)}).</li>
          <li>It covers public agencies: the state and its counties, cities, school districts and other political or taxing subdivisions, their offices, and other entities supported by public funds ({ksa(17)}). A "public record" is any recorded information, regardless of form, kept by an agency or by an officer or employee in their official duties. That includes email.</li>
          <li><strong>You don't need to give a reason.</strong> An agency may ask for a written request and for your name and address, but it can't require a particular form, and it can't deny a request over a technicality unless it is impossible to tell which records you want ({ksa(20, "(b)")}).</li>
          <li><strong>Three business days.</strong> The agency has to act on a request as soon as possible, and no later than the end of the third business day after receiving it. If it needs more time, it must explain why and give the earliest date the records will be available ({ksa(18, "(d)")}).</li>
          <li><strong>Fees may apply.</strong> Fees can't exceed the actual cost, including staff time, and the agency may ask for payment in advance ({ksa(18, "(f)")}, {ksa(19)}). You can ask for an itemized statement of costs ({ksa(19, "(c)(4)")}). The Gray County Clerk's page lists copies at $1.00 per page.</li>
          <li><strong>Exemptions.</strong> Some records are closed, such as personnel files, medical records, attorney-client privileged material, and notes or preliminary drafts ({ksa(21)}). If a record is only partly closed, the rest must be released ({ksa(21, "(d)")}). If you are denied, you can ask for a written statement that cites the specific law ({ksa(18, "(d)")}).</li>
        </ul>
      </section>

      <section class="kora-explainer" id="how">
        <h2>How a request is put together</h2>
        <ol>
          <li><strong>Who to send it to.</strong> Send it to the office that keeps the records, or to the County Clerk, who is Gray County's Freedom of Information Officer. If you send it to the wrong person, they must tell you who the custodian is ({ksa(18, "(c)")}). See the <a href="{u('directory/')}">county directory</a>.</li>
          <li><strong>Identification.</strong> Your name and a way to reach you, such as an email or mailing address.</li>
          <li><strong>A specific description.</strong> Say what the records are: the type of document, the subject, the people or offices involved, and any names, file numbers, resolution numbers or meeting dates you know.</li>
          <li><strong>The date range.</strong> A start and an end date keep the search small and cheaper.</li>
          <li><strong>The format.</strong> Ask for electronic copies, such as PDF or the file's original format, if that works for you.</li>
          <li><strong>A fee limit.</strong> Ask for an estimate before work that would cost more than an amount you choose.</li>
          <li><strong>The response deadline.</strong> Mention the three-business-day rule in K.S.A. 45-218(d).</li>
          <li><strong>The exemption if denied.</strong> Ask that any denial cite the specific provision of law, and that releasable parts be provided.</li>
        </ol>
        <p><strong>Tips:</strong> One clear subject per request works best. "All emails about roads" is too broad. "Emails between the Public Works Administrator and the county engineer about the X Road bridge, January–March 2026" can be answered quickly. If you already know a record exists, for example a resolution or agreement named in the minutes, name it. The <a href="{u('book/')}">Minutes Book</a> and the <a href="{u('resolutions/')}">resolutions index</a> can help you find those names and dates.</p>
      </section>

      <section class="kora-form-wrap" id="generator">
        <h2>Build your request</h2>
        <form id="kora-form" class="kora-form" autocomplete="off" onsubmit="return false">
          <label>Send to
            <select name="recipient" id="kora-recipient">{options}</select>
          </label>
          <p class="muted" id="kora-recipient-note"></p>
          <label>Your name <span class="req">(required)</span>
            <input name="name" required placeholder="First and last name">
          </label>
          <label>Your contact information <span class="muted">(optional: email, phone, or mailing address)</span>
            <textarea name="contact" rows="2" placeholder="Where the office can reach you"></textarea>
          </label>
          <label>Subject line <span class="muted">(a few words)</span>
            <input name="subject" placeholder="e.g., Road use agreements">
          </label>
          <label>Records you are requesting <span class="req">(required)</span>
            <textarea name="records" rows="6" required placeholder="Describe the records as specifically as you can. One item per line works well."></textarea>
          </label>
          <div class="kora-row">
            <label>From <input type="date" name="from"></label>
            <label>Through <input type="date" name="to"><span class="muted">Leave blank for "the date of your response"</span></label>
          </div>
          <label>Preferred format
            <select name="format">
              <option value="electronic copies (PDF or the records' native electronic format), sent by email or as a download link" selected>Electronic copies (PDF or native format)</option>
              <option value="electronic copies in searchable PDF">Searchable PDF</option>
              <option value="paper copies">Paper copies</option>
              <option value="an opportunity to inspect the records in person before choosing copies">Inspect in person first</option>
            </select>
          </label>
          <label>Ask for an estimate before fees above ($)
            <input type="number" name="fee" min="0" step="1" value="25">
          </label>
          <div class="kora-actions">
            <a class="btn" id="kora-mailto" href="#">Open in my email app</a>
            <button type="button" class="btn secondary" id="kora-copy">Copy text</button>
            <button type="button" class="btn secondary" id="kora-download">Download .txt</button>
            <span class="muted" id="kora-status" role="status"></span>
          </div>
        </form>
        <h3>Your request</h3>
        <textarea id="kora-output" class="kora-output" rows="24" readonly aria-label="Generated request text"></textarea>
      </section>

      <p class="callout"><strong>Not legal advice.</strong> This tool is a convenience for members of the public, based on the text of K.S.A. 45-215 through 45-223 as published by the Kansas Office of Revisor of Statutes. Gray County Watch is not a law firm. Read the statutes, or ask an attorney or the Kansas Attorney General's office, if you have questions about your rights. Check the directory before you send. Offices and addresses change.</p>
    </div>
  </main>
  <script type="application/json" id="kora-data">{data}</script>
  <script src="{escape(asset_url('js/kora.js', config))}"></script>
"""
    write(DATA.parent / "kora" / "index.html", html_page(
        config, "KORA request generator", body,
        description="Write a Kansas Open Records Act request to a Gray County office in your browser. Nothing is stored or sent.",
        path="kora/index.html",
    ))
