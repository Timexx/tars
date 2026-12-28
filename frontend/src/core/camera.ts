// What people may see of the cameras, as `tars/camera` sends it. docs/cameras.md, the server is custom_components/tars/cameras/commands.py.

export type TakeState = "waiting" | "there" | "missing" | "deleted";
/** What one camera has of a report. Addresses are signed for this sign-in and may change. */
export interface Take { camera: string; name: string; state: TakeState; photos: string[]; video?: string; bytes: number; /** there was a video, deleted because its sound could not be taken out */ lost?: "sound" }
export interface Report {
  id: string;
  what: "motion" | "door" | "window";
  /** the name of the room, for a door or window its own */
  place: string;
  room?: string;
  at: string;
  /** missing: a door that is still open */
  until?: string;
  /** TARS was watching · nobody was at home · an automation asked for it · somebody tried it out */
  why: "watch" | "empty" | "asked" | "test";
  done?: { at: string; by: string };
  takes: Take[];
}
export interface Camera {
  id: string;
  name: string;
  room?: string;
  /** what the live picture is asked for */
  entity: string;
  /** a recorder has older videos as well · TARS films by itself · there are only photos */
  how: "recorder" | "video" | "photos";
  by?: string;
  /** a guest lives there right now, so it shows nothing */
  resting?: boolean;
}
export interface Export { id: string; state: "running" | "ready" | "failed"; name: string; bytes: number; at: string; url?: string; /** how many parts of the time have no video */ gaps?: number; problem?: Problem }
/** Why no recording comes right now: the camera or the recorder does not answer, the disk is full, there is no way to take the sound out, an update has changed something, the folder for media can't be used, Home Assistant can't work with video */
export type Problem = "offline" | "recorder" | "full" | "slow" | "sound" | "changed" | "nothing" | "place" | "video";
/** One way to keep recordings, and the disk in two years with it. `takes`: the bytes they need then. `full`: from then on there is no space for new videos */
export interface Outlook { months: number; takes: number; free: number; full?: string }
export interface Cameras {
  cameras: Camera[];
  /** why it would film right now, null: it would not */
  films: "watch" | "empty" | null;
  /** those not ticked off, the newest 30, and how many there are */
  open: Report[];
  openCount: number;
  total: number;
  last: Report | null;
  /** doors and windows that can start it */
  doors: { device: string; name: string; what: "door" | "window"; open: boolean | null; since: string }[];
  problem: Problem | null;
  sound: boolean;
  /** only for administrators: who may not delete and export does not get it */
  keep?: {
    months: number;
    space: { takes: number; bytes: number; free: number; total: number; low: boolean };
    /** reckoned with this many reports a week, each of this size. `rough`: there is little experience yet */
    outlook: { week: number; size: number; rough: boolean; steps: Outlook[] };
    exports: Export[];
  };
}
/** What the settings show, `tars/camera/space`. `lost`: names of cameras whose latest video was deleted because of its sound */
export type Space = NonNullable<Cameras["keep"]> & { lost: string[] };
