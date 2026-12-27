# Agent skills

Skills that teach AI coding agents to use VibeTextureDesigner end to end.

| Skill | Use |
|---|---|
| [`vtd-texturing`](vtd-texturing/SKILL.md) | The whole job in order: setup, bake, brief, build, look, check, hand over, and every feedback rule in one table. The long lessons are pages in [`references/`](vtd-texturing/references), one per material and topic, opened when needed. |
| [`vtd-realistic`](vtd-realistic/SKILL.md) | What to put on the surface: the object's story, references, physical ranges, microsurface, where wear, rust, dirt and water go. |
| [`vtd-render-compare`](vtd-render-compare/SKILL.md) | The look at a result beside its reference: worst places, low light, enhanced boards, amount and place of every kind of mark. Mandatory before reporting a result. |
| [`vtd-stylized`](vtd-stylized/SKILL.md) | **Experimental**, only when asked for: a hand-painted look over finished maps, brush stroke by brush stroke. Realistic stays the default. |

Other stylized art directions will get their own skills and pair with `vtd-texturing` the same way.

## Install

Claude Code: copy (or link) each skill folder, with its `references/`, into `~/.claude/skills/` for all projects, or into
`<project>/.claude/skills/` for one project. Other agents that read `SKILL.md` files can load the folders the same way.
The skills expect the agent to run from the VibeTextureDesigner checkout, with the Python environment made
(`just python-deps`) and Blender installed.

`tests/test_docs.py` keeps these pages true: every command, option, key, rule number, check number and count in them has to
exist in the tools.

## Credits

The scan library (`library/scans.json`) downloads materials from Poly Haven
(polyhaven.com), CC0. Thanks to Poly Haven for making them free.
