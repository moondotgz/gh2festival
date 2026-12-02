# gh2festival

Play **Fortnite Festival** on Linux with an old **PS2 Guitar Hero guitar** plugged in through a PS2→USB adapter.

The script grabs the guitar and turns it into a virtual keyboard that Festival understands, with real strumming:

| Guitar | Sends | What it does |
|---|---|---|
| Green / Red / Yellow / Blue / Orange + strum | `D` `F` `J` `K` `L` | Hits the lanes (hold the fret to sustain) |
| Select / tilt | `Space` | Overdrive |
| Start | `Esc` | Pause |

## Requirements

- Linux with `python-evdev` (`sudo pacman -S python-evdev`, or `pip install evdev`)
- Write access to `/dev/uinput` and read access to `/dev/input/event*` (be in the `input` group, or rely on your distro's uaccess rules)
- A PS2→USB adapter. Tested with the `0810:0001` "Twin USB Joystick" / Dual PSX Adaptor.

## Usage

Map your guitar's buttons once (you press each fret, strum, Start and Select when it asks):

```bash
./gh2festival.py --calibrate
```

Then leave this running while you play:

```bash
./gh2festival.py
```

Options:

- `--tap`: frets hit notes on their own, no strum needed
- `--debug`: print raw input and the keys being sent

If the guitar has an analog/mode light, turn it on before calibrating.

## Fortnite settings

Festival's default keyboard lanes are already `D F J K L`. If you changed them, or Overdrive isn't on `Space`, either rebind them in-game or edit the `output` section of `~/.config/gh2festival.json`, which uses evdev key names like `KEY_SPACE`.
