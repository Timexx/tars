// QR codes, drawn on this device: what is in them must not go to anybody else. ISO/IEC 18004, bytes, level M (15 % may be
// covered), versions 1 to 20, which is up to 666 bytes. qr.test.ts reads them back with another program.

/** Error correction words of each block, and how many blocks, by version. */
const WORDS = [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26];
const BLOCKS = [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16];

/** Bits for data and error correction together. */
function bitsIn(version: number): number {
  let n = (16 * version + 128) * version + 64;
  if (version >= 2) { const a = Math.floor(version / 7) + 2; n -= (25 * a - 10) * a - 55; if (version >= 7) n -= 36; }
  return n;
}
const dataWords = (version: number) => Math.floor(bitsIn(version) / 8) - WORDS[version] * BLOCKS[version];

/** Multiplies in the field with 256 elements that QR codes use. */
function times(x: number, y: number): number {
  let z = 0;
  for (let i = 7; i >= 0; i--) { z = (z << 1) ^ ((z >>> 7) * 0x11d); z ^= ((y >>> i) & 1) * x; }
  return z;
}
function divisor(length: number): number[] {
  const out = [...Array<number>(length - 1).fill(0), 1];
  for (let i = 0, root = 1; i < length; i++, root = times(root, 2)) for (let j = 0; j < length; j++) { out[j] = times(out[j], root); if (j + 1 < length) out[j] ^= out[j + 1]; }
  return out;
}
function correction(data: number[], by: number[]): number[] {
  const out = by.map(() => 0);
  for (const byte of data) { const factor = byte ^ out.shift()!; out.push(0); by.forEach((x, i) => (out[i] ^= times(x, factor))); }
  return out;
}

/** The text as bytes with length, padding and error correction, in the order they are drawn. */
function codewords(bytes: Uint8Array, version: number): number[] {
  const bits: number[] = [], put = (value: number, n: number) => { for (let i = n - 1; i >= 0; i--) bits.push((value >>> i) & 1); }, room = dataWords(version) * 8;
  put(4, 4); put(bytes.length, version < 10 ? 8 : 16); bytes.forEach((b) => put(b, 8));
  put(0, Math.min(4, room - bits.length)); put(0, (8 - (bits.length % 8)) % 8);
  for (let pad = 0xec; bits.length < room; pad ^= 0xec ^ 0x11) put(pad, 8);
  const data = Array.from({ length: bits.length / 8 }, (_, i) => bits.slice(i * 8, i * 8 + 8).reduce((a, b) => a * 2 + b, 0));
  // cut into blocks, the first ones a word shorter, then one word of each in turn
  const all = Math.floor(bitsIn(version) / 8), count = BLOCKS[version], ecc = WORDS[version], short = count - (all % count), length = Math.floor(all / count) - ecc, by = divisor(ecc), blocks: number[][] = [], extra: number[][] = [];
  for (let i = 0, at = 0; i < count; i++) { const n = length + (i < short ? 0 : 1), block = data.slice(at, at + n); at += n; blocks.push(block); extra.push(correction(block, by)); }
  const turn = (list: number[][], n: number) => Array.from({ length: n }, (_, i) => list.flatMap((b) => (i < b.length ? [b[i]] : []))).flat();
  return [...turn(blocks, length + 1), ...turn(extra, ecc)];
}

const MASKS: ((x: number, y: number) => boolean)[] = [
  (x, y) => (x + y) % 2 === 0, (_, y) => y % 2 === 0, (x) => x % 3 === 0, (x, y) => (x + y) % 3 === 0,
  (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0, (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
  (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0, (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
];

/** How hard a pattern is to read: long runs, blocks, what looks like a corner, too much of one colour. */
function trouble(m: boolean[][]): number {
  const n = m.length; let sum = 0, dark = 0;
  for (const turned of [false, true]) for (let a = 0; a < n; a++) {
    let line = "", run = 0;
    for (let b = 0; b < n; b++) {
      const v = turned ? m[b][a] : m[a][b];
      run = b && v === (turned ? m[b - 1][a] : m[a][b - 1]) ? run + 1 : 1;
      if (run === 5) sum += 3; else if (run > 5) sum++;
      line += v ? "1" : "0";
    }
    for (let i = 0; i + 11 <= n; i++) { const s = line.slice(i, i + 11); if (s === "10111010000" || s === "00001011101") sum += 40; }
  }
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    if (m[y][x]) dark++;
    if (x && y && m[y][x] === m[y - 1][x] && m[y][x] === m[y][x - 1] && m[y][x] === m[y - 1][x - 1]) sum += 3;
  }
  return sum + Math.floor(Math.abs((dark * 20) / (n * n) - 10)) * 10;
}

/** Rows of modules, true is dark. Without the light border it needs. */
export function qr(text: string): boolean[][] {
  const bytes = new TextEncoder().encode(text);
  let version = 1;
  while (version < WORDS.length && bytes.length + (version < 10 ? 2 : 3) > dataWords(version)) version++;
  if (version === WORDS.length) throw new Error("too long for a QR code");
  const n = version * 4 + 17, m = Array.from({ length: n }, () => Array<boolean>(n).fill(false)), fixed = Array.from({ length: n }, () => Array<boolean>(n).fill(false));
  const set = (x: number, y: number, on: boolean) => { m[y][x] = on; fixed[y][x] = true; };

  for (let i = 0; i < n; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
  for (const [cx, cy] of [[3, 3], [n - 4, 3], [3, n - 4]]) for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) {
    const x = cx + dx, y = cy + dy, far = Math.max(Math.abs(dx), Math.abs(dy));
    if (x >= 0 && x < n && y >= 0 && y < n) set(x, y, far !== 2 && far !== 4);
  }
  if (version > 1) {
    const count = Math.floor(version / 7) + 2, gap = Math.floor((version * 8 + count * 3 + 5) / (count * 4 - 4)) * 2, at = [6];
    for (let p = n - 7; at.length < count; p -= gap) at.splice(1, 0, p);
    at.forEach((cx, i) => at.forEach((cy, j) => {
      if ((!i && !j) || (!i && j === count - 1) || (i === count - 1 && !j)) return; // the corners are there already
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) set(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
    }));
  }
  if (version >= 7) {
    let rest = version;
    for (let i = 0; i < 12; i++) rest = (rest << 1) ^ ((rest >>> 11) * 0x1f25);
    const bits = (version << 12) | rest;
    for (let i = 0; i < 18; i++) { const on = ((bits >>> i) & 1) === 1, a = n - 11 + (i % 3), b = Math.floor(i / 3); set(a, b, on); set(b, a, on); }
  }
  const format = (mask: number) => {
    let rest = mask; // level M is 0
    for (let i = 0; i < 10; i++) rest = (rest << 1) ^ ((rest >>> 9) * 0x537);
    const bits = ((mask << 10) | rest) ^ 0x5412, bit = (i: number) => ((bits >>> i) & 1) === 1;
    for (let i = 0; i < 6; i++) set(8, i, bit(i));
    set(8, 7, bit(6)); set(8, 8, bit(7)); set(7, 8, bit(8));
    for (let i = 9; i < 15; i++) set(14 - i, 8, bit(i));
    for (let i = 0; i < 8; i++) set(n - 1 - i, 8, bit(i));
    for (let i = 8; i < 15; i++) set(8, n - 15 + i, bit(i));
    set(8, n - 8, true);
  };
  format(0);

  // two columns at a time, up and down, from the right
  const words = codewords(bytes, version);
  for (let right = n - 1, i = 0; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let v = 0; v < n; v++) for (let j = 0; j < 2; j++) {
      const x = right - j, y = ((right + 1) & 2) === 0 ? n - 1 - v : v;
      if (!fixed[y][x] && i < words.length * 8) { m[y][x] = ((words[i >>> 3] >>> (7 - (i & 7))) & 1) === 1; i++; }
    }
  }
  const flip = (mask: number) => { for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (!fixed[y][x] && MASKS[mask](x, y)) m[y][x] = !m[y][x]; };
  let best = 0, least = Infinity;
  for (let mask = 0; mask < 8; mask++) { flip(mask); format(mask); const now = trouble(m); if (now < least) { least = now; best = mask; } flip(mask); }
  flip(best); format(best);
  return m;
}

/** As one path, a module is one unit wide. */
export const qrPath = (rows: boolean[][]) => rows.map((row, y) => {
  let d = "";
  for (let x = 0; x < row.length; x++) { if (!row[x]) continue; const from = x; while (row[x + 1]) x++; d += `M${from} ${y}h${x - from + 1}v1h-${x - from + 1}z`; }
  return d;
}).join("");
