// A few small text files as one .zip, without packing them: enough for the template of an extra.
const TABLE = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
export const crc = (data: Uint8Array) => { let c = 0xffffffff; for (const byte of data) c = TABLE[(c ^ byte) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };

export function zip(files: Record<string, string>): Uint8Array {
  const text = new TextEncoder(), parts: Uint8Array[] = [], list: Uint8Array[] = [];
  let at = 0;
  const block = (sizes: [number, number][]) => { const b = new DataView(new ArrayBuffer(sizes.reduce((n, [size]) => n + size, 0))); let i = 0; for (const [size, value] of sizes) { if (size === 2) b.setUint16(i, value, true); else b.setUint32(i, value, true); i += size; } return new Uint8Array(b.buffer); };
  for (const [name, content] of Object.entries(files)) {
    const n = text.encode(name), data = text.encode(content), about: [number, number][] = [[2, 20], [2, 0x800], [2, 0], [2, 0], [2, 0x21], [4, crc(data)], [4, data.length], [4, data.length], [2, n.length], [2, 0]];
    const head = block([[4, 0x04034b50], ...about]);
    parts.push(head, n, data);
    list.push(block([[4, 0x02014b50], [2, 20], ...about, [2, 0], [2, 0], [2, 0], [4, 0], [4, at]]), n);
    at += head.length + n.length + data.length;
  }
  const size = list.reduce((a, b) => a + b.length, 0), count = Object.keys(files).length, all = [...parts, ...list, block([[4, 0x06054b50], [2, 0], [2, 0], [2, count], [2, count], [4, size], [4, at], [2, 0]])], out = new Uint8Array(all.reduce((a, b) => a + b.length, 0));
  let i = 0;
  for (const part of all) { out.set(part, i); i += part.length; }
  return out;
}
