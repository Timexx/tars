// Every text of the pages for guests, [English, German]. The pair makes a missing translation a type error.
// Guests see German if their phone is set to German, English otherwise. {0}, {1} are filled in. German says "du".
//
// NEUTRAL is what strangers can get while a code is shown: it must not say what this is or what it does. The build takes
// only NEUTRAL into `start` and `camera`, so nothing from WORDS may be used there.

export type Lang = "en" | "de";
type Pairs = Record<string, readonly [string, string]>;

export const langOf = (language: string | undefined): Lang => (language?.toLowerCase().startsWith("de") ? "de" : "en");

export const NEUTRAL = {
  title: ["Connect", "Verbinden"],
  none: ["Not connected yet.", "Noch nicht verbunden."],
  scan: ["Scan the code you were given.", "Scann den Code, den du bekommen hast."],
  open: ["Open the camera", "Kamera öffnen"],
  invalid: ["This code is no longer valid.", "Dieser Code gilt nicht mehr."],
  invalidSub: ["Ask for a new one.", "Frag nach einem neuen."],
  tries: ["Too many tries.", "Zu viele Versuche."],
  triesSub: ["Please wait 15 minutes.", "Bitte warte 15 Minuten."],
  offline: ["No connection.", "Keine Verbindung."],
  offlineSub: ["It goes on by itself.", "Es geht von selbst weiter."],
  cookies: ["Please allow cookies.", "Bitte erlaube Cookies."],
  cookiesSub: ["Without them this phone can't stay connected. Then scan the code again.", "Ohne sie bleibt das Handy nicht verbunden. Scann den Code dann noch einmal."],
  hold: ["Hold the code in the frame", "Halt den Code in den Rahmen"],
  cancel: ["Cancel", "Abbrechen"],
  other: ["That is another code.", "Das ist ein anderer Code."],
  denied: ["The camera is not allowed here.", "Die Kamera ist hier nicht erlaubt."],
  deniedSub: ["Scan the code with the camera app of your phone.", "Scann den Code mit der Kamera-App deines Handys."],
} as const satisfies Pairs;

export const WORDS = {
  "app.title": ["My room", "Mein Zimmer"],

  // where it is warm to be called by your name. Without one the comma goes as well, see `named`
  "hello.first": ["Lovely to have you here, {0}.", "Schön, dass du da bist, {0}."],
  "hello.again": ["Welcome back, {0}.", "Willkommen zurück, {0}."],
  "hello.sub": ["Your room until {1}: {0}.", "Dein Zimmer bis {1}: {0}."],
  "hello.sub.today": ["Your room for today: {0}.", "Dein Zimmer für heute: {0}."],
  "hello.go": ["Continue", "Weiter"],
  "greet.morning": ["Good morning, {0}.", "Guten Morgen, {0}."],
  "greet.day": ["Hello, {0}.", "Hallo, {0}."],
  "greet.evening": ["Good evening, {0}.", "Guten Abend, {0}."],
  "greet.night": ["Good night, {0}.", "Gute Nacht, {0}."],
  "greet.up": ["Have a lovely day, {0}.", "Hab einen schönen Tag, {0}."],

  "top.until": ["Until {0}", "Bis {0}"],
  "top.room": ["{0}, until {1}", "{0}, bis {1}"],
  "top.room.last": ["{0}, until today", "{0}, bis heute"],
  "top.last": ["Today is the last day", "Heute ist der letzte Tag"],
  "top.helped": ["Your hosts are helping right now", "Deine Gastgeber helfen gerade"],
  "top.help": ["Help", "Hilfe"],

  "light.name": ["Light", "Licht"],
  "light.on": ["Switch on", "Einschalten"],
  "light.off": ["Switch off", "Ausschalten"],
  "light.isoff": ["Light is off", "Licht ist aus"],
  "light.level": ["Brightness {0} %", "Helligkeit {0} %"],
  "light.dimmer": ["Dimmer", "Dunkler"],
  "light.brighter": ["Brighter", "Heller"],

  "scene.name": ["Moods", "Stimmungen"],
  "scene.bright": ["Bright", "Hell"],
  "scene.cosy": ["Cosy", "Gemütlich"],
  "scene.read": ["Read", "Lesen"],
  "scene.night": ["Night light", "Nachtlicht"],

  "day.name": ["What happens in the room", "Was im Zimmer passiert"],
  "day.change": ["Change", "Ändern"],
  "day.set": ["Set", "Stellen"],
  "day.off": ["Light goes off", "Licht geht aus"],
  "day.stays": ["Light stays on", "Licht bleibt an"],
  "day.stays.sub": ["Until you switch it off", "Bis du es ausschaltest"],
  "day.once": ["Once", "Einmal"],
  "day.evening": ["Every evening", "Jeden Abend"],
  "day.daily": ["Every day", "Jeden Tag"],
  "day.by": ["Set by {0}", "Von {0} gestellt"],
  "day.wake": ["Waking with light", "Wecken mit Licht"],
  "day.wake.bright": ["Light from {0}, brightest at {1}", "Licht ab {0}, am hellsten {1}"],
  "day.wake.begin": ["Light at {0}, brightest at {1}", "Licht um {0}, am hellsten {1}"],
  "day.wake.skip": ["Not any more today", "Heute nicht mehr"],
  "day.noalarm": ["No alarm", "Kein Wecker"],
  "day.noalarm.sub": ["Wakes gently with light", "Weckt sanft mit Licht"],
  "day.again": ["Wake once more", "Noch einmal wecken"],
  "day.again.sub": ["The light rises again", "Das Licht wird noch einmal hell"],
  "day.end": ["End", "Beenden"],
  "day.goes": ["The waking light goes off", "Das Wecklicht geht aus"],
  "day.goes.sub": ["By itself", "Von selbst"],
  "day.rest": ["Night rest next door", "Nachtruhe nebenan"],
  "day.rest.on": ["It stays dark next door until you get up", "Nebenan bleibt es dunkel, bis du aufstehst"],
  "day.rest.waits": ["Somebody is still there. It gets dark afterwards", "Nebenan ist noch jemand. Danach wird es dunkel"],
  "day.rest.now": ["Now", "Jetzt"],

  "blind.name": ["Blind", "Rollladen"],
  "blind.up": ["Up", "Auf"],
  "blind.down": ["Down", "Zu"],
  "rooms.name": ["You can also switch", "Du kannst auch schalten"],
  "note": ["This is for your visit only. Afterwards everything you set here is gone.", "Das gilt nur für deinen Besuch. Danach ist alles wieder weg, was du hier stellst."],

  "sheet.close": ["Close", "Schließen"],
  "sheet.done": ["Done", "Fertig"],
  "off.title": ["Light goes off at", "Licht geht aus um"],
  "off.earlier": ["15 minutes earlier", "15 Minuten früher"],
  "off.later": ["15 minutes later", "15 Minuten später"],
  "off.in30": ["In 30 min", "In 30 Min."],
  "off.leave": ["Leave the light on", "Licht anlassen"],
  "off.set": ["Set the time", "Zeit stellen"],
  "wake.title": ["Wake at", "Wecken um"],
  "wake.earlier": ["5 minutes earlier", "5 Minuten früher"],
  "wake.later": ["5 minutes later", "5 Minuten später"],
  "wake.kind": ["How it wakes", "Wie geweckt wird"],
  "wake.kind.bright": ["Be awake at {0}", "Um {0} wach sein"],
  "wake.kind.begin": ["Wake up slowly from {0}", "Ab {0} langsam wach werden"],
  "wake.often": ["How often", "Wie oft"],
  "wake.note": ["The light goes off by itself at {0}. It makes no sound.", "Das Licht geht um {0} von selbst aus. Es macht keinen Ton."],
  "wake.none": ["No alarm", "Nicht wecken"],
  "wake.set": ["Set alarm", "Wecker stellen"],

  "help.title": ["How can we help, {0}?", "Wie können wir helfen, {0}?"],
  "help.ask": ["Ask for help", "Um Hilfe bitten"],
  "help.sent": ["Your hosts know.", "Deine Gastgeber wissen Bescheid."],
  "help.sent.sub": ["You can ask again in two minutes.", "In zwei Minuten kannst du noch einmal fragen."],
  "help.home": ["Add to home screen", "Zum Home-Bildschirm"],

  "wifi.title": ["Wi-Fi", "WLAN"],
  "wifi.name": ["Name", "Name"],
  "wifi.password": ["Password", "Passwort"],
  "wifi.copy": ["Copy password", "Passwort kopieren"],
  "wifi.copied": ["Copied", "Kopiert"],

  "morning.off": ["The light goes off at {0}.", "Das Licht geht um {0} aus."],
  "morning.up": ["Get up", "Aufstehen"],
  "morning.later": ["10 more minutes", "Noch 10 Minuten"],
  "morning.remote": ["To the remote", "Zur Steuerung"],

  "dead.title": ["Please switch on the light switch on the wall.", "Bitte schalte den Lichtschalter an der Wand ein."],
  "dead.sub": ["The lamps have no power.", "Die Lampen haben keinen Strom."],
  "back.title": ["The light switch is on again. Leave it on.", "Der Lichtschalter ist wieder an. Lass ihn an."],
  "back.keep": ["Keep the light on", "Licht anlassen"],
  "back.off": ["Switch it off", "Ausschalten"],

  "toast.off": ["{0}: the light goes off at {1}", "{0}: Licht geht um {1} aus"],
  "toast.off.stays": ["{0}: the light stays on", "{0}: Licht bleibt an"],
  "toast.wake": ["{0}: alarm at {1}", "{0}: Wecker um {1}"],
  "toast.wake.none": ["{0}: no alarm", "{0}: kein Wecker"],
  "offline": ["No connection to the home", "Keine Verbindung zum Zuhause"],

  "step.of": ["Step {0} of {1}", "Schritt {0} von {1}"],
  "home.title": ["Keep it on your home screen", "Leg es auf deinen Home-Bildschirm"],
  "home.lead": ["Then your room is one tap away, like an app.", "Dann ist dein Zimmer mit einem Tipp da, wie eine App."],
  "home.skip": ["Skip", "Überspringen"],
  "home.done": ["It's there", "Ist drauf"],
  "home.install": ["Add to home screen", "Zum Home-Bildschirm"],
  "home.ios26.1": ["Tap the three dots beside the address", "Tipp auf die drei Punkte neben der Adresse"],
  "home.ios.share": ["Tap Share", "Tipp auf „Teilen“"],
  "home.ios.below": ["Tap Share below", "Tipp unten auf „Teilen“"],
  "home.ios.beside": ["Tap Share beside the address", "Tipp neben der Adresse auf „Teilen“"],
  "home.ios.add": ["Choose “Add to Home Screen”", "Wähle „Zum Home-Bildschirm“"],
  "home.ios.confirm": ["Tap “Add” and open the new icon", "Tipp auf „Hinzufügen“ und öffne das neue Symbol"],
  "home.samsung.1": ["Tap the menu below", "Tipp unten auf das Menü"],
  "home.samsung.2": ["Choose “Add page to”", "Wähle „Seite hinzufügen zu“"],
  "home.samsung.3": ["Choose “Home screen”", "Wähle „Startbildschirm“"],
  "home.android.1": ["Tap the three dots at the top", "Tipp oben auf die drei Punkte"],
  "home.android.2": ["Choose “Add to home screen” or “Install app”", "Wähle „Zum Startbildschirm“ oder „App installieren“"],
  "home.android.3": ["Confirm and open the new icon", "Bestätige und öffne das neue Symbol"],

  "net.title": ["Almost there, {0}.", "Fast geschafft, {0}."],
  "net.lead": ["Only the Wi-Fi is left. The easiest way is the camera: your hosts' phone shows the code now.", "Nur noch das WLAN. Am einfachsten geht es mit der Kamera: Das Handy deiner Gastgeber zeigt jetzt den Code."],
  "net.manual": ["Or type it in yourself", "Oder selbst eingeben"],
  "net.auto": ["It goes on by itself as soon as you are connected.", "Es geht von selbst weiter, sobald du verbunden bist."],
  "net.later": ["Later", "Später"],

  "rest.title": ["Nice to see you, {0}.", "Schön, dich zu sehen, {0}."],
  "rest.sub": ["No visit is entered right now. As soon as your hosts enter one, it goes on by itself.", "Gerade ist kein Besuch eingetragen. Sobald deine Gastgeber einen eintragen, geht es von selbst weiter."],
  "over.title": ["It was lovely to have you here, {0}.", "Schön, dass du da warst, {0}."],
  "over.sub": ["Your visit is over. Safe travels.", "Dein Besuch ist vorbei. Komm gut heim."],
  "gone.title": ["Ask your hosts for a new code.", "Frag deine Gastgeber nach einem neuen Code."],
  "gone.sub": ["This phone is no longer connected.", "Dieses Handy ist nicht mehr verbunden."],
  "lost.title": ["No connection.", "Keine Verbindung."],
  "lost.sub": ["It goes on by itself.", "Es geht von selbst weiter."],
  "scan": ["Scan a code", "Code scannen"],
} as const satisfies Pairs;

export type Word = keyof typeof WORDS;
export type NeutralWord = keyof typeof NEUTRAL;

const at = (lang: Lang) => (lang === "de" ? 1 : 0);
export const neutral = (lang: Lang) => (key: NeutralWord): string => NEUTRAL[key][at(lang)];
export const words = (lang: Lang) => (key: Word, ...fill: (string | number)[]): string =>
  WORDS[key][at(lang)].replace(/\{(\d)\}/g, (_, i) => String(fill[Number(i)] ?? ""));
/** A sentence that ends with their name. Nobody is known: "Good morning." */
export const named = (lang: Lang) => (key: Word, name: string): string => {
  const text = WORDS[key][at(lang)];
  return name ? words(lang)(key, name) : text.replace(", {0}", "");
};
