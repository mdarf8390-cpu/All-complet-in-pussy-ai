# -*- coding: utf-8 -*-
"""ui/cinematic.py — Stonic-style cinematic desktop character stage
(v2.8.3).

A sci-fi cinematic stage inside the Ayesha window, in the spirit of
desktop-character apps: a glowing particle orb with rotating HUD
rings, orbiting particles, circuit nodes (MEMORY / SKILLS /
CHARACTER / SETTINGS) and a voice waveform.  The stage reacts to
what Ayesha is doing:

  idle       slow breathing glow, gentle particle drift
  listening  rings brighten cyan, waveform follows his voice level
  thinking   rings spin faster, violet
  speaking   orb pulses with her voice, waveform dances, pink/gold

Pure 2D canvas, ~20fps, pauses drawing when the window is not
viewable — GPU stays low (his 30-50% cap is respected; this is CPU
canvas with a few dozen shapes).  The floating 3D/Desktop-Mate
avatar is untouched; this is the in-window cinematic character.
Toggle: side panel "🎬 সিনেমাটিক মোড" (default ON).
"""

from __future__ import annotations

import math
import random

__all__ = ["CinematicState", "CinematicStage", "STATES"]

STATES = {
    # state: (label_bn, label_en, core, ring, speed, pulse)
    "idle":      ("আছি তো", "IDLE", "#7C3AED", "#22D3EE", 0.25, 0.05),
    "listening": ("শুনছি…", "LISTENING", "#0891B2", "#22D3EE", 0.6, 0.10),
    "thinking":  ("ভাবছি…", "THINKING", "#9333EA", "#C084FC", 1.6, 0.08),
    "speaking":  ("বলছি", "SPEAKING", "#DB2777", "#F59E0B", 0.9, 0.16),
}

_NODES = ("MEMORY", "SKILLS", "CHARACTER", "SETTINGS")


class CinematicState:
    """Deterministic animation state (unit-testable, no Tk)."""

    def __init__(self, particles: int = 42, seed: int = 7):
        self.state = "idle"
        self.level = 0.0          # voice level 0..1 (decays)
        self.t = 0.0
        rng = random.Random(seed)
        self._particles = [
            (rng.uniform(0, math.tau), rng.uniform(0.55, 1.0),
             rng.uniform(0.5, 1.6), rng.uniform(1.0, 2.6))
            for _ in range(particles)]

    def set_state(self, state: str) -> str:
        if state in STATES:
            self.state = state
        return self.state

    def set_level(self, level: float) -> None:
        self.level = max(self.level, min(1.0, max(0.0, float(level))))

    def tick(self, dt: float = 0.05) -> dict:
        """Advance time; return one frame's drawing parameters."""
        label_bn, label_en, core, ring, speed, pulse = STATES[self.state]
        self.t += dt * speed
        self.level *= 0.82        # smooth decay between voice bursts
        breathe = 1.0 + pulse * math.sin(self.t * 2.2) \
            + 0.22 * self.level
        particles = []
        for angle0, radius, orbit_speed, size in self._particles:
            a = angle0 + self.t * 0.35 * orbit_speed
            particles.append((math.cos(a) * radius,
                              math.sin(a) * radius * 0.42, size))
        wave = [abs(math.sin(self.t * 6.0 + i * 0.55))
                * (0.15 + 0.85 * self.level if self.state in
                   ("speaking", "listening") else 0.18)
                for i in range(28)]
        return {
            "state": self.state, "label_bn": label_bn,
            "label_en": label_en, "core": core, "ring": ring,
            "rotation": (self.t * 40.0) % 360.0,
            "rotation2": (-self.t * 26.0) % 360.0,
            "breathe": breathe, "level": self.level,
            "particles": particles, "wave": wave, "nodes": _NODES,
        }


class CinematicStage:
    """Tk canvas widget.  Works inside CustomTkinter or plain Tk."""

    def __init__(self, parent, height: int = 196, name: str = "AYESHA"):
        import tkinter as tk
        self._tk = tk
        self.state = CinematicState()
        self.name = name
        self._alive = True
        self.canvas = tk.Canvas(parent, height=height, bg="#0B0F1A",
                                highlightthickness=1,
                                highlightbackground="#1E2A44")
        self.canvas.bind("<Destroy>", self._on_destroy)
        self._tick()

    # -- public API -------------------------------------------------
    def pack(self, **kw):
        self.canvas.pack(**kw)

    def pack_forget(self):
        self.canvas.pack_forget()

    def set_state(self, state: str) -> None:
        self.state.set_state(state)

    def set_level(self, level: float) -> None:
        self.state.set_level(level)

    def destroy(self) -> None:
        self._alive = False
        try:
            self.canvas.destroy()
        except Exception:
            pass

    # -- internals --------------------------------------------------
    def _on_destroy(self, _event=None):
        self._alive = False

    def _tick(self):
        if not self._alive:
            return
        try:
            if self.canvas.winfo_viewable():
                self._draw(self.state.tick(0.05))
            self.canvas.after(50, self._tick)   # ~20fps, light
        except Exception:
            self._alive = False

    def _draw(self, f: dict) -> None:
        c = self.canvas
        w = max(c.winfo_width(), 320)
        h = max(c.winfo_height(), 140)
        cx, cy = w // 2, int(h * 0.46)
        R = min(w, h * 2) * 0.30 * f["breathe"]
        c.delete("all")
        # backdrop grid dots (sci-fi floor feel)
        for gx in range(24, w, 48):
            for gy in range(16, h, 40):
                c.create_oval(gx, gy, gx + 2, gy + 2,
                              fill="#16223C", outline="")
        # circuit nodes around the orb
        for i, node in enumerate(f["nodes"]):
            a = math.radians(45 + i * 90 + f["rotation"] * 0.08)
            nx = cx + math.cos(a) * R * 2.35
            ny = cy + math.sin(a) * R * 0.92
            c.create_line(cx, cy, nx, ny, fill="#1E3A5F", width=1)
            c.create_oval(nx - 4, ny - 4, nx + 4, ny + 4,
                          fill=f["ring"], outline="")
            c.create_text(nx, ny - 14, text=node, fill="#7DD3FC",
                          font=("Segoe UI", 8, "bold"))
        # rotating HUD rings (arcs with gaps)
        for radius, start, width, colour in (
                (R * 1.55, f["rotation"], 3, f["ring"]),
                (R * 1.34, f["rotation2"], 2, "#334155"),
                (R * 1.78, f["rotation2"] * 0.6, 1, "#1E40AF")):
            for k in range(3):
                c.create_arc(cx - radius, cy - radius * 0.62,
                             cx + radius, cy + radius * 0.62,
                             start=start + k * 120, extent=78,
                             style="arc", outline=colour, width=width)
        # orbiting particles
        for px, py, size in f["particles"]:
            x, y = cx + px * R * 1.7, cy + py * R * 1.7
            c.create_oval(x - size, y - size, x + size, y + size,
                          fill="#A5F3FC", outline="")
        # glowing core orb (concentric, outer -> inner)
        for scale, colour in ((1.0, "#1E1B4B"), (0.82, f["core"]),
                              (0.58, "#E0E7FF"), (0.34, "#FFFFFF")):
            r = R * scale
            c.create_oval(cx - r, cy - r, cx + r, cy + r,
                          fill=colour, outline="")
        c.create_text(cx, cy + R + 26, text=self.name,
                      fill="#F5F4ED", font=("Segoe UI", 15, "bold"))
        c.create_text(cx, cy + R + 46,
                      text=f"● {f['label_en']} · {f['label_bn']}",
                      fill=f["ring"], font=("Segoe UI", 10, "bold"))
        # voice waveform along the bottom
        base = h - 14
        bw = max(3, (w - 80) // len(f["wave"]))
        x0 = (w - bw * len(f["wave"])) // 2
        for i, v in enumerate(f["wave"]):
            bh = 3 + v * 26
            c.create_line(x0 + i * bw, base - bh, x0 + i * bw, base,
                          fill=f["ring"], width=2)
