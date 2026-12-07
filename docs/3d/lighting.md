# Lighting and shadows

Shade the volume by the direction of its surfaces, with a light you place anywhere, and let structures cast
shadows. Nuclei, vessels and tissue surfaces get depth that a flat rendering does not show.

:::{figure} /3d_lighting.png
:alt: The liver stack unlit, lit, and lit with shadows, and the Lighting group of the 3D tab with the light ball
:width: 100%

Nuclei of a liver stack (one channel) unlit, lit, and lit with shadows, light from the upper left front; below,
the **Lighting** group of the 3D tab with the light ball.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## At a glance

| Control (group **Lighting**) | What it does | Default |
|---|---|---|
| *Light* | lights every channel | off |
| *Object*, *Diffuse*, *Specular*, *Shininess* | the material (3Dscript's lighting model) | 0.4, 0.8, 0.3, 12 once *Light* is on |
| light ball | where the light comes from: click or drag the dot | upper left front |
| *Azimuth*, *Elevation* | the same direction as numbers | 135.0°, 35.3° |
| *Fixed to the view* / *Turns with the sample* | whether the light stays on the screen or turns with the sample | *Fixed to the view* |
| *Shadows* | the volume blocks the light | off |
| *Strength* | how dark the shadows are | 100 % |

## How to light a volume

1. **Rendering ▸ Algorithm:** a transparency algorithm (*Independent* or *Combined transparency*). The
   intensity projections have no depth, so the **Lighting** group is greyed out with them.
2. Tick *Light*. The first time, the 3D tab shows *Computing the lighting…* while the surface normals of each
   channel are computed; the channel is drawn unlit until then.
3. Drag the dot on the ball to where the light should come from, or type *Azimuth* and *Elevation*.
4. Tick *Shadows*; lower *Strength* for softer shadows.
5. Raise *Opacity γ* in **Contrast** for crisper surfaces and shadows ([Contrast](channels.md#contrast-the-transfer-function)).

:::{figure} /3d_lighting_turn.gif
:alt: The liver stack turning once with the light fixed to the view: the lit side stays at the upper left, the shadows move over the nuclei
:width: 70%

The liver stack turning once with the light fixed to the view: the lit side stays at the upper left, the
shadows move over the nuclei.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

## Material

Parts that face the light get brighter; parts that face away keep only the object light. The four values are
3Dscript's.

| Field | Range | Meaning |
|---|---|---|
| *Object* | 0–2 | the share of the unlit colour that is kept (1: all of it) |
| *Diffuse* | 0–2 | brightness of the surfaces that face the light |
| *Specular* | 0–2 | strength of the highlights that reflect the light to the viewer |
| *Shininess* | 0–100 | higher values make the highlights smaller and sharper |

- The fields show the channel chosen under **Contrast**; an edit applies to **every** channel.
- Ticking *Light* gives channels that still have 3Dscript's start values (object 1, diffuse 0, specular 0,
  shininess 5, which show no light) object 0.4, diffuse 0.8, specular 0.3 and shininess 12. If a channel
  already has a material of its own (the selected one first), they get that one instead.
- Channels added while the others are lit, e.g. with Composite, are lit the same way.
- *Light* is partly ticked when only some channels are lit (a script can light them one by one). A click
  lights every channel fully.

## Where the light comes from

| Control | Meaning |
|---|---|
| light ball | the sphere as lit now. Centre: light from the front. Rim: from the side. A filled yellow dot is light from the front, a hollow dot light from behind |
| *Azimuth* | 0–360°, counter-clockwise from the right: 0° from the right, 90° from above, 180° from the left, 270° from below |
| *Elevation* | −90° to 90°: 90° from the front, 0° from the side, below 0 from behind the sample (−90° from straight behind) |
| *Fixed to the view* | the light keeps its place on the screen while the sample turns: light and shadows move over the sample |
| *Turns with the sample* | the light turns with the sample, as if fixed to it: light and shadows stay on the sample |

- Click or drag the dot on the ball. A drag that starts with the light behind keeps it behind.
- At first the light comes from the upper left front, as in 3Dscript.
- Switching between the two modes keeps the light where it is. Ball and angles always show the light as seen
  in the view now.

## Shadows

*Shadows*: what lies between a point and the light blocks the light, as far as it is opaque and drawn. This is
not in 3Dscript.

- *Strength* 0–100 %: 100 % blocks the light fully, 0 % casts no shadow.
- Computed on the graphics card from the same opacity as the picture: a shadow volume at half the resolution of
  the data, at most 128 cells per side.
- Computed again for every frame of an animation, and while the sample turns with the light fixed to the view.
  Where one pass takes longer than 30 ms (slow or software graphics), the shadows follow when the turn stops.
- What the [crop box](crop-box.md) or front / back clipping cuts away casts no shadow.

:::{tip}
**Dense tissue:** in dense, semi-transparent tissue, a light from the front (a high *Elevation*) works best,
since tissue between the light and a point shadows it. A steeper opacity (*Opacity γ*) gives crisper surfaces
and shadows.
:::

## Limits

- No lighting with *Maximum*, *Minimum* or *Mean intensity*: these have no depth.
- Texture units: each drawn channel takes one, the lookup table one, the shadows one, and each lit channel one
  more. With 16 units (OpenGL on macOS), 8 channels cannot all be lit at once; the tab then says
  *Lighting is drawn for k of n channels: this graphics driver has 16 texture units.*
- Shadows are looked up a little away from a surface (1.5 cells of the shadow volume along the surface's
  normal, about 2 cells on oblique surfaces): structures closer together than that do not shadow each other.
- With *Shadows* on, translucent tissue also gets darker where nothing blocks the light (by 10 to 40 % with a
  low opacity), from the light absorbed inside it. A steeper opacity reduces that.
- The lighting normals of planes wider than about 2900 pixels need a few times the memory of the channel while
  they are computed. If they cannot be computed, the tab says *Lighting could not be computed for channel N: …*
  and that channel stays unlit; a failed shadow pass says *Shadows could not be drawn: …*.
- The lighting settings are not kept between sessions. *Reset* under **Contrast** sets lighting on / off and
  the material back; the direction of the light and the shadows stay.

## In exports and scripts

Lighting and shadows are drawn in saved images, *Copy image*, animations and 360° videos too; these wait for
the normals ([Export](export.md)).

Animation scripts switch lighting per channel and set the material, as in 3Dscript:

```3dscript
At frame 0 change channel 1 lighting to on
At frame 0 change channel 1 light to (0.4, 0.8, 0.3, 12)
```

`object light`, `diffuse light`, `specular light` and `shininess` set the four values one by one. A `lighting`
change over several frames blends from the unlit to the lit picture. The direction of the light, its mode and
the shadows always come from the 3D tab ([Command reference](../animation/reference.md)).

:::{figure} /anim_lighting.gif
:alt: Cell nuclei in a liver slice turn once in 3D while lighting with shadows fades in, making them look sculpted, and fades out again
:width: 60%

`lighting` between off and on blends from the unlit to the lit picture. Where the light comes from and the
shadows are set in the 3D tab; the script sets the material with `light`.
<span class="credit">Data: © Manuel Kunisch, Bielefeld University</span>
:::

```3dscript
// the nuclei turn once; the lighting fades in and out again
// (Light and Shadows are ticked in the 3D tab)
At frame 0 change channel 1 light to (0.5, 1.0, 0.6, 20)
At frame 0 change channel 1 lighting to off
At frame 0 rotate by 30 degrees around (0, 0, 1)
From frame 0 to frame 72 rotate by 360 degrees around (0, 0, 1)
At frame 0 rotate by -50 degrees vertically
At frame 0 zoom by a factor of 0.85
From frame 6 to frame 26 change channel 1 lighting to on ease-in-out
From frame 48 to frame 68 change channel 1 lighting to off ease-in-out
```

**See also:** [Channels and contrast](channels.md) · [Rendering](rendering.md) · [Crop box](crop-box.md) ·
[Animation cookbook](../animation/cookbook.md) · [The 3D view](index.md)
