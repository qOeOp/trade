// A log's ANSI escape sequences as styled runs. Nautilus colours its lines with SGR codes (bold, 1;31 red, 1;33
// yellow, 92 green, 94 blue, 35 magenta, 36 cyan, 0 reset). Red, yellow and green map to a theme tone; blue, magenta
// and cyan mark routine component chatter and keep the text colour, so colour stays a signal. Every other escape
// sequence (cursor moves, OSC titles, unknown SGR) is dropped so no raw escape text is ever shown.

export type AnsiTone = "fail" | "misses" | "meets";
export type AnsiRun = { text: string; tone: AnsiTone | null; strong: boolean };

// 30-37 and their bright 90-97: red, green and yellow; the others keep the text colour.
const TONES: Record<number, AnsiTone> = { 1: "fail", 2: "meets", 3: "misses" };

// CSI (ESC [ ... final byte), OSC (ESC ] ... BEL or ESC \), any other two-byte escape, or a lone ESC.
const ESCAPE = /\x1b\[([0-?]*)[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[@-_]?/g;

export function ansiRuns(text: string): AnsiRun[] {
  const runs: AnsiRun[] = [];
  let tone: AnsiTone | null = null, strong = false, at = 0;
  const push = (end: number) => {
    const part = text.slice(at, end);
    if (!part) return;
    const last = runs[runs.length - 1];
    if (last && last.tone === tone && last.strong === strong) last.text += part;
    else runs.push({ text: part, tone, strong });
  };
  for (const m of text.matchAll(ESCAPE)) {
    push(m.index);
    at = m.index + m[0].length;
    if (!m[0].startsWith("\x1b[") || !m[0].endsWith("m") || m[1] === undefined || !/^[\d;]*$/.test(m[1])) continue;
    for (const code of (m[1] || "0").split(";").map((c) => Number(c || "0"))) {
      if (code === 38 || code === 48) break;  // an extended colour: its own parameters follow, read as none
      if (code === 0) { tone = null; strong = false; }
      else if (code === 1) strong = true;
      else if (code === 22) strong = false;
      else if (code === 39) tone = null;
      else if ((code >= 30 && code <= 37) || (code >= 90 && code <= 97)) tone = TONES[code % 10] ?? null;
    }
  }
  push(text.length);
  return runs;
}
