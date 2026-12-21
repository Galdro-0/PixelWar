// Sensations de jeu de PixelWar : sons synthétisés, vibrations, nombres animés.
// Aucun fichier audio : chaque signal est composé avec WebAudio au moment voulu.
import { useEffect, useRef, useState } from "react";

export const calm = () =>
  typeof matchMedia === "function" &&
  matchMedia("(prefers-reduced-motion: reduce)").matches;

type Cue = "place" | "capture" | "lost" | "duel" | "win" | "tick" | "start";
let ctx: AudioContext | null = null;
const last: Partial<Record<Cue, number>> = {};
// Un même signal ne se répète pas plus vite que ce délai, même à 1 000 coups/s.
const spacing: Record<Cue, number> = {
  place: 40,
  capture: 140,
  lost: 260,
  duel: 1200,
  win: 4000,
  tick: 600,
  start: 800,
};

export const sound = {
  get on() {
    return localStorage.pwSound !== "off";
  },
  set on(v: boolean) {
    localStorage.pwSound = v ? "on" : "off";
    if (v) unlock();
  },
};

/** Les navigateurs n'autorisent le son qu'après un geste de l'utilisateur. */
export function unlock() {
  if (!sound.on || typeof AudioContext !== "function") return;
  ctx ||= new AudioContext();
  if (ctx.state === "suspended") ctx.resume();
}

function tone(
  at: number,
  freq: number,
  to: number,
  dur: number,
  type: OscillatorType,
  gain: number,
) {
  const c = ctx!;
  const osc = c.createOscillator(),
    amp = c.createGain();
  osc.type = type;
  osc.frequency.setValueAtTime(freq, at);
  osc.frequency.exponentialRampToValueAtTime(to, at + dur);
  amp.gain.setValueAtTime(0.0001, at);
  amp.gain.exponentialRampToValueAtTime(gain, at + 0.008);
  amp.gain.exponentialRampToValueAtTime(0.0001, at + dur);
  osc.connect(amp).connect(c.destination);
  osc.start(at);
  osc.stop(at + dur + 0.02);
}

export function play(cue: Cue) {
  if (!sound.on || !ctx || ctx.state !== "running" || document.hidden) return;
  const now = performance.now();
  if (now - (last[cue] || 0) < spacing[cue]) return;
  last[cue] = now;
  const t = ctx.currentTime;
  switch (cue) {
    case "place":
      tone(t, 660, 880, 0.07, "square", 0.05);
      break;
    case "capture":
      tone(t, 520, 1040, 0.09, "square", 0.045);
      tone(t + 0.06, 1040, 1400, 0.08, "triangle", 0.04);
      break;
    case "lost":
      tone(t, 300, 140, 0.18, "sawtooth", 0.035);
      break;
    case "duel":
      [0, 0.16, 0.32].forEach((d, i) =>
        tone(t + d, i % 2 ? 494 : 740, i % 2 ? 470 : 760, 0.13, "square", 0.05),
      );
      break;
    case "win":
      [523, 659, 784, 1047].forEach((f, i) =>
        tone(t + i * 0.11, f, f * 1.01, 0.22, "triangle", 0.07),
      );
      break;
    case "start":
      tone(t, 392, 784, 0.16, "triangle", 0.05);
      break;
    case "tick":
      tone(t, 1200, 1100, 0.04, "sine", 0.03);
      break;
  }
}

/** Retour haptique court sur téléphone, sans effet ailleurs. */
export function buzz(pattern: number | number[]) {
  if (sound.on && !calm() && "vibrate" in navigator) navigator.vibrate(pattern);
}

/** Nombre qui rejoint sa nouvelle valeur en douceur (sortie cubique). */
export function useTween(value: number, ms = 450) {
  const [shown, show] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    if (calm() || Math.abs(value - from.current) < 1) {
      from.current = value;
      show(value);
      return;
    }
    const start = performance.now(),
      a = from.current;
    let frame = 0;
    const step = (now: number) => {
      const k = Math.min(1, (now - start) / ms);
      const v = a + (value - a) * (1 - Math.pow(1 - k, 3));
      from.current = v;
      show(Math.round(v));
      if (k < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, ms]);
  return shown;
}
