// The worksheet never loads URLs from notes or merges a file into published data.
(() => {
  'use strict';
  const topics = [
    ["Consolidated criteria · answer gates first", [
      ["CF01", "Project and version lock (gate)", "Is there one dated layout, capacity, height, structure count and legal owner that every agreement, FAA filing and study matches?"],
      ["CF02", "Authority, process and deadlines (gate)", "Who can approve, condition, inspect, stop or appeal each part, and by what date?"],
      ["CF03", "No-development baseline (gate)", "What happens on this ground and to this county over the same years without the project?"],
      ["CF04", "Golden and plan findings (gate)", "Does the record support each zoning factor, including the owner's hardship if denied?"],
      ["CF30", "Construction review, inspection and acceptance (gate)", "Who checks the engineering, watches the work and signs that it may be energized, and are they qualified for each discipline?"],
      ["CF31", "Outside approvals and order of decisions (gate)", "Which federal and state approvals apply, and which county step waits for each one?"],
      ["CF32", "Property Rights and Eminent Domain History (gate)", "Which parcels need voluntary agreements, survey entry or compulsory rights for the site and connecting infrastructure? Who seeks each right, who benefits and what has each party done nationwide?"],
      ["CF05", "Farm operations next door (condition)", "Can spraying, burning, harvest, feeding and grazing continue unchanged with project crews present? If not, who moves and who pays?"],
      ["CF06", "Farm and emergency access (condition)", "Can machinery, pivots, deliveries and responders still move at harvest width and weight?"],
      ["CF07", "Aerial application (condition)", "How many acre-passes are lost, restricted or cost more, for host and nonhost fields separately?"],
      ["CF08", "GPS, RTK and radio (condition)", "Does fixed-solution performance at neighboring fields and survey control hold after energization?"],
      ["CF09", "Airspace, military and radar (gate)", "Does every structure have a current federal determination that matches the layout, or a signed statement that no notice is required?"],
      ["CF10", "Noise, glare, light, flicker and view at homes (condition)", "What reaches the nearest nonparticipating home, by day and by night, and what will residents see?"],
      ["CF11", "Contact voltage, induction and EMF (condition)", "Can a person or animal touch a hazardous voltage on a fence, pivot, gate or trough? Are field levels as modeled?"],
      ["CF12", "Line clearance and asset integrity (condition)", "Who owns each line, and is it built, inspected and repaired to code?"],
      ["CF13", "Fire start, spread and response (condition)", "Does the project change the chance of a fire, how far it runs, or what responders can safely do?"],
      ["CF14", "Livestock, crops and wildlife (condition)", "Can a change in animals, pollinators, birds or crops be told apart from weather and management?"],
      ["CF15", "Local heat (condition)", "Is air or soil temperature outside the fence measurably different from matched ground?"],
      ["CF16", "Materials, waste and contamination (condition)", "What could leave the site in operation, in a fire or after closure?"],
      ["CF17", "Roads, sight distance and dust (condition)", "Are roads returned to a measured condition, and are intersections and air clear throughout?"],
      ["CF18", "Buried lines and Kansas 811 (condition)", "Is every private line registered, locatable and protected for life?"],
      ["CF19", "Water supply and wells (condition)", "Is the source legal and reliable, and do neighboring wells hold?"],
      ["CF20", "Drainage, soil, weeds and heritage (condition)", "Do runoff, erosion, weeds and tumbleweeds stay at or below the baseline at each boundary?"],
      ["CF21", "Grid and load (gate)", "Is there an executed right to deliver or draw the claimed power?"],
      ["CF22", "County and school finances (gate)", "What is the change in public cash over construction, operation and closure?"],
      ["CF23", "Local economy and who gains (gate)", "Who receives and who pays, compared with the baseline, and is property value likely to change?"],
      ["CF24", "Liability and insurance (gate)", "For each foreseeable loss, who bears it by default, and is the cover real?"],
      ["CF25", "Binding promises, changes and transfers (gate)", "Which promises can be enforced, by whom, against which owner, after a change or sale? Has the county given up a later decision in a contract?"],
      ["CF26", "Closure and partial abandonment (gate)", "Is removal funded from the first day of risk, by phase?"],
      ["CF27", "Independent testing and reporting (condition)", "Who tests, who sees raw data, and what happens on a miss?"],
      ["CF28", "Claims and repair (condition)", "Can a neighbor get an answer, a fix and payment without a lawsuit?"],
      ["CF29", "What remains after full compliance (closing finding)", "If every rule is met, what cost or restriction is left, and on whom?"],
    ]],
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
    ["Aerial application (AGAV)", [
      ["AGAV01", "Baseline", "Three seasons of acres by pass, method, invoices, refusals, strips and obstacles; confidential."],
      ["AGAV02", "Obstruction map", "Surveyed positions, ground elevation, rotor sweep, cranes, guys, lines and met towers, with as-built update."],
      ["AGAV03", "Practical access", "Independent Part 137 operators rate each field. Unique acres and yearly acre-passes, host and nonhost apart. Pilot keeps authority."],
      ["AGAV04", "Wake screening", "6 rotor diameters, with 10 as a sensitivity check, downwind and cumulative. A screen, not a setback."],
      ["AGAV05", "Spray quality", "Matched on and off or control plots; deposition and off-target collectors."],
      ["AGAV06", "Temporary hazards", "Seven days' notice of planned cranes and towers; urgent changes at once with receipt. Check met tower marking under K.S.A. 66-1281."],
      ["AGAV07", "Alternative access", "Is a helicopter, drone or ground rig available in time, legal on the label and priced?."],
      ["AGAV08", "Financial responsibility", "Added application cost, crop loss, ground rutting and delay; no double payment; answer in 10 business days, pay undisputed sums in 30."],
      ["AGAV09", "Monitoring", "Refusals, untreated acres, cost, near misses and notice failures; public yearly summary without names."],
      ["AGAV10", "Change control", "Recheck on any move, larger rotor, new line, repower or partial closure."],
    ]],
    ["GPS, radio and radar (EMC)", [
      ["EMC01", "Receivers and links", "Inventory of farm, survey, 911, aviation and reference stations before layout."],
      ["EMC02", "GNSS sky view and multipath", "Paired test at varied tracker angles, near and far from metal."],
      ["EMC03", "Active radio emissions", "Inverter and tracker noise measured apart from passive blockage."],
      ["EMC04", "RTK correction link", "Dropouts of the correction radio or cell link, separate from satellite loss."],
      ["EMC05", "Farm and survey use", "False fixes on known points, time to re-fix, and pass-to-pass error."],
      ["EMC06", "Aviation radar and navigation", "Military, FAA and navigation aids, each with its own reviewer."],
      ["EMC07", "Weather radar", "National Weather Service analysis for the Dodge City radar, by turbine."],
      ["EMC08", "Glint and glare", "Homes, roads and pilots tested separately."],
      ["EMC09", "Independent testing", "Raw data and instrument settings released."],
      ["EMC10", "Remedy and change control", "Retest after filter, firmware or layout change."],
    ]],
    ["Health, animals and environment (HAE)", [
      ["HAE01", "Public exposure", "DC, 60 Hz, harmonics and radio by frequency at homes and public points; public limits only."],
      ["HAE02", "Worker exposure", "Task positions, occupational limits and protection for implanted devices."],
      ["HAE03", "Emissions by source", "Equipment list, layout, load and spectrum compared with the model."],
      ["HAE04", "Livestock contact voltage", "500-ohm test, farm and utility sources both checked, transients apart."],
      ["HAE05", "Livestock health", "Matched herd records with owner and veterinarian consent, before disturbance."],
      ["HAE06", "Pollination", "Fixed transects, visits and seed set at the same bloom stage."],
      ["HAE07", "Birds and wildlife", "Search-corrected deaths per MW-year; unknown causes stated."],
      ["HAE08", "Polarized light", "Panel polarization and insect or bird attraction, apart from human glare."],
      ["HAE09", "Local heat", "Paired sensors, day and night, two seasons."],
      ["HAE10", "Crops and soil", "Yield and soil by the same method; shade, drainage and chemicals considered first."],
      ["HAE11", "Independent monitoring", "Calibration, coordinates, time, height and raw data; no sign-off on an incomplete baseline."],
      ["HAE12", "Remedies", "Intake, deadline, retest, closeout. Known hazard separated from a screening result."],
    ]],
    ["Transmission, heat and fire (THF)", [
      ["THF01", "Ownership and circuit miles", "Voltage, owner, overhead or buried, energized miles by year."],
      ["THF02", "Downed lines and structure failure", "Wind and ice loads, foundation, sag; inspect yearly and after events."],
      ["THF03", "Ignitions and rates", "Failure, ignition and ignition-given-failure rates, each with a denominator and unknowns."],
      ["THF04", "Direction, spread and fuel", "Farm to project and project to farm; at least 20 years of fire history."],
      ["THF05", "Inspection and thermal imaging", "Commissioning, yearly and post-fault scans at stated load; repeat scan proves repair."],
      ["THF06", "Access and responder capacity", "Panels can stay energized after grid shutoff; radios, water and mutual aid."],
      ["THF07", "Farm fire reaches project", "Ordinary care and comparative fault (K.S.A. 60-258a); Kansas case law on fire spreading between neighbors; insurer recovery rights."],
      ["THF08", "Project fire reaches farm", "Crops, fence, livestock, grazing loss; owner's utility status."],
      ["THF09", "Public fire cost", "Added training, equipment and response against the no-project budget."],
      ["THF10", "Insurance", "Exclusions, limits, deductible, defense, additional insured, recovery waiver. Check the county tort claims cap in K.S.A. 75-6105."],
      ["THF11", "Ambient heat", "Same test as HAE09; kept apart from fire safety."],
      ["THF12", "Incident reporting", "Prompt notice, cause grade, root cause, closeout, yearly public summary."],
    ]],
  ];
  const prompts = new Map(topics.flatMap(([, items]) => items.map(([id, title, question]) => [id, {title, question}])));
  // Consolidated framework, Dec 22, 2026: each sub-check sits under one CF criterion.
  const framework = {"parent": {"C01": "CF01", "C02": "CF02", "C03": "CF02", "C04": "CF01", "C05": "CF03", "C06": "CF05", "C07": "CF06", "C08": "CF19", "C09": "CF20", "C10": "CF13", "C11": "CF17", "C12": "CF23", "C13": "CF22", "C14": "CF25", "C15": "CF26", "C16": "CF29", "Z01": "CF04", "Z02": "CF04", "Z03": "CF04", "Z04": "CF04", "Z05": "CF04", "Z06": "CF04", "Z07": "CF04", "Z08": "CF04", "P01": "CF02", "P02": "CF02", "P03": "CF17", "H01": "CF02", "H02": "CF23", "H03": "CF05", "B01": "CF02", "B02": "CF13", "B03": "CF05", "R01": "CF16", "R02": "CF16", "T01": "CF02", "T02": "CF17", "T03": "CF17", "U01": "CF18", "U02": "CF18", "U03": "CF18", "U04": "CF18", "W01": "CF19", "W02": "CF19", "D01": "CF20", "D02": "CF20", "D03": "CF20", "N01": "CF14", "N02": "CF20", "A01": "CF05", "A02": "CF05", "A03": "CF06", "A04": "CF05", "V01": "CF09", "V02": "CF07", "E01": "CF12", "E02": "CF12", "E03": "CF11", "G01": "CF21", "G02": "CF13", "I01": "CF10", "I02": "CF13", "I03": "CF05", "M01": "CF16", "M02": "CF16", "M03": "CF18", "S01": "CF16", "S02": "CF16", "L01": "CF02", "L02": "CF08", "F01": "CF22", "F02": "CF22", "AGAV01": "CF03", "AGAV02": "CF01", "AGAV03": "CF07", "AGAV04": "CF07", "AGAV05": "CF07", "AGAV06": "CF07", "AGAV07": "CF07", "AGAV08": "CF28", "AGAV09": "CF27", "AGAV10": "CF25", "EMC01": "CF03", "EMC02": "CF08", "EMC03": "CF08", "EMC04": "CF08", "EMC05": "CF08", "EMC06": "CF09", "EMC07": "CF09", "EMC08": "CF10", "EMC09": "CF27", "EMC10": "CF25", "HAE01": "CF11", "HAE02": "CF11", "HAE03": "CF11", "HAE04": "CF11", "HAE05": "CF14", "HAE06": "CF14", "HAE07": "CF14", "HAE08": "CF14", "HAE09": "CF15", "HAE10": "CF14", "HAE11": "CF27", "HAE12": "CF28", "THF01": "CF12", "THF02": "CF12", "THF03": "CF13", "THF04": "CF13", "THF05": "CF12", "THF06": "CF13", "THF07": "CF24", "THF08": "CF24", "THF09": "CF22", "THF10": "CF24", "THF11": "CF15", "THF12": "CF27"}, "detail": {"C01": "List alternatives considered, including smaller and other sites", "C02": "Who can approve, condition, inspect and stop", "C03": "Notice, comment and hold-over rules for each deadline", "C04": "Signed control for every array, turbine, line, road and laydown parcel; recorded or owner-confirmed", "C05": "Same place, same years", "C06": "Both directions", "C07": "School bus, mail and ambulance routes during closures", "C08": "Peak-day demand against firm capacity after existing users, not annual average", "C09": "Each site risk sent to a named reviewer", "C10": "Every phase, including closure", "C11": "Phased openings, shift traffic, noise hours and business access", "C12": "Peak jobs, job-years, local hires and permanent jobs kept apart", "C13": "Cash basis", "C14": "Instrument, holder and remedy", "C15": "Idle single unit or phase, not only full closure; replenish after a draw", "C16": "Includes shared effects with nearby projects", "Z01": "Study boundary and evidence", "Z02": "Zoning and actual use", "Z03": "Uses allowed today", "Z04": "Harm to nearby property, including value", "Z05": "Time vacant and why", "Z06": "Public gain and owner hardship", "Z07": "Reviewer's license and discipline named", "Z08": "Plan goal cited by page", "P01": "Plat, replat or lot split recorded where needed", "P02": "Substations and public works sent for plan review", "P03": "Who accepts new roads or drains and who maintains them", "H01": "Housing only: by-right test under Kansas law", "H02": "Housing or large workforce: rent, displacement, worker lodging", "H03": "Neighborhood access through buildout", "B01": "Occupancy, licensing, accessibility and life-safety code", "B02": "Shift change, crowds, people who need help leaving", "B03": "Hours, outdoor work and late events", "R01": "Old wells, tanks, dumps and spills on the site", "R02": "Asbestos, demolition and occupied work", "T01": "Road, rail and right-of-way owner for every crossing and entrance", "T02": "Stopping, crossing and departure sight distance; rail crossings; crop height", "T03": "Bridges, culverts and ditches as well as surface", "U01": "Private lines located by the owner", "U02": "Named owner for each covered segment, proof each year and after sale. K.S.A. 66-1805(k) limits what the center can release", "U03": "Added tickets against locator capacity at harvest and construction peak", "U04": "Depth held over time through erosion and grade change", "W01": "Source, right number, dry-year supply", "W02": "Sewage, process water, brine and pumped groundwater", "D01": "Peak, volume, timing and flow path at each boundary", "D02": "Separate answer for floodplain, stream, dam and wetland", "D03": "Disturbed area counted for the whole common plan", "N01": "Habitat, migration timing and public access", "N02": "Survey, consultation and what happens on discovery", "A01": "Date and proof of existing farm practice. Check K.S.A. 2-3202, 2-2480 and 12-758 separately", "A02": "Federal exclusion zone, crew at fence, cable repair of several hours", "A03": "Full pivot circle, pump service and machinery width", "A04": "Feedlot odor, cattle drives, dust, burning and hunting", "V01": "Cranes and met towers as well as permanent structures; private strips", "V02": "Pull-up, turn and approach room at field ends; driver visibility", "E01": "Voltage, route, owner and code for each segment", "E02": "Hot, iced and blown-out conductor clearance over tall equipment", "E03": "Fences, pivots, pipes and parallel lines", "G01": "Executed right at named MW and point", "G02": "Operating limits of the actual equipment, including shutdown and upset", "I01": "Air emissions and vibration as well as sound; start-up and upset states", "I02": "Release, fire and equipment failure beyond the fence", "I03": "Chemical information, job briefings, injury records and claims by employer", "M01": "Mineral and surface rights; old wells", "M02": "Blasting, hauling, dewatering, phased reclamation", "M03": "Fluid, pressure and setback at each pipeline crossing", "S01": "Volume and destination of each waste stream, including broken panels, blades and batteries", "S02": "Migration after closure; who monitors", "L01": "Telecom facility type and federal deadline", "L02": "911, broadband and pole users kept in service", "F01": "Legal authority for each exemption or payment", "F02": "Low-growth and early-closure cases", "AGAV01": "Three seasons of acres by pass, method, invoices, refusals, strips and obstacles; confidential", "AGAV02": "Surveyed positions, ground elevation, rotor sweep, cranes, guys, lines and met towers, with as-built update", "AGAV03": "Independent Part 137 operators rate each field. Unique acres and yearly acre-passes, host and nonhost apart. Pilot keeps authority", "AGAV04": "6 rotor diameters, with 10 as a sensitivity check, downwind and cumulative. A screen, not a setback", "AGAV05": "Matched on and off or control plots; deposition and off-target collectors", "AGAV06": "Seven days' notice of planned cranes and towers; urgent changes at once with receipt. Check met tower marking under K.S.A. 66-1281", "AGAV07": "Is a helicopter, drone or ground rig available in time, legal on the label and priced?", "AGAV08": "Added application cost, crop loss, ground rutting and delay; no double payment; answer in 10 business days, pay undisputed sums in 30", "AGAV09": "Refusals, untreated acres, cost, near misses and notice failures; public yearly summary without names", "AGAV10": "Recheck on any move, larger rotor, new line, repower or partial closure", "EMC01": "Inventory of farm, survey, 911, aviation and reference stations before layout", "EMC02": "Paired test at varied tracker angles, near and far from metal", "EMC03": "Inverter and tracker noise measured apart from passive blockage", "EMC04": "Dropouts of the correction radio or cell link, separate from satellite loss", "EMC05": "False fixes on known points, time to re-fix, and pass-to-pass error", "EMC06": "Military, FAA and navigation aids, each with its own reviewer", "EMC07": "National Weather Service analysis for the Dodge City radar, by turbine", "EMC08": "Homes, roads and pilots tested separately", "EMC09": "Raw data and instrument settings released", "EMC10": "Retest after filter, firmware or layout change", "HAE01": "DC, 60 Hz, harmonics and radio by frequency at homes and public points; public limits only", "HAE02": "Task positions, occupational limits and protection for implanted devices", "HAE03": "Equipment list, layout, load and spectrum compared with the model", "HAE04": "500-ohm test, farm and utility sources both checked, transients apart", "HAE05": "Matched herd records with owner and veterinarian consent, before disturbance", "HAE06": "Fixed transects, visits and seed set at the same bloom stage", "HAE07": "Search-corrected deaths per MW-year; unknown causes stated", "HAE08": "Panel polarization and insect or bird attraction, apart from human glare", "HAE09": "Paired sensors, day and night, two seasons", "HAE10": "Yield and soil by the same method; shade, drainage and chemicals considered first", "HAE11": "Calibration, coordinates, time, height and raw data; no sign-off on an incomplete baseline", "HAE12": "Intake, deadline, retest, closeout. Known hazard separated from a screening result", "THF01": "Voltage, owner, overhead or buried, energized miles by year", "THF02": "Wind and ice loads, foundation, sag; inspect yearly and after events", "THF03": "Failure, ignition and ignition-given-failure rates, each with a denominator and unknowns", "THF04": "Farm to project and project to farm; at least 20 years of fire history", "THF05": "Commissioning, yearly and post-fault scans at stated load; repeat scan proves repair", "THF06": "Panels can stay energized after grid shutoff; radios, water and mutual aid", "THF07": "Ordinary care and comparative fault (K.S.A. 60-258a); Kansas case law on fire spreading between neighbors; insurer recovery rights", "THF08": "Crops, fence, livestock, grazing loss; owner's utility status", "THF09": "Added training, equipment and response against the no-project budget", "THF10": "Exclusions, limits, deductible, defense, additional insured, recovery waiver. Check the county tort claims cap in K.S.A. 75-6105", "THF11": "Same test as HAE09; kept apart from fire safety", "THF12": "Prompt notice, cause grade, root cause, closeout, yearly public summary", "CF32": "Separate customers, parents, affiliates and petitioners. Record dates, dockets, owners and tracts separately, initial offers, awards, appeals, restoration and remaining burdens. Distinguish a warning, survey entry, petition, order and completed acquisition"}, "cf": {"CF01": {"type": "Gate", "applies": "Always", "closes": "Crosswalk with no unexplained difference"}, "CF02": {"type": "Gate", "applies": "Always", "closes": "Authority table with citation and deadline for each approval; certified owner list and mailing proof"}, "CF03": {"type": "Gate", "applies": "Always", "closes": "Dated baseline file, three cases compared"}, "CF04": {"type": "Gate", "applies": "Discretionary zoning only", "closes": "Finding, evidence and contrary evidence for all eight"}, "CF30": {"type": "Gate", "applies": "Any utility-scale or industrial construction", "closes": "Named reviewer per discipline, sealed submittals, hold-point records, acceptance certificate"}, "CF31": {"type": "Gate", "applies": "Always", "closes": "Register with trigger, agency, status, expiry date and the county step it controls"}, "CF05": {"type": "Condition", "applies": "Occupied work area or home beside working land", "closes": "Signed coordination terms, tested on a no-notice repair"}, "CF06": {"type": "Condition", "applies": "Any road, gate, trench or line crossing", "closes": "Route test at peak season"}, "CF07": {"type": "Condition", "applies": "Wind, towers, overhead lines, cranes", "closes": "Operator statement per field, measured acre-passes"}, "CF08": {"type": "Condition", "applies": "Solar, storage, substations, towers near receivers", "closes": "Paired before and after test"}, "CF09": {"type": "Gate", "applies": "Structures needing FAA notice, or in a radar or military area", "closes": "Determination per structure, dated, version matched and unexpired at erection"}, "CF10": {"type": "Condition", "applies": "Inverters, turbines, storage, data centers, large arrays, tall lines", "closes": "Measured sound, lighting check, glare and flicker study, distance table and photo-simulations"}, "CF11": {"type": "Condition", "applies": "Lines, substations or inverters near metal, livestock or homes", "closes": "Field test at representative load"}, "CF12": {"type": "Condition", "applies": "Any energized line", "closes": "Ownership map, code review, inspection and closeout log"}, "CF13": {"type": "Condition", "applies": "Always; depth by technology", "closes": "Site fire study, drill result, fire district sign-off"}, "CF14": {"type": "Condition", "applies": "Receptor exists nearby and the owner consents, or an agency asks", "closes": "Baseline records and matched controls before disturbance; follow-up study on a trigger"}, "CF15": {"type": "Condition", "applies": "Large solar beside sensitive crops or homes", "closes": "Paired sensors placed before construction; follow-up while a difference persists"}, "CF16": {"type": "Condition", "applies": "Storage, industrial, reuse, waste, extraction", "closes": "Inventory, containment, disposal plan"}, "CF17": {"type": "Condition", "applies": "Always", "closes": "Before and after structural data, sight triangles, dust log"}, "CF18": {"type": "Condition", "applies": "Any buried line", "closes": "Membership proof at start and yearly"}, "CF19": {"type": "Condition", "applies": "Any project well or large water demand", "closes": "Water right file and well monitoring"}, "CF20": {"type": "Condition", "applies": "Always", "closes": "Design check, as-built survey, storm inspections"}, "CF21": {"type": "Gate", "applies": "Generation, storage, large load", "closes": "Executed agreement naming MW and point"}, "CF22": {"type": "Gate", "applies": "Always", "closes": "Cash-basis table, receipts matched"}, "CF23": {"type": "Gate", "applies": "Always", "closes": "Independent report with a distribution table by group; guaranteed and projected benefits kept apart"}, "CF24": {"type": "Gate", "applies": "Always", "closes": "Policy endorsements reviewed by broker and counsel"}, "CF25": {"type": "Gate", "applies": "Always", "closes": "Obligation register naming instrument, holder and remedy; no early vesting clause"}, "CF26": {"type": "Gate", "applies": "Always", "closes": "Accepted security at approved amount"}, "CF27": {"type": "Condition", "applies": "Always", "closes": "Testing plan and public annual report"}, "CF28": {"type": "Condition", "applies": "Always", "closes": "Claims log with response times"}, "CF29": {"type": "Closing finding", "applies": "Always; written last", "closes": "Residual statement by affected party"}, "CF32": {"type": "Gate", "applies": "All projects, including off-site power, water, pipeline and road connections", "closes": "Dated parcel and route inventory, alternatives, authority and notices, signed rights or orders, and a sourced nationwide history by legal entity with disputed or missing records identified. Past proceedings alone do not establish a local taking or disqualify an applicant"}}};
  const termsFor = ["CF01", "CF02", "CF05", "CF07", "CF08", "CF09", "CF10", "CF11", "CF12", "CF13", "CF14", "CF15", "CF17", "CF19", "CF20", "CF22", "CF23", "CF24", "CF25", "CF26", "CF27", "CF30", "CF31"]; // criteria with entries on terms.html (scripts/contract_terms.py)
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
      if (row.topic) {
        editor.append(element('p', row.topic + ' · ' + prompts.get(row.topic).question, 'ws-prompt'));
        const up = framework.parent[row.topic], cf = framework.cf[row.topic], d = framework.detail[row.topic];
        if (d && d !== prompts.get(row.topic).question.replace(/\.$/, '')) editor.append(element('p', 'Also check: ' + d, 'ws-prompt'));
        if (up) editor.append(element('p', 'Under ' + up + ' · ' + prompts.get(up).title, 'ws-prompt'));
        if (cf) editor.append(element('p', 'Applies when: ' + cf.applies + '. Closed by: ' + cf.closes + '.', 'ws-prompt'));
        const terms = cf ? row.topic : up;
        if (terms === 'CF32') {
          const link = element('a', 'Nationwide property rights history');
          link.href = 'property-rights.html';
          link.target = '_blank';
          link.rel = 'noopener';
          editor.append(link);
        }
        if (terms && termsFor.includes(terms)) {
          const p = element('p', '', 'ws-prompt'), a = element('a', 'Possible contract terms for ' + terms);
          a.href = 'terms.html#' + terms; a.target = '_blank'; a.rel = 'noopener';  // keep the unsaved worksheet open
          p.append(a); editor.append(p);
        }
      }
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
