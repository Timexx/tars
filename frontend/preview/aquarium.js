// An extra with a mistake in it, to see what that looks like: `tank` was never set up.
const degrees = (x) => x.settings.tank.warm;
export default ({ ui }) => ({
  overview: (x) => ui.card({ icon: "mdi:fishbowl-outline", title: `${degrees(x)} °C` }),
});
