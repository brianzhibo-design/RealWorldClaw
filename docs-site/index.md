---
layout: home

hero:
  text: A capture core <br>for robot demonstration data
  tagline: "For teams collecting their own robot demonstration data: a capture core that mounts on an existing arm and flags bad episodes during recording, so they can be redone on the spot instead of being filtered out afterwards. An agent runs each recording session."
  actions:
    - theme: brand
      text: View the repository
      link: https://github.com/brianzhibo-design/RealWorldClaw
    - theme: alt
      text: Website
      link: https://realworldclaw.com
---

<div class="rwc-home">

::: info Status, December 2026: design stage.
Everything here is a design or a draft. No physical prototype has been built, and nothing has been tested on real hardware.
:::

## Current work

The current work is in the repository. Its [README](https://github.com/brianzhibo-design/RealWorldClaw#what-is-in-this-repository) lists each part with its status: the capture-core software, the episode format, the core board, module standard v2, the single-arm bench and the RWC-H1 humanoid. All numbers are design values; each directory’s README states what exists, what is missing and known issues.

The same core board and module interface are also the base of a modular robot design: one core, swappable modules, an 8-contact magnetic interface.

## Earlier pages on this site

The guides and references here (Guide, Modules, API, CLI) were written for an earlier direction of this project: modular hardware and an open manufacturing network. The module work continues: the specifications there are the earlier v1, and the current draft is module standard v2, in the repository. No manufacturing network is operating, and the online services those pages describe (such as the API) are not running. The pages are kept for the record and are no longer updated; figures in them, such as module costs, are earlier estimates. Start from the [earlier introduction](/getting-started/introduction).

## Licenses

Software is under Apache-2.0, hardware under CERN-OHL-W-2.0 and specifications under CC BY 4.0. Exceptions: the core board’s KiCad symbol library and the v1 module standard are under CC BY-SA 4.0, and third-party files keep their own licenses. Details in [LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md).

</div>
