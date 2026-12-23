# Excavator: before and after

Same mesh, same bake, same layer stack (paint, chips, rust, cavity dirt, ground dirt, dust).
Left: the compositor before the large-asset changes. Then the new compositor at the three
wear levels. 1K texture set, Cycles preview. Model and recipe: [`examples/excavator`](../../examples/excavator).

![overview](before_after_hero.png)
![detail](before_after_detail.png)

A decal ("VTD 09") projected in 3D onto the side, under the wear layers:

![decal](decal.png)

Coverage of the wear layers (composite log, share of the texture), measured on 14/12. The mask presets were redrawn since, so a
new run gives other numbers:

| layer | before | light | medium | heavy |
|---|---|---|---|---|
| ground dirt | 35 % | 3 % | 5 % | 9 % |
| cavity dirt | 15 % | 8 % | 14 % | 21 % |
| rust | 32 % | 17 % | 27 % | 40 % |
| chips | 12 % | 3 % | 5 % | 10 % |
| dust | 4 % | 1 % | 4 % | 9 % |
