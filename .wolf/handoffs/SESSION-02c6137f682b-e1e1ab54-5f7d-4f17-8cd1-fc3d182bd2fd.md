# Minimal native homing support

_Updated 2026-12-09 · SESSION-02c6137f682b-e1e1ab54-5f7d-4f17-8cd1-fc3d182bd2fd · 02c6137f682b · codex/phase-2c-homing-lifecycle_

## ✅ Done

- Compared standalone, minimally supported and fully native designs. Isolated generic endstop cancellation and targeted driver restoration in separate draft fork patches.
- Verified native ordinary G28 X/Y on pristine and patched pins, transient and persistent injected failures, and optional Artsy callbacks.
- Added separate CI variants for patched pins. Recorded two native lifecycle defects and the remaining private-frame blocker.

## 🚀 Next quest

Prove a checked private-axis motion and reference scope that cannot publish provisional state, permits only authorized motion, and preserves emergency shutdown. Confirm the fixture envelope before any hardware test.

## Context

Stacked on extension PR #4. Fork patches are at 871ebf09 (upstream) and 9d6a25df (legacy). Scope remains native host file output and offline verification.
