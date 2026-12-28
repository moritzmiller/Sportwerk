// Generated from ../trello.jsx by scripts/build-jsx.js
const actions = [{
  id: "mirror",
  title: "Boards spiegeln",
  eyebrow: "Synchronisation",
  tone: "orange",
  command: "Quellboards in das zentrale Zielboard schreiben",
  facts: ["Listen abgleichen", "Karten verknüpfen", "Labels setzen"]
}, {
  id: "summary",
  title: "KI-Aufgaben",
  eyebrow: "Auswertung",
  tone: "blue",
  command: "Mehrere Boards analysieren und einzelne Aufgabenkarten erstellen",
  facts: ["Board-Liste", "Einzelkarten", "Zielliste"]
}, {
  id: "assigned",
  title: "Meine Karten",
  eyebrow: "Zuweisungen",
  tone: "green",
  command: "Dir zugewiesene Karten nach KW, Overdue und Quellboard einsortieren",
  facts: ["Diese Woche", "over due", "Quellboard"]
}];
function ActionPanel({
  action,
  running,
  onStart
}) {
  return React.createElement("article", {
    className: "action-panel"
  }, React.createElement("div", {
    className: "action-panel__head"
  }, React.createElement("div", {
    className: `tool-card__mark tool-card__mark--${action.tone}`,
    "aria-hidden": "true"
  }, action.id === "mirror" ? "SP" : action.id === "summary" ? "KI" : "ME"), React.createElement("span", {
    className: "status-pill"
  }, "Bereit")), React.createElement("div", null, React.createElement("p", {
    className: "tool-card__area"
  }, action.eyebrow), React.createElement("h2", null, action.title), React.createElement("p", null, action.command)), React.createElement("div", {
    className: "tool-card__metrics"
  }, action.facts.map(fact => React.createElement("span", {
    key: fact
  }, fact))), React.createElement("button", {
    className: "button button--primary",
    type: "button",
    disabled: running,
    onClick: () => onStart(action.id)
  }, action.id === "mirror" ? "Manuell spiegeln" : "Starten"));
}
function JobConsole({
  job
}) {
  const logs = job?.logs?.length ? job.logs.join("\n") : "Bereit";
  const progress = job?.state === "running" ? 45 : job?.progress || 0;
  const stateLabels = {
    idle: "Bereit",
    queued: "Wartet",
    running: "Läuft",
    finished: "Fertig",
    failed: "Fehler"
  };
  const state = job?.state || "idle";
  return React.createElement("aside", {
    className: "panel panel--side trello-console",
    "aria-live": "polite"
  }, React.createElement("div", {
    className: "panel__header"
  }, React.createElement("div", null, React.createElement("p", {
    className: "eyebrow"
  }, "Job"), React.createElement("h2", null, "Status")), React.createElement("span", {
    className: job?.state === "finished" ? "status-pill status-pill--active" : "status-pill"
  }, stateLabels[state] || state)), React.createElement("div", {
    className: "summary"
  }, React.createElement("div", null, React.createElement("span", null, job?.label ? "1" : "0"), React.createElement("p", null, "laufend")), React.createElement("div", null, React.createElement("span", null, job?.logs?.length || 0), React.createElement("p", null, "Logs"))), React.createElement("div", {
    className: "progress",
    "aria-label": "Fortschritt"
  }, React.createElement("div", {
    style: {
      width: `${progress}%`
    }
  })), React.createElement("p", {
    className: "status-text"
  }, job?.status_text || "Bereit"), React.createElement("div", {
    className: "log"
  }, logs));
}
const weekdays = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];
function formatScheduleDate(value) {
  if (!value) return "Noch nicht geplant";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Noch nicht geplant";
  return new Intl.DateTimeFormat("de-DE", {
    weekday: "long",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Berlin"
  }).format(date);
}
function TrelloTool() {
  const [job, setJob] = React.useState(null);
  const [error, setError] = React.useState("");
  const [schedule, setSchedule] = React.useState({
    enabled: false,
    weekday: 0,
    time: "08:00"
  });
  const [scheduleDraft, setScheduleDraft] = React.useState({
    enabled: false,
    weekday: 0,
    time: "08:00"
  });
  const [scheduleError, setScheduleError] = React.useState("");
  const [scheduleMessage, setScheduleMessage] = React.useState("");
  const [scheduleLoading, setScheduleLoading] = React.useState(true);
  const [scheduleSaving, setScheduleSaving] = React.useState(false);
  const draftTouched = React.useRef(false);
  const running = job?.state === "queued" || job?.state === "running";
  React.useEffect(() => {
    let active = true;
    async function loadSchedule() {
      try {
        const response = await fetch("/trello/schedule");
        const nextSchedule = await response.json();
        if (!response.ok) throw new Error(nextSchedule.error || "Zeitplan konnte nicht geladen werden.");
        if (active) {
          setSchedule(nextSchedule);
          if (!draftTouched.current) setScheduleDraft(nextSchedule);
          setScheduleError("");
        }
      } catch (err) {
        if (active) setScheduleError(err.message || "Zeitplan konnte nicht geladen werden.");
      } finally {
        if (active) setScheduleLoading(false);
      }
    }
    loadSchedule();
    const interval = window.setInterval(loadSchedule, 15000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, []);
  async function persistSchedule(nextSchedule) {
    setScheduleSaving(true);
    setScheduleError("");
    setScheduleMessage("");
    try {
      const response = await fetch("/trello/schedule", {
        method: "PUT",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          enabled: nextSchedule.enabled,
          weekday: Number(nextSchedule.weekday),
          time: nextSchedule.time
        })
      });
      const updatedSchedule = await response.json();
      if (!response.ok) throw new Error(updatedSchedule.error || "Zeitplan konnte nicht gespeichert werden.");
      draftTouched.current = false;
      setSchedule(updatedSchedule);
      setScheduleDraft(updatedSchedule);
      setScheduleMessage("Zeitplan gespeichert.");
    } catch (err) {
      setScheduleError(err.message || "Zeitplan konnte nicht gespeichert werden.");
    } finally {
      setScheduleSaving(false);
    }
  }
  async function saveSchedule(event) {
    event.preventDefault();
    await persistSchedule(scheduleDraft);
  }
  async function toggleSchedule(enabled) {
    const nextSchedule = {
      ...scheduleDraft,
      enabled
    };
    draftTouched.current = true;
    setScheduleDraft(nextSchedule);
    await persistSchedule(nextSchedule);
  }
  function updateScheduleDraft(patch) {
    draftTouched.current = true;
    setScheduleDraft(current => ({
      ...current,
      ...patch
    }));
    setScheduleMessage("");
  }
  async function poll(statusUrl) {
    const response = await fetch(statusUrl);
    const nextJob = await response.json();
    if (!response.ok) {
      throw new Error(nextJob.error || "Jobstatus konnte nicht gelesen werden.");
    }
    setJob(nextJob);
    if (nextJob.state === "queued" || nextJob.state === "running") {
      window.setTimeout(() => poll(statusUrl).catch(err => setError(err.message)), 1200);
    }
  }
  async function startAction(action) {
    setError("");
    setJob({
      state: "queued",
      label: actions.find(item => item.id === action)?.title,
      status_text: "Job wird angelegt",
      progress: 4,
      logs: []
    });
    try {
      const formData = new FormData();
      formData.append("action", action);
      const response = await fetch("/trello/jobs", {
        method: "POST",
        body: formData
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.error || "Job konnte nicht gestartet werden.");
      }
      poll(result.status_url).catch(err => setError(err.message));
    } catch (err) {
      setError(err.message || "Ein Fehler ist aufgetreten.");
      setJob(current => ({
        ...(current || {}),
        state: "failed",
        status_text: err.message,
        progress: 100
      }));
    }
  }
  return React.createElement("main", {
    className: "app-shell"
  }, React.createElement("header", {
    className: "topbar"
  }, React.createElement("div", null, React.createElement("p", {
    className: "eyebrow"
  }, "Sportwerk"), React.createElement("h1", null, "Trello Steuerung")), React.createElement("div", {
    className: "topbar__meta"
  }, React.createElement("a", {
    href: "/"
  }, "Dashboard"), React.createElement("span", null, "Boards"), React.createElement("span", null, "KI"))), React.createElement("section", {
    className: "trello-layout"
  }, React.createElement("div", {
    className: "trello-main"
  }, React.createElement("section", {
    className: "dashboard-hero dashboard-hero--compact",
    "aria-label": "Trello Tool"
  }, React.createElement("div", null, React.createElement("p", {
    className: "dashboard-hero__label"
  }, "Trello Workflows"), React.createElement("h2", null, "Spiegelung und KI-Aufgaben zentral ausführen."))), React.createElement("section", {
    className: "action-grid",
    "aria-label": "Trello Aktionen"
  }, actions.filter(action => action.id !== "mirror").map(action => React.createElement(ActionPanel, {
    key: action.id,
    action: action,
    running: running,
    onStart: startAction
  }))), React.createElement("section", {
    className: "panel trello-schedule",
    "aria-labelledby": "trello-schedule-title"
  }, React.createElement("div", {
    className: "panel__header"
  }, React.createElement("div", null, React.createElement("p", {
    className: "eyebrow"
  }, "Synchronisation"), React.createElement("h2", {
    id: "trello-schedule-title"
  }, "Boards spiegeln")), React.createElement("span", {
    className: schedule.enabled ? "status-pill status-pill--active" : "status-pill"
  }, schedule.enabled ? "Aktiv" : "Aus")), React.createElement("p", {
    className: "trello-schedule__warning"
  }, "Ein Spiegelungslauf archiviert die vorhandenen Listen im Zielboard und baut sie aus den Quellboards neu auf. Ausschalten stoppt künftige Läufe; ein bereits laufender Vorgang wird beendet."), React.createElement("div", {
    className: "trello-mirror__manual"
  }, React.createElement("p", null, "Spiegelung einmalig sofort ausführen."), React.createElement("button", {
    className: "button button--primary",
    type: "button",
    disabled: running,
    onClick: () => startAction("mirror")
  }, "Manuell spiegeln")), React.createElement("form", {
    onSubmit: saveSchedule
  }, React.createElement("label", {
    className: "trello-switch"
  }, React.createElement("input", {
    type: "checkbox",
    role: "switch",
    checked: Boolean(scheduleDraft.enabled),
    disabled: scheduleLoading || scheduleSaving,
    onChange: event => toggleSchedule(event.target.checked)
  }), React.createElement("span", {
    className: "trello-switch__track",
    "aria-hidden": "true"
  }, React.createElement("span", null)), React.createElement("span", null, "Automatische Spiegelung einschalten")), React.createElement("div", {
    className: "trello-schedule__fields"
  }, React.createElement("label", {
    className: "field"
  }, React.createElement("span", null, "Wochentag"), React.createElement("select", {
    value: scheduleDraft.weekday,
    disabled: scheduleLoading || scheduleSaving,
    onChange: event => updateScheduleDraft({
      weekday: Number(event.target.value)
    })
  }, weekdays.map((weekday, index) => React.createElement("option", {
    key: weekday,
    value: index
  }, weekday)))), React.createElement("label", {
    className: "field"
  }, React.createElement("span", null, "Uhrzeit (Berlin)"), React.createElement("input", {
    type: "time",
    value: scheduleDraft.time || "08:00",
    disabled: scheduleLoading || scheduleSaving,
    onChange: event => updateScheduleDraft({
      time: event.target.value
    })
  }))), React.createElement("button", {
    className: "button button--primary",
    type: "submit",
    disabled: scheduleLoading || scheduleSaving
  }, scheduleSaving ? "Speichere …" : "Zeitplan speichern")), React.createElement("div", {
    className: "trello-schedule__status",
    "aria-live": "polite"
  }, React.createElement("p", null, schedule.enabled ? `Nächster Lauf: ${formatScheduleDate(schedule.next_run_at)}` : "Automatische Spiegelung ist deaktiviert."), schedule.last_run_at && React.createElement("p", null, "Letzter Lauf: ", formatScheduleDate(schedule.last_run_at), " · ", {
    queued: "Eingeplant",
    running: "Läuft",
    finished: "Erfolgreich",
    failed: "Fehler",
    skipped: "Übersprungen"
  }[schedule.last_run_state] || schedule.last_run_state), schedule.last_run_error && React.createElement("p", {
    className: "notice notice--danger"
  }, schedule.last_run_error), scheduleMessage && React.createElement("p", {
    className: "notice notice--success"
  }, scheduleMessage), scheduleError && React.createElement("p", {
    className: "notice notice--danger"
  }, scheduleError))), error && React.createElement("p", {
    className: "notice notice--danger"
  }, error)), React.createElement(JobConsole, {
    job: job
  })));
}
ReactDOM.createRoot(document.querySelector("#trello-root")).render(React.createElement(TrelloTool, null));
