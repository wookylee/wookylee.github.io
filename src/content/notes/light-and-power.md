---
title: "AI's next bottlenecks are light and power"
kind: "macro"
stage: "sprout"
summary: "As accelerators scale, the constraint moves to moving data between chips and delivering power to racks."
tags: ["AI infrastructure", "Optics", "Power"]
tickers: ["LITE", "ALAB", "ANET", "APH", "WOLF", "034020.KS"]
planted: "2026-12-16"
tended: "2026-12-16"
---

Compute gets the headlines, but each new generation of accelerators makes two other problems harder: getting data between chips, and getting power into the rack. That is where I have been spending research time.

## Light

Lumentum's results are the clearest map I have found of where optical demand comes from. I read three separate layers in them:

1. **Scale-up, inside the rack.** Lasers for near-packaged and co-packaged optics (NPO and CPO), on a 2027 to 2028 timeline.
2. **Scale-out, between racks.** Optical circuit switches that reroute light without converting it back to electrical signals.
3. **Long-haul, between data centers.** Pump lasers for the amplifiers that carry traffic across distance.

The timing question is who rides the CPO transition. Astera Labs looks the most directly aligned with Lumentum's NPO and CPO timeline. Arista is the pluggable alternative, through its XPO strategy. If CPO slips, pluggables buy time and Arista benefits; if it arrives on schedule, the value moves closer to the package.

## Power

Nvidia has said its racks move to 800-volt DC power from 2027. That shifts spend toward interconnect and power distribution (Amphenol, TE Connectivity), power systems (Flex), and silicon carbide for high-voltage conversion (Wolfspeed).

Behind the grid sits generation. In Korea's nuclear value chain, Doosan Enerbility leads, and forging capacity is the real bottleneck: you cannot build reactor components faster than you can forge them.

## What would change my mind

- CPO timelines slipping past 2028, which would hand the next cycle to pluggables.
- 800V DC adoption stalling at the pilot stage.
- Optical or power component lead times normalising while accelerator shipments keep growing, which would mean the bottleneck has moved again.
