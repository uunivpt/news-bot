// Each experiment owns its inputs and model. No remote data or saved answers.
(() => {
  const labs = [];
  const lab = (title, fields, run) => labs.push({ title, fields, run });
  const sum = (a) => a.reduce((s, x) => s + x, 0),
    ceil = Math.ceil,
    floor = Math.floor,
    max = Math.max,
    min = Math.min;
  const n = (x) => Number(x.toFixed(2)),
    pct = (a, b) => n((100 * a) / b) + "%";
  const tally = (a, b) =>
    a === b ? "Tie" : (a > b ? "A" : "B") + " leads by " + Math.abs(a - b);
  lab("The disappearing winner", "B:0:54:34", (b) => [
    b > 46
      ? "B wins"
      : 54 - b > 46
        ? "C wins"
        : b === 46 || b === 8
          ? "Tie"
          : "A wins",
    { A: 46, B: b, C: 54 - b },
  ]);
  lab("Runoff reversal", "To B:0:22:16", (b) => [
    tally(64 - b, 36 + b),
    { A: 64 - b, B: 36 + b },
  ]);
  lab("Draw the boundary", "North:#10", (a) => {
    let x = a.filter((i) => i <= 6).length;
    return [
      a.length !== 5
        ? "Select exactly five"
        : Number(x >= 3) + Number(6 - x >= 3) + " of 2 seats for A",
      { North: x, South: 6 - x },
    ];
  });
  lab(
    "Coalition piano",
    "Partners:+Amber 39,Blue 29,Coral 18,Green 14",
    (a) => {
      let v = a.map((i) => [39, 29, 18, 14][i - 1]),
        s = sum(v);
      return [
        s < 51
          ? 51 - s + " seats short"
          : s - min(...v) >= 51
            ? "A partner can leave"
            : "Every partner is pivotal",
        { Seats: s, Outside: 100 - s },
      ];
    },
  );
  lab("Turnout mirage", "Small (%) :0:100:90|Large (%):0:100:30", (a, b) => [
    n((a + 9 * b) / 10) + "% voted",
    { Unweighted: (a + b) / 2, Weighted: (a + 9 * b) / 10 },
  ]);
  lab("Count night", "Remaining:0:500:120", (r) => [
    r <= 71 ? "A cannot overtake" : floor((r + 71) / 2) + 1 + " votes needed",
  ]);
  lab("Approval booth", "Approve:+A,B,C", (a) => {
    let v = [4, 5, 4].map((x, i) => x + Number(a.includes(i + 1)));
    return [
      "Top: " +
        ["A", "B", "C"].filter((_, i) => v[i] === max(...v)).join(" & "),
      { A: v[0], B: v[1], C: v[2] },
    ];
  });
  lab("Mandate lens", "Turnout:1:100:62|Winner share:1:100:45", (a, b) => [
    n((a * b) / 100) + "% of the electorate backed the winner",
    { Winner: (a * b) / 100, Others: a - (a * b) / 100, Absent: 100 - a },
  ]);
  lab("Swing meter", "Switch:0:100:35", (a) => [
    tally(550 - a, 450 + a),
    { Moved: a, MarginChange: 2 * a },
  ]);
  lab("Quota staircase", "Seats:1:12:4", (a) => [
    floor(1000 / (a + 1)) + 1 + " votes per quota",
  ]);
  lab("Empty benches", "Present:#20", (a) => [
    a.length >= 2 ? "Quorum reached" : "Need " + (2 - a.length) + " more",
  ]);
  lab("Two locks", "Yes:0:60:50|No:0:40:30", (a, b) => [
    a >= 51 && a >= 2 * b
      ? "Both tests pass"
      : a < 51
        ? "Absolute majority missing"
        : "Two-thirds test fails",
    { Yes: a, No: b, Abstain: 100 - a - b },
  ]);
  lab(
    "Agenda squeeze",
    "Schedule:+Questions 30,Bill 45,Motion 25,Report 10,Break 15",
    (a) => {
      let s = sum(a.map((i) => [30, 45, 25, 10, 15][i - 1]));
      return [
        Math.abs(90 - s) + (s > 90 ? " minutes overtime" : " minutes spare"),
        { Booked: s, Available: 90 },
      ];
    },
  );
  lab("Amendment desk", "Duty:=may,must|Days:1:60:14", (a, b) => [
    "The office " +
      a +
      " publish within " +
      b +
      " days. " +
      (a === "may" ? "Discretion remains." : "A duty is stated."),
  ]);
  lab("Two texts", "House A:=shall,may|House B:=may,shall", (a, b) => [
    a === b ? "Identical clause" : "Return for agreement: " + a + " ≠ " + b,
  ]);
  lab("Microphone queue", "Speakers:1:15:7", (a) => [
    floor(1500 / a) + " seconds each, " + (1500 % a) + " seconds left",
  ]);
  lab(
    "Committee filter",
    "Invite:+Auditor,Engineer,Residents,Field researcher (impact and cost)",
    (a) => [
      a.length > 2
        ? "Over capacity"
        : a.includes(2) && a.includes(4)
          ? "All angles covered"
          : "Missing: " +
            [
              !a.includes(2) && "feasibility",
              !a.includes(4) && !a.includes(1) && "cost",
              !a.includes(4) && !a.includes(3) && "impact",
            ]
              .filter(Boolean)
              .join(", "),
    ],
  );
  lab(
    "Bill to street",
    "Records:+Both houses agree,Assent,Start notice effective,Rules ready",
    (a) => [
      [
        "Draft still pending",
        "Await assent",
        "Enacted, start not established",
        "Check service rules",
        "Service framework ready",
      ][[1, 2, 3, 4, 5].find((i) => !a.includes(i)) - 1],
    ],
  );
  lab("Question lottery", "Slots:1:50:8", (a) => [
    pct(a, 50) + " chance of selection",
    { Selected: a, Waiting: 50 - a },
  ]);
  lab("Vacancy paradox", "Vacancies:0:50:12", (a) => [
    51 - (floor((100 - a) / 2) + 1) + " votes separate the thresholds",
    { Filled: floor((100 - a) / 2) + 1, Full: 51 },
  ]);
  lab("Last ₹100", "Clinics:0:75:40", (a) => [
    "₹" + (75 - a) + " for schools",
    { Upkeep: 25, Clinics: a, Schools: 75 - a },
  ]);
  lab("Tender trap", "Years:1:15:3", (a) => [
    80 + 12 * a < 125 + 4 * a ? "First costs less" : "Second costs less",
    { First: 80 + 12 * a, Second: 125 + 4 * a },
  ]);
  lab("Inflation eraser", "Price increase (%):0:40:15", (a) => [
    "₹" + n(11000 / (100 + a)) + " in old prices",
    { Before: 100, Now: 11000 / (100 + a) },
  ]);
  lab("Debt snowball", "Rate (%):0:15:8|Years:1:20:10", (a, b) => [
    "₹" + n(100 * (1 + a / 100) ** b) + " due",
    { Principal: 100, Interest: 100 * ((1 + a / 100) ** b - 1) },
  ]);
  lab("Tax staircase", "Income:1:200:75", (a) => [
    pct(max(0, a - 50) * 0.2, a) + " effective rate",
    { Exempt: min(50, a), Taxable: max(0, a - 50) },
  ]);
  lab("Matching grant", "Local:0:80:20", (a) => [
    "₹" + (a + min(60, 2 * a)) + " available",
    { Local: a, Match: min(60, 2 * a) },
  ]);
  lab(
    "Receipt detective",
    "Slips:+Fuel 32,Paper 14,Repair 70,Repair copy 70",
    (a) => [
      a.includes(4)
        ? "Exclude the copy"
        : 116 - sum(a.map((i) => [32, 14, 70][i - 1])) + " unreconciled",
    ],
  );
  lab("Fare break-even", "Fare:1:20:8", (a) => [
    a <= 3
      ? "No break-even fare at this level"
      : ceil(600 / (a - 3)) + " rides",
  ]);
  lab("March rush", "Spent:0:1200:650", (a) => [
    "₹" + n((1200 - a) / 3) + " per month to finish",
    { Past: a / 9, Required: (1200 - a) / 3 },
  ]);
  lab("Benefit cliff", "Earnings:80:140:100", (a) => [
    "₹" + (a + (a <= 100 ? 30 : 0)) + " take-home",
    { Earnings: a, Supplement: a <= 100 ? 30 : 0 },
  ]);
  const xy = (i) => [(i - 1) % 5, floor((i - 1) / 5)];
  const distance = (i, j) => sum(xy(i).map((x, k) => Math.abs(x - xy(j)[k])));
  const cells = Array.from({ length: 25 }, (_, i) => i + 1);
  lab("Ambulance post", "Post:@25", (a) => [
    max(...cells.map((i) => distance(a, i))) + " blocks to the farthest home",
  ]);
  lab("Library islands", "Sites:#25", (a) => [
    a.length === 2
      ? cells.filter((i) => a.some((j) => distance(i, j) <= 2)).length +
        " homes reached"
      : "Choose two sites",
  ]);
  lab("Broken bridge", "Closures:#25", (a) => {
    let seen = new Set(a.includes(1) ? [] : [1]);
    for (let i of seen)
      cells
        .filter((j) => distance(i, j) === 1 && !a.includes(j))
        .forEach((j) => seen.add(j));
    return [seen.has(25) ? "Still connected" : "Route severed"];
  });
  lab("Cool corridor", "Trees:#25", (a) => [
    a.length > 5
      ? "Only five trees available"
      : new Set(a.flatMap((i) => (i % 5 ? [i, i + 1] : [i]))).size +
        " shaded plots",
  ]);
  lab("Park perimeter", "Plots:#25", (a) => [
    10 * sum(a.map((i) => 4 - a.filter((j) => distance(i, j) === 1).length)) +
      " m of fencing",
  ]);
  lab("Drainage lines", "Debris:#25", (a) => [
    cells.filter((i) => a.some((j) => j > i && (j - i) % 5 === 0)).length +
      " upstream squares at risk",
  ]);
  lab("Neighbour veto", "Markets:#25", (a) => [
    a.some((i) => a.some((j) => distance(i, j) === 1))
      ? "Shared edge detected"
      : a.length + " of 13 placed safely",
  ]);
  lab("Bus spine", "Route:=Row,Column|Line:1:5:3", (a, b) => [
    [2, 7, 12, 13, 14].filter((i) => xy(i)[a === "Row" ? 1 : 0] === b - 1)
      .length + " schools on the line",
  ]);
  lab("Land swap", "Plots:#25", (a) => {
    let d =
      sum(a.map((i) => (xy(i).includes(0) || xy(i).includes(4) ? 2 : 5))) - 17;
    return [
      d === 0
        ? "Equal value"
        : "₹" + Math.abs(d) + (d > 0 ? " above" : " below") + " offer",
    ];
  });
  lab("Public square", "Homes:#25", (a) => {
    let costs = cells.map((i) => sum(a.map((j) => distance(i, j))));
    return [
      a.length
        ? "Meet at " +
          (costs.indexOf(min(...costs)) + 1) +
          " · " +
          min(...costs) +
          " total blocks"
        : "Mark some homes",
    ];
  });
  const words = (s) => s.trim().split(/\s+/).filter(Boolean);
  lab(
    "Headline scissors",
    "Headline:~Mayor says new bridge could open in June",
    (s) => [
      52 -
        Array.from(s).length +
        " characters left · " +
        (/says|according|reports|said/i.test(s)
          ? "attribution cue found"
          : "check the source"),
    ],
  );
  lab("Quote integrity", "Copy:~We will open in May", (s) => {
    let t = "We may open in May",
      i = Array.from(s).findIndex((c, i) => t[i] !== c);
    return [
      s === t
        ? "Exact copy"
        : "Check character " + (i < 0 ? s.length + 1 : i + 1),
    ];
  });
  lab("Anonymous brief", "Tip:~Contact test@example.org or 0000000000", (s) => [
    s.replace(/\S+@\S+|\b\d{10}\b/g, "[hidden]") + " · simple preview only",
  ]);
  lab("Echo chamber", "Sources:+A,B,C,D", (a) => [
    new Set(a.map((i) => max(2, i))).size + " independent origins",
  ]);
  lab(
    "Correction trail",
    "Draft:~Council approved plan|Update:~Council deferred plan pending review",
    (a, b) => [
      "Added: " +
        (words(b)
          .filter((w) => !words(a).includes(w))
          .join(" ") || "none"),
    ],
  );
  lab("Photo chronology", "First known upload:1:20:10", (a) => [
    a < 12 ? "Predates the event" : "Timing alone cannot verify the photo",
  ]);
  lab("Axis illusion", "Baseline:0:89:80", (a) => [
    n((100 - a) / (90 - a)) + "× visible height · real increase 11.11%",
    { Before: 90 - a, After: 100 - a },
  ]);
  lab(
    "Attribution ladder",
    "Records:+Campaign speech,Signed approval,Payment voucher,Completion inspection",
    (a) => [
      [
        "Unverified",
        "Promised",
        "Approved",
        "Payment recorded",
        "Inspected as complete",
      ][max(0, ...a)],
    ],
  );
  lab(
    "Airtime edit",
    "Script:~The council will hear residents before it votes on Friday|Words per minute:80:200:125",
    (s, b) => [n((words(s).length * 60) / b + 2) + " seconds on air"],
  );
  lab(
    "Spin detector",
    "Claim:~Historic victory brings record growth for everyone",
    (s) => [
      "Check: " +
        (
          s.match(
            /\b(historic|record|everyone|never|always|unprecedented|biggest|first|all)\b/gi,
          ) || ["no listed terms"]
        ).join(", "),
    ],
  );
  lab("Missing denominator", "B population:1000:10000:4000", (a) => [
    "Complaints per thousand",
    { A: 20, B: 60000 / a },
  ]);
  lab("Outlier magnet", "Executive:16:500:120", (a) => [
    "Median stays at 14",
    { Median: 14, Mean: (52 + a) / 5 },
  ]);
  lab("Percentage points", "End (%):0:100:50", (a) => [
    a - 40 + " points · " + n((a - 40) * 2.5) + "% relative change",
  ]);
  lab("Poll uncertainty", "Sample:100:5000:1000", (a) => [
    "About ±" + n(98 / Math.sqrt(a)) + " percentage points",
  ]);
  lab("Simpson switch", "Easy share for A (%):0:100:20", (a) => [
    "Combined success (%)",
    { A: 40 + 0.5 * a, B: 70 },
  ]);
  lab("Survivor bias", "Unreported:0:200:60", (a) => [
    pct(80, 100 + a) + " overall success",
    { Filed: 80, Overall: 8000 / (100 + a) },
  ]);
  lab("Moving window", "Window:1:7:3", (a) => [
    n(sum([3, 5, 4, 8, 30, 6, 7].slice(-a)) / a) + " daily average",
  ]);
  lab("Duplicate roll", "IDs:~A01 A02 A01 B03 B03", (s) => {
    let a = words(s);
    return [
      "Repeated: " +
        ([...new Set(a.filter((x, i) => a.indexOf(x) < i))].join(", ") ||
          "none"),
    ];
  });
  lab("Rank versus score", "Score:60:100:85", (a) => [
    "Rank " + (1 + [89, 88, 87, 86, 65].filter((x) => x > a).length) + " of 6",
  ]);
  lab("Rounding puzzle", "N:1:30:1", (a) => [
    2 * Math.round(100 / (a + 2)) +
      Math.round((100 * a) / (a + 2)) +
      "% displayed · underlying total 100%",
  ]);
  lab("Clinic queue", "Nurses:1:5:2|Hours:1:8:4", (a, b) => [
    max(0, 12 + (8 - 5 * a) * b) + " still waiting",
  ]);
  lab("Canteen batches", "Pot size:20:80:40", (a) => [
    ceil(235 / a) + " pots · " + (ceil(235 / a) * a - 235) + " extra meals",
  ]);
  lab("Night roster", "Starts:+20:00,00:00,04:00,08:00", (a) => [
    a.length !== 2
      ? "Choose two"
      : a.includes(2) || (a.includes(1) && a.includes(3))
        ? "Night covered"
        : "Coverage gap",
  ]);
  lab(
    "School crossing",
    "Road width (m):5:40:20|Green seconds:5:60:18",
    (a, b) => [b >= a + 5 ? "Enough time" : a + 5 - b + " seconds missing"],
  );
  lab(
    "Supply chain",
    "Inspect:1:100:40|Pack:1:100:30|Dispatch:1:100:70",
    (a, b, c) => [
      min(a, b, c) +
        " per hour · " +
        ["Inspect", "Pack", "Dispatch"]
          .filter((_, i) => [a, b, c][i] === min(a, b, c))
          .join(" + ") +
        " limits flow",
      { Inspect: a, Pack: b, Dispatch: c },
    ],
  );
  lab(
    "Accessible counter",
    "Facilities:+Ramp,Lift,Paper forms,Visual queue,App",
    (a) => [
      (a.includes(1) || a.includes(2)) && a.includes(3) && a.includes(4)
        ? "All three needs covered"
        : "Check step-free entry, paper and visual cues",
    ],
  );
  lab("Transport pulse", "Other interval:5:30:18", (a) => {
    let t = 12;
    while (t % a) t += 12;
    return [t + " minutes after 8 am"];
  });
  lab(
    "Lost paperwork",
    "First loss (%):0:50:10|Second loss (%):0:50:10",
    (a, b) => [n(((100 - a) * (100 - b)) / 10) + " expected to arrive"],
  );
  lab(
    "Backup power",
    "Loads:+Lights 1 kW,Cold room 3 kW,Pump 4 kW,Radio 0.5 kW",
    (a) => [
      a.length
        ? n(12 / sum(a.map((i) => [1, 3, 4, 0.5][i - 1]))) + " hours"
        : "No draw",
    ],
  );
  lab("Appointment gap", "Cancellations:0:50:12|No-shows:0:50:8", (a, b) => [
    100 - ceil(a / 2) - b + " visits",
    { Refilled: floor(a / 2), Unused: ceil(a / 2) + b },
  ]);
  lab("Rooftop harvest", "Rain (mm):0:100:24|Roof (m²):10:250:90", (a, b) => [
    n(0.8 * a * b) + " litres collected",
  ]);
  lab("Reservoir diary", "Rainy days:#7", (a) => {
    let v = 50,
      lost = 0;
    for (let i = 1; i <= 7; i++) {
      if (a.includes(i)) v += 30;
      lost += max(0, v - 100);
      v = max(0, min(v, 100) - 15);
    }
    return [v + " left · " + lost + " spilled"];
  });
  lab("Leak clock", "Seconds per litre:1:120:15", (a) => [
    n(86400 / a / 5000) + " tankers daily",
  ]);
  lab(
    "Heat refuge",
    "Open:+School 120,Hall 100,Library 60,Generator upgrade",
    (a) => [
      max(
        0,
        220 -
          min(
            a.includes(4) ? 280 : 180,
            sum(a.map((i) => [120, 100, 60, 0][i - 1])),
          ),
      ) + " without a seat",
    ],
  );
  lab("Smog mix", "High hours:0:24:6", (a) => [
    n(20 + (100 * a) / 24) + " µg/m³",
  ]);
  lab("Compost rescue", "Recovery (%):0:100:65", (a) => [
    "Landfill life multiplier at constant volume per kg: " +
      n(1000 / (1000 - 6 * a)),
    { Diverted: 6 * a, Residual: 1000 - 6 * a },
  ]);
  lab("Solar sunset", "Day share of 100 units:0:100:35", (a) => [
    100 - min(a, 70) + " grid units needed",
    { Unused: max(0, 70 - a), SolarUsed: min(70, a), Night: 100 - a },
  ]);
  lab("Tree survival", "Survival (%):10:100:75", (a) => [
    ceil(20000 / a) + " saplings needed on average",
  ]);
  lab("Flood lead time", "Speed (km/h):2:40:16", (a) => [
    n(1440 / a - 75) + " minutes of margin · negative means late",
  ]);
  lab("Quiet street", "Traffic dB:40:90:65|Machines dB:40:90:65", (a, b) => [
    n(10 * Math.log10(10 ** (a / 10) + 10 ** (b / 10))) + " dB combined",
  ]);
  lab(
    "Record request",
    "Record:=Minutes,Work order,Inspection report|Project:~Lake Road|Year:2000:2026:2024",
    (a, b, c) => [
      "Please provide a copy of the following record for " +
        b +
        " in " +
        c +
        ": " +
        a +
        ".",
    ],
  );
  lab("Disclosure puzzle", "Publish:+Ward,Exact age,Name", (a) => [
    a.includes(3)
      ? "Direct identifier"
      : a.includes(2) && a.includes(1)
        ? "Unique age within ward"
        : "Less detail, still check other datasets",
  ]);
  lab("Deadline diary", "Receipt:date", (a) => {
    let d = new Date(a + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() + 30);
    return [isNaN(d) ? "Enter a date" : d.toISOString().slice(0, 10)];
  });
  lab("Version control", "Day:1:60:24", (a) => [
    a < 10
      ? "Draft only"
      : a < 40
        ? "Signed rule · 20 days"
        : "Amended rule · 15 days",
  ]);
  lab(
    "Chain of custody",
    "Proof:+Clerk release,Courier receipt,Courier delivery,Archive intake",
    (a) => [
      [
        "Missing release",
        "Missing pickup",
        "Missing delivery",
        "Missing intake",
        "Complete trail",
      ][[1, 2, 3, 4, 5].find((i) => !a.includes(i)) - 1],
    ],
  );
  lab("File room", "File:1:600:214", (a) => [
    "Cabinet " +
      ceil(a / 100) +
      " · shelf " +
      (floor(((a - 1) % 100) / 20) + 1) +
      " · slot " +
      (((a - 1) % 20) + 1),
  ]);
  lab(
    "Remedy map",
    "Goal:=Obtain record,Fix service,Contest decision,Report hazard",
    (a) => [
      {
        "Obtain record": "Identify the record holder and request route",
        "Fix service": "Log a grievance and keep the ticket",
        "Contest decision": "Read the order for appeal forum and deadline",
        "Report hazard": "Use the local emergency channel if urgent",
      }[a],
    ],
  );
  lab(
    "Reasoned order",
    "Include:+Outcome,Evidence,Reasoning,Review route",
    (a) => [
      "Missing: " +
        (["Outcome", "Evidence", "Reasoning", "Review route"]
          .filter((_, i) => !a.includes(i + 1))
          .join(", ") || "none in this checklist"),
    ],
  );
  lab("Hearing calendar", "Your dates:#7", (a) => [
    "Possible days: " +
      (a.filter((i) => i === 4 || i === 6).join(", ") || "none"),
  ]);
  lab(
    "Open data licence",
    "Reuse:+Credit source,Edit values,Share original",
    (a) => [
      a.includes(2)
        ? "Editing conflicts with terms"
        : !a.includes(1)
          ? "Add credit"
          : a.includes(3)
            ? "Fits stated conditions"
            : "Choose a reuse",
    ],
  );
  lab(
    "Consensus circle",
    "A:=Support,Stand aside,Block|B:=Block,Support,Stand aside|C:=Support,Stand aside,Block|D:=Stand aside,Support,Block",
    (...a) => [
      a.includes("Block")
        ? "Blocked"
        : a.filter((x) => x === "Support").length >= 2
          ? "Consensus"
          : "Too few supporters",
    ],
  );
  lab("Fair split", "First centre:1:4:1", (a) => [
    "Three extra kits rotate",
    {
      A: a === 2 ? 5 : 6,
      B: a === 3 ? 5 : 6,
      C: a === 4 ? 5 : 6,
      D: a === 1 ? 5 : 6,
    },
  ]);
  lab("Preference cycle", "First pair:=AB,BC,CA", (a) => [
    "First winner " +
      a[0] +
      " · final winner " +
      { AB: "C", BC: "A", CA: "B" }[a],
  ]);
  lab(
    "Language bridge",
    "Available:+Marathi–Hindi,Hindi–English,English–Tamil,Marathi–Tamil,Hindi–Tamil",
    (a) => [
      a.includes(4)
        ? "Direct"
        : a.includes(1) && a.includes(5)
          ? "One relay"
          : [1, 2, 3].every((i) => a.includes(i))
            ? "Two relays"
            : "No complete route",
    ],
  );
  lab("Community pot", "Pledges:+A 300,B 250,C 120,D 80,E 50", (a) => {
    let v = sum(a.map((i) => [300, 250, 120, 80, 50][i - 1]));
    return [
      "₹" +
        v +
        " · " +
        (a.length >= 3 && v >= 500 ? "funded" : "conditions unmet"),
    ];
  });
  lab("Noise bargain", "Opening hour:10:18:14", (a) => [
    a > 15 ? "No overlap" : a + 6 + ":00 to 21:00",
  ]);
  lab("Volunteer relay", "Waves:0:10:4", (a) => [
    min(500, 2 ** (a + 1) - 1) + " people reached",
  ]);
  lab(
    "Petition routes",
    "East:0:40:32|West:0:40:23|North:0:40:10",
    (a, b, c) => [
      sum([a, b, c].map((x) => max(0, 20 - x))) + " targeted signatures needed",
      { East: a, West: b, North: c },
    ],
  );
  lab("Meeting clock", "IST hour:0:23:5|Minute:0:59:15", (a, b) => {
    let t = a * 60 + b - 330;
    return [
      new Date((t + 1440) * 60000).toISOString().slice(11, 16) +
        " UTC · " +
        (t < 0 ? "previous day" : "same day"),
    ];
  });
  lab(
    "Time capsule",
    "Project:~Repair street lights|Target:1:100:24|Review:date",
    (a, b, c) => [
      c +
        " · " +
        a +
        " · target " +
        b +
        " · compare a dated register with a site visit.",
    ],
  );
  if (typeof document === "undefined") {
    module.exports = labs;
    return;
  }
  const root = document.querySelector("#fieldbook"),
    board = root.querySelector("article"),
    links = [...root.querySelectorAll("a[data-id]")];
  const el = (p, t, s = "") => {
    const e = document.createElement(t);
    e.textContent = s;
    p.append(e);
    return e;
  };
  function open(scroll) {
    if (
      location.hash === "#directory" &&
      board.querySelector("output") &&
      !scroll
    )
      return;
    const id = Number(location.hash.slice(1)) || 1;
    const current = labs[id - 1] ? id : 1;
    const { title, fields, run } = labs[current - 1];
    const card = links[current - 1];
    const topic = card.querySelector("small").textContent.split(" · ")[1];
    const task = card.querySelector("span").textContent;
    board.replaceChildren();
    el(board, "small", topic + "  /  " + current + " of 100");
    el(board, "h2", title);
    el(board, "p", task);
    const inputs = el(board, "div");
    const read = fields.split("|").map((spec) => {
      const [name, ...parts] = spec.split(":"),
        type = parts.join(":");
      if (/^[+#@]/.test(type)) {
        const f = el(inputs, "fieldset");
        el(f, "legend", name);
        const multi = type[0] !== "@",
          selected = new Set(multi ? [] : [1]);
        const items = type.startsWith("+")
          ? type.slice(1).split(",")
          : Array.from({ length: Number(type.slice(1)) }, (_, i) => i + 1);
        const row = el(f, "div");
        if (!type.startsWith("+")) row.className = "tiles";
        items.forEach((item, i) => {
          const b = el(row, "button", item),
            key = i + 1;
          b.setAttribute("aria-pressed", selected.has(key));
          b.onclick = () => {
            if (!multi) selected.clear();
            if (selected.has(key)) selected.delete(key);
            else selected.add(key);
            Array.from(row.children).forEach((btn, j) =>
              btn.setAttribute("aria-pressed", selected.has(j + 1)),
            );
            update();
          };
        });
        return () => (multi ? [...selected] : [...selected][0]);
      }
      const label = el(inputs, "label", name + " ");
      if (type.startsWith("=")) {
        const select = el(label, "select");
        type
          .slice(1)
          .split(",")
          .forEach((v) => el(select, "option", v));
        return () => select.value;
      }
      const input = el(label, "input");
      if (type === "date") {
        input.type = "date";
        input.value = "2026-04-01";
      } else if (type.startsWith("~")) {
        input.maxLength = 250;
        input.value = type.slice(1);
      } else {
        input.type = "range";
        [input.min, input.max, input.value] = parts;
        const badge = el(label, "b");
        return () => Number((badge.textContent = input.value));
      }
      return () => input.value;
    });
    const out = el(board, "output");
    out.setAttribute("aria-live", "polite");
    function update() {
      const [message, bars] = run(...read.map((fn) => fn()));
      out.replaceChildren();
      el(out, "strong", message);
      if (bars)
        for (const [key, v] of Object.entries(bars)) {
          const l = el(out, "label", key + " · " + n(v));
          const bar = el(l, "progress");
          bar.max = max(1, ...Object.values(bars));
          bar.value = v;
        }
    }
    inputs.oninput = update;
    update();
    const nav = el(board, "div");
    el(nav, "button", "Reset").onclick = () => {
      if (location.hash === "#directory") location.hash = String(current);
      else open(true);
    };
    el(nav, "a", "Next experiment →").href =
      "#" + ((current % labs.length) + 1);
    links.forEach((a) =>
      a.setAttribute("aria-current", String(+a.dataset.id === current)),
    );
    if (scroll) {
      board.focus({ preventScroll: true });
      board.scrollIntoView({ block: "start" });
    }
  }
  const search = root.querySelector("input[type=search]");
  search.oninput = () => {
    const q = search.value.toLowerCase().trim();
    links.forEach((a) => (a.hidden = !a.textContent.toLowerCase().includes(q)));
    root.querySelector("summary").textContent =
      links.filter((a) => !a.hidden).length + " experiments";
    root.querySelector("details").open = true;
  };
  root.querySelector("button").onclick = () => {
    location.hash = String(
      (((Number(location.hash.slice(1)) || 1) + floor(Math.random() * 99)) %
        100) +
        1,
    );
  };
  window.addEventListener("hashchange", () =>
    open(location.hash !== "#directory"),
  );
  open(/^#\d+$/.test(location.hash));
})();
