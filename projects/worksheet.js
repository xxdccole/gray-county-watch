// The worksheet never loads URLs from notes or merges a file into published data.
(() => {
  'use strict';
  const topics = [
    ["Core review", [
      ["C01", "Project and alternatives", "What exactly changes, where and for how long?"],
      ["C02", "Authority and decisions", "Who can approve, condition, inspect or stop each part of the project?"],
      ["C03", "Timing and public process", "What starts each deadline, and who gets notice or a chance to respond?"],
      ["C04", "Site control and access rights", "Does the applicant control every location it needs to build, operate and repair the project?"],
      ["C05", "Without the project", "What is likely to happen here if the proposal does not proceed?"],
      ["C06", "Neighbors and compatibility", "How would existing activities affect new users, and how would the project affect its neighbors?"],
      ["C07", "Access and travel", "Can people, deliveries and emergency responders still reach affected places safely?"],
      ["C08", "Water, utilities and services", "Which shared systems gain demand, and how much capacity remains at the busiest time?"],
      ["C09", "Site and environmental risks", "Which site conditions or off-site impacts need a separate technical or permit review?"],
      ["C10", "Safety and emergencies", "How could a failure affect workers, neighbors or public services during any phase?"],
      ["C11", "Construction and disruptions", "How will residents reach their homes and businesses keep operating during construction, shutdowns or a phased opening?"],
      ["C12", "Local economic change", "Who receives the benefits and who bears the costs compared with the baseline?"],
      ["C13", "Public costs and revenues", "What is the change in public finances over construction, operation and closure?"],
      ["C14", "Binding commitments", "Which assurances can be enforced, by whom and against which owner?"],
      ["C15", "Retirement and long-term responsibility", "What happens if a phase stalls, ownership changes or only part of the site closes?"],
      ["C16", "Effects after compliance", "If all binding requirements are met, which costs, benefits and restrictions remain?"],
    ]],
    ["Discretionary zoning · Golden factors", [
      ["Z01", "Neighborhood character", "What defines this area, and what evidence supports the study boundary?"],
      ["Z02", "Nearby zoning and uses", "What do neighboring districts allow, and what activities actually occur there?"],
      ["Z03", "Suitability under current restrictions", "Can the site reasonably support the uses allowed today?"],
      ["Z04", "Impact of changing restrictions", "How could removing or changing the restriction harm nearby property?"],
      ["Z05", "Time vacant as zoned", "For how long has the property been vacant under its current zoning, and why?"],
      ["Z06", "Public gain and owner hardship", "What public benefit comes from retaining the restriction, and what hardship does it impose on the owner?"],
      ["Z07", "Staff recommendations", "What do planning, engineering and other professional reviewers recommend?"],
      ["Z08", "Plan consistency", "How does the change fit the adopted comprehensive plan and applicable local standards?"],
    ]],
    ["Plats and public improvements", [
      ["P01", "Platting and legal lots", "Does the project require a subdivision plat, replat, lot split or other recorded instrument?"],
      ["P02", "Public improvement review", "Does a utility, public building, street or other improvement require a plan review?"],
      ["P03", "Dedications and maintenance", "Who accepts the land and who assumes responsibility for the infrastructure?"],
    ]],
    ["Housing and neighborhoods", [
      ["H01", "By-right housing", "Does this housing proposal qualify for Kansas by-right review?"],
      ["H02", "Housing choice and displacement", "Who can afford, access and remain in the homes when each phase opens?"],
      ["H03", "Neighborhood operations", "Can ordinary daily access and shared facilities work through buildout?"],
    ]],
    ["Commerce, institutions and events", [
      ["B01", "Occupancy and public access", "Which use, occupancy, licensing, accessibility and life safety standards apply?"],
      ["B02", "Peak use and special populations", "What happens at shift change, dismissal, visiting hours or a sold-out event?"],
      ["B03", "Hours and nearby uses", "How will customers, employees, outdoor operations or late events affect neighbors?"],
    ]],
    ["Reuse, demolition and contamination", [
      ["R01", "Site history and old hazards", "Could previous activity expose new users or block construction?"],
      ["R02", "Demolition and occupied work", "How will hazardous materials and disruptions be handled while people remain nearby?"],
    ]],
    ["Transportation and freight", [
      ["T01", "Road and rail authority", "Who permits each entrance, crossing, utility placement and temporary closure?"],
      ["T02", "Safety at intersections", "What sight distance, stopping distance and crossing time are actually available?"],
      ["T03", "Heavy loads and repair", "Can roads, bridges, ditches and local operations handle peak deliveries and future upkeep?"],
    ]],
    ["Excavation and buried networks", [
      ["U01", "Locates and private lines", "Which facilities need a locate before work, and who finds private or unmapped lines?"],
      ["U02", "Kansas 811 obligations", "Who maintains Kansas 811 membership, coverage, contacts and locate service through ownership changes?"],
      ["U03", "Added locate workload", "Will additional Kansas 811 tickets exceed the capacity of the call center, operators or field crews?"],
      ["U04", "Cover and crossing access", "Will buried infrastructure remain protected during normal work, erosion or future grade changes?"],
    ]],
    ["Water and wastewater", [
      ["W01", "Water supply and rights", "Is the proposed source physically reliable and legally available in a dry year?"],
      ["W02", "Wastewater and reuse", "Where will sanitary sewage, process water, brine, cooling water or pumped groundwater go?"],
    ]],
    ["Drainage, floodplains and waterways", [
      ["D01", "Runoff and drainage", "How do runoff volume, timing, velocity and flow paths change at each boundary?"],
      ["D02", "Floodplain, dam and wetland review", "Which distinct flood, stream, impoundment or fill approvals might be needed?"],
      ["D03", "Construction stormwater", "What area will be disturbed across the entire common plan of development?"],
    ]],
    ["Habitat, heritage and consultation", [
      ["N01", "Ecology and open space", "Could the footprint, corridor or timing affect habitat, species or public access?"],
      ["N02", "Historic and cultural sites", "Which preservation, consultation or discovery procedures apply?"],
    ]],
    ["Farms, ranches and livestock", [
      ["A01", "Farming and local authority", "Which practices predate this project, and what can each party continue lawfully?"],
      ["A02", "Spray passes and occupants", "Would people at a new workplace, home, path or easement interrupt covered spraying?"],
      ["A03", "Farm access and irrigation", "Can operators still move machinery, service a pump and operate a complete irrigation cycle?"],
      ["A04", "Feedlots and seasonal work", "Could odors, livestock traffic, dust, burning or a new occupied building constrain either use?"],
    ]],
    ["Airspace and visibility", [
      ["V01", "Airport and crane screening", "What do actual elevations and runway distances show for permanent and temporary structures?"],
      ["V02", "Aerial work and glare", "Can pilots make approaches, turns and field-edge pull-ups, and can drivers see safely?"],
    ]],
    ["Electric lines and substations", [
      ["E01", "Line classification and routing", "Which route, ownership, notice and wire safety rules cover each segment?"],
      ["E02", "Clearance through the seasons", "Can equipment, traffic and maintenance work stay clear as conductors heat, swing, ice or fail?"],
      ["E03", "Induction and ground faults", "Could fences, pivots, gates, vehicles, pipes or parallel circuits expose people or animals to voltage?"],
    ]],
    ["Generation, storage and large loads", [
      ["G01", "Resource demand and grid effects", "Can the electrical system serve or accept the project under normal and peak conditions?"],
      ["G02", "Technology-specific impacts", "What operating limits follow from the technology and its actual location?"],
    ]],
    ["Industry, air emissions and process hazards", [
      ["I01", "Air, noise and vibration", "How do startup, shutdown, upset and continuous operations affect air and sound nearby?"],
      ["I02", "Hazards, fires and response", "Which releases, fires or equipment failures could extend outside the site?"],
      ["I03", "Workplace and neighbor claims", "How will both operators manage a risk that originates across a property boundary?"],
    ]],
    ["Mining, oil, gas and pipelines", [
      ["M01", "Mineral rights and legacy hazards", "Who holds surface and mineral rights, and what existing hazards remain?"],
      ["M02", "Extraction and reclamation", "How would blasting, hauling, dewatering and phased reclamation affect adjacent land?"],
      ["M03", "Pipelines and crossings", "What fluid, pressure, failure path or access restriction matters at each crossing?"],
    ]],
    ["Solid and hazardous waste", [
      ["S01", "Materials and destinations", "Which waste streams and volumes will the site accept, generate, store or ship?"],
      ["S02", "Containment and aftercare", "What could migrate from the site in operation or after closure?"],
    ]],
    ["Telecom and wireless", [
      ["L01", "Wireless process", "What kind of facility or modification is proposed, and which approvals and timelines apply?"],
      ["L02", "Network continuity and removal", "Could work disrupt existing services, emergency communications or other pole users?"],
    ]],
    ["Public finance and incentives", [
      ["F01", "Incentive authority", "Which financing tools, exemptions or public commitments are actually proposed?"],
      ["F02", "Net benefit and performance", "Does the proposal still improve public finances if growth falls short or the project closes early?"],
    ]],
  ];
  const prompts = new Map(topics.flatMap(([, items]) => items.map(([id, title, question]) => [id, {title, question}])));
  const statuses = ['Open', 'Under review', 'Documented', 'Not applicable'];
  const schema = 'gcw-review-v1';
  const limit = 2000000;
  function blank() { return {schema, name: '', county: '', items: []}; }
  function finding(topic = '') {
    return {
      topic, title: prompts.get(topic)?.title || '', state: statuses[0], found: '', source: '',
      need: '', from: '', custodian: '', officeName: '', text: ''
    };
  }
  function copyProject(project, issues) {
    const review = blank();
    review.name = project.name;
    review.county = project.county;
    for (const issue of issues.filter(r => r.id.startsWith(project.id + '-'))) {
      const code = issue.id.slice(project.id.length + 1);
      const row = finding(prompts.has(code) ? code : '');
      row.title = issue.title;
      row.found = issue.found || '';
      row.need = issue.need || '';
      row.source = issue.refs.map(ref => [ref.label, ref.url].filter(Boolean).join(' · ')).join('\n');
      review.items.push(row);
    }
    return review;
  }
  function validDate(value) {
    const date = new Date(value + 'T00:00:00Z');
    return /^\d{4}-\d\d-\d\d$/.test(value) && !isNaN(date.getTime()) &&
      date.toISOString().slice(0, 10) === value && value.slice(0, 4) !== '0000';
  }
  function readReview(serialized, offices) {
    const raw = JSON.parse(serialized);
    function check(ok) { if (!ok) throw new Error('Invalid worksheet'); }
    function field(val, max = 12000) {
      check(typeof val === 'string' && val.length <= max && !val.includes('\0'));
      if (max <= 200) check(!/[\r\n]/.test(val));
      return val;
    }
    check(raw?.schema === schema && Array.isArray(raw.items) && raw.items.length <= 150);
    const review = blank();
    review.name = field(raw.name, 160);
    review.county = field(raw.county, 160);
    for (const item of raw.items) {
      const row = finding();
      for (const k of Object.keys(row)) {
        row[k] = field(item[k], ['title','officeName'].includes(k) ? 180 : 12000);
      }
      check(!row.topic || prompts.has(row.topic));
      check(statuses.includes(row.state));
      check(!row.from || validDate(row.from));
      check(!row.custodian || row.custodian === 'other' || offices.some(o => o.id === row.custodian));
      review.items.push(row);
    }
    return review;
  }
  function element(tag, text, klass) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (klass) el.className = klass;
    return el;
  }
  function button(label, click, klass = '') {
    const b = element('button', label, klass);
    b.type = 'button';
    b.addEventListener('click', click);
    return b;
  }
  function field(label, control, hint) {
    const wrap = element('label', '', 'ws-field');
    control.setAttribute('aria-label', label);
    wrap.append(element('span', label), control);
    if (hint) wrap.append(element('small', hint));
    return wrap;
  }
  function input(record, key, placeholder, rows = 0, max = 180) {
    const control = element(rows ? 'textarea' : 'input');
    control.autocomplete = 'off';
    control.placeholder = placeholder;
    if (rows) control.rows = rows;
    control.maxLength = rows ? 12000 : max;
    control.value = record[key];
    control.addEventListener('input', () => { record[key] = control.value; });
    return control;
  }
  function select(options, value = '') {
    const el = element('select');
    for (const [id, title] of options) el.add(new Option(title, id));
    el.value = value;
    return el;
  }
  function pair(...children) {
    const row = element('div', '', 'ws-pair');
    row.append(...children);
    return row;
  }
  window.mountWorksheet = function(root, {issues, projects, offices, addRecord}) {
    let review = blank(), active = 0;
    const app = element('div', '', 'ws');
    const body = element('div', '', 'ws-body');
    const editor = element('div', '', 'ws-editor');
    const tools = element('div', '', 'ws-tools');
    const message = element('div', '', 'ws-status');
    message.setAttribute('role', 'status');
    function replace(next) {
      if ((review.name || review.county || review.items.length) &&
          !window.confirm('Replace this local worksheet? Download a copy first to keep your edits.')) return;
      review = next;
      active = 0;
      render();
      message.textContent = 'Worksheet ready. Your request selections are separate.';
    }
    const source = select([['', 'Blank project'], ...projects.map(p => [p.id, 'Copy ' + p.name])]);
    source.setAttribute('aria-label', 'Start from');
    const file = element('input');
    file.type = 'file';
    file.accept = '.json,application/json';
    file.hidden = true;
    file.addEventListener('change', async () => {
      const selected = file.files[0];
      if (!selected) return;
      file.value = '';
      if (selected.size > limit) {
        message.textContent = 'Choose a worksheet up to 2 MB.';
        return;
      }
      try {
        replace(readReview(await selected.text(), offices));
      } catch {
        message.textContent = 'This file could not be opened. Choose a JSON file saved here. Your current work is unchanged.';
      }
    });
    function save() {
      const data = JSON.stringify(review, null, 2);
      const blob = new Blob([data], {type: 'application/json'});
      if (blob.size > limit) {
        message.textContent = 'This worksheet exceeds 2 MB. Shorten the notes before saving.';
        return;
      }
      const link = element('a');
      link.href = URL.createObjectURL(blob);
      link.download = (review.name.toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 48) || 'project') + '-review.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
      message.textContent = 'Download requested. The file includes your notes, sources and proposed record descriptions.';
    }
    tools.append(source, button('Start review', () => {
      const project = projects.find(p => p.id === source.value);
      replace(project ? copyProject(project, issues) : blank());
    }), button('Open file', () => file.click()), file, button('Save review', save, 'primary'));
    app.append(element('h2', 'Your project review'),
      element('p', 'Start with a blank worksheet or copy a published analysis. Edits stay in this tab and disappear when it reloads. Save a JSON file to continue later or share privately.'),
      tools, message, body);
    root.replaceChildren(app);
    function render() {
      const category = select([['', 'Custom finding'], ...topics.map(([title], i) => [String(i), title])], '0');
      const prompt = element('select');
      const sample = element('p', '', 'ws-prompt');
      const custom = element('div', '', 'ws-topics');
      function preview() {
        sample.textContent = prompts.get(prompt.value)?.question || 'Choose a title and describe the evidence you need.';
      }
      function loadTopics() {
        const group = topics[category.value];
        prompt.replaceChildren();
        if (group) {
          for (const [id,title] of group[1]) prompt.add(new Option(id + ' · ' + title, id));
        } else prompt.add(new Option('Your own question', ''));
        prompt.disabled = !group;
        preview();
      }
      category.addEventListener('change', loadTopics);
      prompt.addEventListener('change', preview);
      loadTopics();
      const add = button('Add finding', () => {
        if (review.items.length >= 150) {
          sample.textContent = 'A worksheet holds up to 150 findings.';
          return;
        }
        review.items.push(finding(prompt.value));
        active = review.items.length - 1;
        showFinding();
        editor.querySelector('input').focus();
      });
      custom.append(element('h3', 'Choose a question'),
        pair(field('Topic', category), field('Question', prompt)), sample, add);
      body.replaceChildren(pair(
        field('Project name', input(review, 'name', 'Project or facility', 0, 160)),
        field('County or city', input(review, 'county', 'Kansas location', 0, 160))
      ), custom, editor);
      showFinding();
    }
    function showFinding() {
      editor.replaceChildren();
      const row = review.items[active];
      if (!row) return;
      const label = (r, i) => (i + 1) + '. ' + (r.title || 'Untitled') + ' · ' + r.state;
      const choose = select(review.items.map((r, i) => [String(i), label(r,i)]), String(active));
      choose.addEventListener('change', () => {
        active = Number(choose.value);
        showFinding();
        editor.querySelector('select').focus();
      });
      const title = input(row, 'title', 'Brief finding title');
      const state = select(statuses.map(s => [s, s]), row.state);
      title.addEventListener('input', () => { choose.options[active].text = label(row, active); });
      state.addEventListener('change', () => {
        row.state = state.value;
        choose.options[active].text = label(row, active);
      });
      const remove = button('Remove finding', () => {
        if (!window.confirm('Remove this finding and its notes? Existing request selections will stay in the builder.')) return;
        review.items.splice(active, 1);
        active = Math.max(0, active - 1);
        showFinding();
        (editor.querySelector('select') || body.querySelector('select')).focus();
      }, 'ws-remove');
      editor.append(field('Your findings (' + review.items.length + ')', choose),
        pair(field('Finding title', title), field('Evidence status', state)));
      if (row.topic) editor.append(element('p', row.topic + ' · ' + prompts.get(row.topic).question, 'ws-prompt'));
      editor.append(field('What the evidence shows', input(row, 'found', 'Include assumptions, effects on neighbors and any uncertainties.', 4)),
        field('Sources', input(row, 'source', 'Document name, date, section, page or public link', 2)),
        field('What remains open', input(row, 'need', 'Separate missing documents from field checks or future events.', 3)));
      const request = element('details', '', 'ws-request');
      request.append(element('summary', 'Request records for this finding'));
      const office = select([['', 'Choose an office'], ...offices.filter(o => o.id !== 'other').map(o => [o.id,o.name]),
        ['other','Another public office']], row.custodian);
      const officeName = input(row, 'officeName', 'Official name of agency or office');
      const other = field('Office name', officeName);
      other.hidden = row.custodian !== 'other';
      office.addEventListener('change', () => {
        row.custodian = office.value;
        other.hidden = row.custodian !== 'other';
      });
      const from = input(row, 'from', '');
      from.type = 'date';
      from.max = new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'}).format(new Date());
      const desc = input(row, 'text', 'Name the project, existing document, date range and any identifying number.', 3);
      const feedback = element('div', '', 'ws-status');
      feedback.setAttribute('role', 'status');
      const send = button('Add to request builder', () => {
        const name = review.name.trim();
        if (!name || !row.title.trim() || !row.custodian || (row.custodian === 'other' && !row.officeName.trim()) || !row.text.trim()) {
          feedback.textContent = 'Enter the project, title, office and records description.';
          return;
        }
        if (!validDate(row.from) || row.from > from.max) {
          feedback.textContent = 'Select a start date no later than today.';
          return;
        }
        const record = {project:name, title:row.title.trim(), text:row.text.trim(), from:row.from, custodian:row.custodian};
        if (row.custodian === 'other') record.officeName = row.officeName.trim();
        feedback.textContent = addRecord(record) ? 'Added to the builder. Nothing has been sent.' :
          'This selection was not added. Check for a duplicate in the builder.';
      }, 'primary');
      request.append(element('p', 'Ask for records the office already holds. Only the project, title, office, start date and description go into the builder.'),
        pair(field('Custodian', office),field('Records from', from)),other,field('Records description', desc),send,feedback);
      editor.append(request,remove);
    }
    render();
  };
})();
