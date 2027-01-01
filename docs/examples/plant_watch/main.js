// A card and a window. What takes longer, such as a look back, lies in a file of its own and is only loaded when needed.
const WORDS = {
  en: { fine: "Has enough water", dry: "Needs water", last: "Watered on", never: "Not noted yet", watered: "I have watered it", noted: "Noted", day: "The last 24 hours" },
  de: { fine: "Hat genug Wasser", dry: "Braucht Wasser", last: "Gegossen am", never: "Noch nichts notiert", watered: "Ich habe gegossen", noted: "Notiert", day: "Die letzten 24 Stunden" },
};

export default ({ html, css, nothing, ui, svg }) => {
  const look = (x) => { const now = Number(x.state(x.settings.moisture)); return { now, dry: now < x.settings.dry }; };
  let line, asked = 0;

  /** The line, asked for at most every ten minutes. */
  const past = (x) => {
    if (Date.now() - asked > 600_000) {
      asked = Date.now();
      import("./line.js").then(({ draw }) => x.history(x.settings.moisture, 24).then((h) => { line = draw(svg, h[x.settings.moisture]); x.draw(); })).catch(() => { asked = 0; });
    }
    return line ? html`<p class="small">${WORDS[x.language].day}</p>${line}` : nothing;
  };

  return {
    styles: css`.now { font-size: 44px; font-weight: 420; letter-spacing: -.04em; } .line { display: block; width: 100%; height: 90px; margin: 8px 0 22px; } .small { margin-bottom: 18px; color: var(--dim); }`,

    climate: (x) => card(x),
    overview: (x) => card(x),
    dialog: {
      title: (x) => (look(x).dry ? WORDS[x.language].dry : WORDS[x.language].fine),
      body(x) {
        const w = WORDS[x.language], at = x.memory.get("watered");
        return html`<p class="now">${look(x).now} %</p>${past(x)}
          <p class="small">${at ? `${w.last} ${new Date(at).toLocaleDateString(x.language)}` : w.never}</p>
          ${ui.button({ text: w.watered, icon: "mdi:watering-can-outline", main: true, press: async () => { await x.memory.set("watered", Date.now()); x.told(w.noted, () => x.memory.set("watered", at ?? null)); } })}`;
      },
    },
  };

  function card(x) {
    const w = WORDS[x.language], { now, dry } = look(x);
    return ui.card({ icon: "mdi:flower-outline", on: dry, title: dry ? w.dry : w.fine, sub: `${now} %`, press: () => x.open() });
  }
};
