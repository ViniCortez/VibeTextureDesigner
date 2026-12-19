# Agent skills

Skills that teach AI coding agents to use VibeTextureDesigner end to end.

| Skill | Use |
|---|---|
| `vtd-texturing` | The pipeline: setup, mesh-map baking, the vtd library (grunges, mask presets, materials), layering, previews, token report. |
| `vtd-realistic` | Photoreal calibration: physical value ranges, microsurface, where wear, rust, dirt and dust belong, validation. |
| `vtd-render-compare` | Multi-step visual comparison of a result with its reference: enhanced boards (saturation, median, pale and dark spots, high-pass, hue), per-region amount and position of every kind of mark, ranked differences and a verdict. Mandatory before reporting a result. |

Stylized art directions will get their own skills and pair with `vtd-texturing` the same way.

## Install

Claude Code: copy (or link) each skill folder into `~/.claude/skills/` for all projects, or
into `<project>/.claude/skills/` for one project. Other agents that read `SKILL.md` files can
load the folders the same way. The skills expect the agent to run from the
VibeTextureDesigner checkout, with `vtd` built and Blender installed.

## Credits

The scan library (`library/scans.json`) downloads materials from Poly Haven
(polyhaven.com), CC0. Thanks to Poly Haven for making them free.
