/** What somebody is building, see scripts/own.mjs */
declare module "virtual:own-extras" {
  interface Played { settings?: Record<string, unknown>; states?: Record<string, { state: string; attributes?: object }>; history?(id: string, from: number, to: number): { at: number; state: string }[] }
  export const own: Record<string, { about: any; played: Played; main(): Promise<{ default?: unknown }> }>;
  export const icons: (() => Promise<Record<string, string>>) | undefined;
}
