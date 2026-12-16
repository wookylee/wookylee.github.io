---
title: "Does cheaper inference need more memory?"
kind: "macro"
stage: "seed"
summary: "Efficiency research keeps cutting the memory each task needs. The memory bull case depends on usage growing faster."
tags: ["AI infrastructure", "Memory"]
tickers: ["000660.KS", "005930.KS", "285A.T"]
planted: "2026-12-16"
tended: "2026-12-16"
---

The investment question behind a lot of my memory work: as inference gets more efficient, does total memory demand fall, or does cheaper inference create so much more usage that demand rises anyway?

## What the research is doing

The papers I have been reading all attack the cost of each task:

- **Gated Attention** (NeurIPS 2025 best paper) changes the attention mechanism to train more stably and handle long context better.
- **MEM1** (MIT and NUS) trains agents to keep a compact internal state instead of an ever-growing context.
- **DLER** (Nvidia) trains reasoning models to reach the same answers with far fewer tokens.

Each one, on its own, means less memory per task.

## Why demand could still rise

Long context, agents that run for hours, and reasoning models all multiply tokens per user. If usage grows faster than efficiency improves, memory demand keeps compounding: HBM on the accelerator, DRAM behind it, and flash for everything that spills out.

## What I watch

- HBM content per accelerator in each new generation.
- How much of the key-value cache gets pushed out to DRAM and flash.
- Enterprise inference volumes, not just training budgets.
