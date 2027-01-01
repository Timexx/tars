import { html, svg } from "lit";
import {
  mdiAccountOutline, mdiAirConditioner, mdiAlertCircleOutline, mdiArrowLeft, mdiArrowRight, mdiBabyFaceOutline, mdiBatteryLow, mdiBed, mdiBedKingOutline, mdiBellOutline,
  mdiCheck, mdiChevronRight, mdiClipboardOutline, mdiClockOutline, mdiClose, mdiContentCopy, mdiCreationOutline, mdiDesk, mdiDoor, mdiDotsHorizontal, mdiDragVertical,
  mdiEyeOffOutline, mdiFlowerOutline, mdiGarageVariant, mdiGestureTapButton, mdiHelpCircleOutline, mdiHomeOutline, mdiLedStripVariant, mdiLightbulbGroupOutline,
  mdiLightbulbOnOutline, mdiLightbulbOutline, mdiMinus, mdiMotionSensor, mdiPencilOutline, mdiPlus, mdiPotSteamOutline, mdiPowerSocketDe, mdiRadiator, mdiRobotVacuum,
  mdiRouterWireless, mdiShieldHomeOutline, mdiShower, mdiSilverwareForkKnife, mdiSofa, mdiStairs, mdiStoreOutline, mdiTelevision, mdiThermometerWater, mdiTranslate,
  mdiTrashCanOutline, mdiUndo, mdiViewGridOutline, mdiWashingMachine, mdiWeatherNight, mdiWindowClosedVariant, mdiWindowShutter, mdiCallMerge, mdiCogOutline, mdiPuzzleOutline,
  mdiFlashOutline, mdiFolderNetworkOutline, mdiViewDashboardOutline, mdiMenu, mdiCursorDefault, mdiAlarm, mdiCoffeeOutline, mdiPlay, mdiSofaOutline, mdiWeatherSunny, mdiWeatherSunsetUp, mdiBedOutline, mdiSwapHorizontal, mdiSmokeDetectorOutline, mdiWeatherPartlyCloudy, mdiPineTree, mdiAccountArrowRightOutline,
  mdiPower, mdiPalette, mdiPalmTree, mdiAirplane, mdiAccountGroupOutline, mdiPartyPopper, mdiPause, mdiBookOpenPageVariantOutline, mdiMovieOpenOutline, mdiTuneVariant, mdiHandBackRightOutline,
  mdiArrowDown, mdiArrowUp, mdiHomeImportOutline, mdiSkipNext, mdiSkipPrevious, mdiStop, mdiAutoFix, mdiImageOutline, mdiImageOffOutline, mdiCallSplit, mdiCheckboxBlankCircleOutline, mdiCheckCircle, mdiQrcode, mdiWifi, mdiCellphone, mdiCalendarOutline, mdiLogoutVariant, mdiWindowOpenVariant, mdiWaterOutline,
  mdiCctv, mdiCheckAll, mdiDoorOpen, mdiDoorClosed, mdiDownload, mdiVolumeOff, mdiVolumeHigh, mdiHarddisk, mdiInformationOutline,
  mdiBathtubOutline, mdiCandle, mdiChefHat, mdiArrowRightThin, mdiArrowLeftThin, mdiRefresh, mdiStarFourPointsOutline, mdiStringLights, mdiLockOutline, mdiLockOpenVariantOutline,
} from "@mdi/js";

const P = {
  bath: mdiBathtubOutline, candle: mdiCandle, cook: mdiChefHat, own: mdiStarFourPointsOutline, garland: mdiStringLights, lock: mdiLockOutline, unlock: mdiLockOpenVariantOutline, gives: mdiArrowRightThin, takes: mdiArrowLeftThin, again: mdiRefresh,
  person: mdiAccountOutline, info: mdiInformationOutline, climate: mdiAirConditioner, alert: mdiAlertCircleOutline, back: mdiArrowLeft, next: mdiArrowRight, battery: mdiBatteryLow, bell: mdiBellOutline,
  check: mdiCheck, chevron: mdiChevronRight, paste: mdiClipboardOutline, clock: mdiClockOutline, close: mdiClose, copy: mdiContentCopy, ai: mdiCreationOutline,
  more: mdiDotsHorizontal, drag: mdiDragVertical, hide: mdiEyeOffOutline, button: mdiGestureTapButton, help: mdiHelpCircleOutline, home: mdiHomeOutline, strip: mdiLedStripVariant,
  group: mdiLightbulbGroupOutline, blink: mdiLightbulbOnOutline, bulb: mdiLightbulbOutline, light: mdiLightbulbOutline, minus: mdiMinus, motion: mdiMotionSensor, presence: mdiMotionSensor,
  edit: mdiPencilOutline, plus: mdiPlus, plug: mdiPowerSocketDe, vacuum: mdiRobotVacuum, bridge: mdiRouterWireless, guard: mdiShieldHomeOutline, media: mdiTelevision,
  air: mdiThermometerWater, language: mdiTranslate, trash: mdiTrashCanOutline, undo: mdiUndo, grid: mdiViewGridOutline, night: mdiWeatherNight, contact: mdiWindowClosedVariant, open: mdiWindowOpenVariant, water: mdiWaterOutline,
  cover: mdiWindowShutter, merge: mdiCallMerge, cog: mdiCogOutline, addon: mdiPuzzleOutline, flash: mdiFlashOutline, folder: mdiFolderNetworkOutline, store: mdiStoreOutline,
  dashboard: mdiViewDashboardOutline, menu: mdiMenu, cursor: mdiCursorDefault, play: mdiPlay,
  early: mdiWeatherSunsetUp, waking: mdiAlarm, active: mdiCoffeeOutline, day: mdiWeatherSunny, evening: mdiPotSteamOutline, winddown: mdiSofaOutline, sleep: mdiBedOutline,
  swap: mdiSwapHorizontal, smoke: mdiSmokeDetectorOutline, weather: mdiWeatherPartlyCloudy, tree: mdiPineTree, arrive: mdiAccountArrowRightOutline,
  power: mdiPower, palette: mdiPalette, holiday: mdiPalmTree, away: mdiAirplane, guests: mdiAccountGroupOutline, party: mdiPartyPopper, pause: mdiPause,
  read: mdiBookOpenPageVariantOutline, film: mdiMovieOpenOutline, tune: mdiTuneVariant, hand: mdiHandBackRightOutline,
  stop: mdiStop, previousTrack: mdiSkipPrevious, nextTrack: mdiSkipNext, up: mdiArrowUp, down: mdiArrowDown, dock: mdiHomeImportOutline, dinner: mdiSilverwareForkKnife, moment: mdiAutoFix, picture: mdiImageOutline, noPicture: mdiImageOffOutline, split: mdiCallSplit, unpicked: mdiCheckboxBlankCircleOutline, picked: mdiCheckCircle, code: mdiQrcode, wifi: mdiWifi, phone: mdiCellphone, calendar: mdiCalendarOutline, leave: mdiLogoutVariant,
  camera: mdiCctv, checkAll: mdiCheckAll, doorOpen: mdiDoorOpen, doorClosed: mdiDoorClosed, download: mdiDownload, mute: mdiVolumeOff, sound: mdiVolumeHigh, disk: mdiHarddisk,
};
export type IconName = keyof typeof P;

/** Icons for rooms, by the names Home Assistant uses. */
export const ROOM_ICONS: Record<string, string> = {
  "mdi:sofa": mdiSofa, "mdi:silverware-fork-knife": mdiSilverwareForkKnife, "mdi:pot-steam-outline": mdiPotSteamOutline, "mdi:bed-king-outline": mdiBedKingOutline, "mdi:bed": mdiBed,
  "mdi:shower": mdiShower, "mdi:door": mdiDoor, "mdi:stairs": mdiStairs, "mdi:desk": mdiDesk, "mdi:baby-face-outline": mdiBabyFaceOutline, "mdi:flower-outline": mdiFlowerOutline,
  "mdi:washing-machine": mdiWashingMachine, "mdi:garage-variant": mdiGarageVariant, "mdi:radiator": mdiRadiator, "mdi:home-outline": mdiHomeOutline,
};

const draw = (d: string, size: number) => html`<svg width=${size} height=${size} viewBox="0 0 24 24" aria-hidden="true">${svg`<path d=${d}></path>`}</svg>`;
export const icon = (name: IconName, size = 20) => draw(P[name], size);
export const roomIcon = (name: string, size = 20) => draw(ROOM_ICONS[name] ?? mdiHomeOutline, size);
