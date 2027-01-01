// What people see. TARS calls a part again whenever something in it has changed.
export default ({ html, css, ui }) => {
  const words = {
    en: { tap: "Tap for more", now: "It says", ok: "Good" },
    de: { tap: "Tippen für mehr", now: "Er sagt", ok: "Gut" },
  };

  return {
    styles: css`.value { font-size: 44px; font-weight: 420; letter-spacing: -.04em; margin-bottom: 18px; }`,

    // the card on the overview
    overview(x) {
      const w = words[x.language];
      return ui.card({ icon: "mdi:flower-outline", title: x.state(x.settings.sensor), sub: w.tap, press: () => x.open() });
    },

    // what opens when somebody taps on it
    dialog(x) {
      const w = words[x.language];
      return html`<p>${w.now}</p><p class="value">${x.state(x.settings.sensor)}</p>
        ${ui.button({ text: w.ok, main: true, press: () => x.close() })}`;
    },
  };
};
