---
layout: home

hero:
  text: Give every AI a body
  tagline: "RealWorldClaw keeps designing modules, components, interfaces and protocols, with 3D printing first, so the open-source community can keep creating better bodies for AI agents."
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

## What we design

The base is one core board and an open module standard (draft v2): an 8-contact magnetic interface with electrical rules, identification and a protocol. The interface’s printed parts are designed for an ordinary desktop 3D printer (0.4 mm nozzle, PLA or PETG); the contacts are located by circuit boards and metal parts, so print tolerances do not affect them. The core is meant to be driven by an AI agent; bodies are built from swappable modules on that interface. The first body design is RWC-H1, a wheeled humanoid.

Specifications are under CC BY 4.0 and hardware under CERN-OHL-W-2.0 (a few files have their own licenses; see [LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md)), so anyone can make modules and bodies of their own. Everything is a draft and may change; the [draft standard](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/docs/specs/rwc-module-standard-v2-draft.zh.md) (in Chinese) lists its open questions, and comments are welcome in [Discussions](https://github.com/brianzhibo-design/RealWorldClaw/discussions).

## First use: a capture core

The first use needs no new body: the core mounts on an existing robot arm as a capture core, for teams collecting their own robot demonstration data. It flags bad episodes during recording, so they can be redone on the spot instead of being filtered out afterwards. An agent runs each recording session.

## Current work

The current work is in the repository. Its [README](https://github.com/brianzhibo-design/RealWorldClaw#what-is-in-this-repository) lists each part with its status: module standard v2, the core board, the RWC-H1 humanoid, the single-arm bench, the capture-core software and the episode format. All numbers are design values; each directory’s README states what exists, what is missing and known issues.

## Earlier pages on this site

The guides and references here (Guide, Modules, API, CLI) were written for an earlier plan of this project, which also included an open manufacturing network. The module specifications there are the earlier v1; the current draft is module standard v2, in the repository. No manufacturing network is operating, and the online services those pages describe (such as the API) are not running. The pages are kept for the record and are no longer updated; figures in them, such as module costs, are earlier estimates. Start from the [earlier introduction](/getting-started/introduction).

## Licenses

Software is under Apache-2.0, hardware under CERN-OHL-W-2.0 and specifications under CC BY 4.0. Exceptions: the core board’s KiCad symbol library and the v1 module standard are under CC BY-SA 4.0, and third-party files keep their own licenses. Details in [LICENSING.md](https://github.com/brianzhibo-design/RealWorldClaw/blob/main/LICENSING.md).

</div>
