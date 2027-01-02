<!-- SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev) -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# ORIGAMI

<p align="center">
  <img src="assets/fox.svg" width="160" alt="ORIGAMI fox">
</p>

<p align="center">
  <a href="https://github.com/lexdrev/origami/releases/latest"><img src="https://img.shields.io/github/v/release/lexdrev/origami?style=flat-square&label=release&color=ffb020" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-0f766e?style=flat-square" alt="License: GPL-3.0-or-later"></a>
  <a href="https://www.reddit.com/user/Mr_Alex_Stark"><img src="https://img.shields.io/badge/Reddit-u%2FMr__Alex__Stark-ff4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit: u/Mr_Alex_Stark"></a>
</p>

<p align="center"><b>English</b> · <a href="README.ru.md">Русский</a></p>

ORIGAMI is a [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin for the ROG Xbox Ally X on
Bazzite and the ROG Ally on SteamOS. It puts power, fans, display, stick lighting, gamepad and speaker sound
settings in one place, shows your own monitoring in the games, sharpens their picture, cleans up what Steam leaves
on the disk and fixes the problems these consoles have on Linux today. It speaks English, Russian, German,
Spanish, French and Simplified Chinese.

> ORIGAMI is an independent project, not affiliated with ASUS, Microsoft, Valve or the Bazzite team.

## Screenshots

<p align="center">
  <img src="assets/screenshots/en/main.png" width="13%" alt="Main screen">
  <img src="assets/screenshots/en/power.png" width="13%" alt="Power">
  <img src="assets/screenshots/en/fans.png" width="13%" alt="Fans">
  <img src="assets/screenshots/en/gamepad.png" width="13%" alt="Gamepad">
  <img src="assets/screenshots/en/service.png" width="13%" alt="Service">
  <img src="assets/screenshots/en/overlay.png" width="13%" alt="Overlay">
  <img src="assets/screenshots/en/changes.png" width="13%" alt="System changes">
</p>

## What it does

This is all of ORIGAMI, as on the ROG Xbox Ally X. On other models it shows only what the console has: see
[Tested on](#tested-on).

- **Power:** TDP from 7 to 35 W with Eco, Balance and Turbo presets, held through sleep, the charger and game
  starts. Power headroom for short bursts, CPU frequency boost with a cap from 3.0 to 4.5 GHz if you want one,
  up to 35 W on battery when you allow it, and profiles for single games. The battery can have settings of
  its own: ORIGAMI moves to them when the charger is unplugged and back when it returns. On battery it shows
  how long the charge lasts and what the whole console draws. You also set how much of the memory goes
  to graphics without entering the BIOS: Auto or from 1 GB, up to 16 GB on the models with 24 GB of memory and up to
  8 GB on those with 16 GB. It changes after a restart.
- **Fans:** one curve for both fans: Quiet, Balanced, Strong or your own points. Or a temperature to hold: you
  choose it, and the fans run as quietly as it allows. Each game can have its own curve or temperature. From
  80 °C the fans run at least at 50%, at 100 °C always at 100%.
- **Display & Light:** screen saturation from 0 to 200% for games and Steam; stick lighting with colours,
  breathing, rainbow and spiral, brightness and a colour of your own. Each game can have its own lighting.
- **Gamepad:** handle vibration strength, trigger vibration from games, the gyro fix, QAM assist, the Bazzite
  menu fix and actions for the Armoury Crate button, on a short and a long press. Each game can have its own
  vibration, for the handles and the triggers.
- **Sound:** ASUS's Dolby tuning profiles (Game, Dynamic, Movie, Music, Voice) with three speaker voicings
  (Balanced, Detailed, Warm) and an optional volume leveler, louder speakers with no crackle at +4 or +6 dB,
  wider stereo and clearer dialogue. Microphone enhancement adds WebRTC noise suppression, automatic gain and
  a high-pass filter, and gives the raw microphone back when switched off. Each game can have its own sound
  settings. It works on the built-in speakers and pauses while headphones are plugged in.
- **Service:** sharpness for the games, the same sharpening as Radeon Image Sharpening on Windows, with one
  switch, a strength you choose and settings for single games; FSR 4.1.2 Lite, AMD's new upscaler, with one
  switch for each game that has FSR 3.1, non-Steam games too: ORIGAMI finds these games, downloads what
  FSR 4 takes, a GE-Proton build and AMD's library, and updates GE-Proton with one button when a newer
  build is out; and a cleanup of the disk: the shader caches of installed games and what removed games left
  behind.
- **Overlay:** your own monitoring in the games, one line with what you pick: FPS with the average, the 1% low and
  a graph; the load, temperature, watts and clock speed of the graphics and the processor; memory and video
  memory; the battery and the time it has left; Steam's FSR, the clock, the refresh rate and HDR. Take one of
  three ready sets or put together your own, in your order, and choose the text size, the dark background and the
  top or the bottom of the screen. It takes the place of level 2 of Steam's performance overlay; the other levels
  stay as they are.
- **Quick access tab:** the fox in Steam's quick access column at the place you choose, or ORIGAMI only inside the
  Decky tab.
- **Languages:** English, Russian, German, Spanish, French and Simplified Chinese. ORIGAMI follows Steam's
  language, or you pick one in its settings.
- **Updates:** a newer release from GitHub on a press or once a day, what it brings in What's new, and the update
  itself through Decky in one press.

## What it fixes

| On Bazzite 45 | ORIGAMI |
|---|---|
| The TDP drops after sleep and game starts; Steam's slider works only in the Performance profile | Holds the TDP you set and writes it again after sleep, the charger, profile changes and game starts |
| The CPU frequency cap slips after the charger or the profile changes | Programs the cap again and watches the cores |
| After sleep, the CPU boost does not raise the frequency | Lets the boost lift the cores again |
| Handle vibration strength cannot be set and resets after sleep | Strength from 0 to 100%, set again after sleep |
| The trigger motors are silent | Trigger vibration from the games' rumble |
| The gyro's horizontal axis is inverted (InputPlumber 0.84 and older) | Corrected axes for InputPlumber |
| The factory fan curve stops at 78% even at 94 °C | Your own curve, with the safe minimum above |
| There are no settings for the stick lighting | Any colour and effect, back after sleep and reboot |
| In games, Steam misses up to half of the Library button presses | QAM assist opens the menu on every press |
| Bazzite's own menu, opened by holding Library, turns invisible after its first use: you hear it and it takes over the controls | Makes the menu show up every time |
| The Armoury Crate button does nothing | Actions on a short and a long press: ORIGAMI, L4, L5, R4 or R5 in Steam, screenshot, keyboard, magnifier, close the game and more |
| Paste on Steam's on-screen keyboard types a "v" | Pastes the text; works by itself, there is nothing to switch on |
| The speakers sound flat compared with Windows, where ASUS's Dolby driver processes them | Sound processing: louder with no crackle, wider stereo, clearer voices |
| The sound may crackle after sleep until a restart if the console's clock is set to local time, as Windows does | Corrects the clock as soon as the console wakes, so the sound stays clean |
| Games look softer than on Windows, where the driver sharpens them with one switch | Sharpness for the games, with nothing to add to their launch options |
| Level 2 of Steam's performance overlay says GAMESCOPE instead of FPS, and what it shows can only be changed by editing a file | Your own monitoring on that level, put together in the menu, with FPS called FPS |
| Shader caches only grow, and a removed game leaves its cache, its prefix and sometimes its folder on the disk | Cleanup lists them with their sizes and removes what you pick |

Fixes you have not decided on yet are red in ORIGAMI. Once you switch one on or off yourself, it turns grey.

## Tested on

- **ROG Xbox Ally X** (board RC73XA): Bazzite 45.20261228, kernel 7.3.9-ogc1.1, InputPlumber 0.86.1,
  Decky Loader 4.0.0
- **ROG Ally** (board RC71L): SteamOS 3.9.5, kernel 7.2.7-valve2, InputPlumber 0.78.0, Decky Loader 3.3.1

On the ROG Ally, the system keeps both buttons, so there are no button settings there; saturation goes up to
100%, because SteamOS already shows the richest colours; the TDP scale ends where the firmware does, at 25 W on
battery and 30 W on the charger. The ROG Ally X has no settings for the Armoury Crate button either: the system
opens the quick access menu with it. The Bazzite menu fix only appears on systems that have that menu.

ORIGAMI also knows the ROG Ally X (RC72LA), the ROG Xbox Ally (RC73YA) and the ROG Xbox Ally X20 (RC74XA), but it
has not been tried on them yet.

The video memory can be set on all five models, but so far it has been changed on the ROG Xbox Ally X only. The
card appears for the BIOS versions ORIGAMI knows and, on every model but the ROG Ally, with Secure Boot off.

The Sound tile is available on all five models, each with the speaker protection ASUS tuned for it, but so far
the sound has only been listened to on the ROG Xbox Ally X.

The fans hold a temperature on the ROG Xbox Ally X, the X20 and the ROG Ally: each console's fans need numbers
of their own, and the other two models have none yet.

The sharpness and the cleanup are on every model. The sharpness comes with its own copy of the layer that does
the sharpening, so it does not depend on what the system has; so far it has been tried on Bazzite only.

The Overlay tile is on every model whose system draws Steam's performance overlay with MangoHud, as Bazzite does;
so far the monitoring has been tried on the ROG Xbox Ally X only.

FSR 4.1.2 Lite is on all five models. AMD made its light model for the graphics of the ROG Xbox Ally X and the
X20; so far it has been tried on the ROG Xbox Ally X only. On the other three it is not known yet whether it
starts and how many frames it costs.

## Install

You need [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader#-installation) 4.0.0 or newer: the Steam
client of December 2026 works only with it. If your Steam client is older, Decky Loader 3.3.0 or newer will do; on
versions before that ORIGAMI does not start, and it says so in its menu. In Game Mode, open Decky's settings and
switch on **Developer mode**. Then, on the **Developer** page:

- **From a file:** download `ORIGAMI.zip` from the [latest release](https://github.com/lexdrev/origami/releases/latest),
  choose **Install Plugin from ZIP File → Browse** and pick it.
- **By link:** in **Install Plugin from URL**, enter
  `github.com/lexdrev/origami/releases/latest/download/ORIGAMI.zip` and choose **Install**.

Decky warns that its team has not reviewed the plugin; confirm, and open ORIGAMI from the quick access menu.

To update, use the **Updates** card in ORIGAMI's **Settings**: **Check** finds a newer release, and **Update**
hands it to Decky, which asks before it installs it. Switch on **Check for updates · auto**, and ORIGAMI checks once
a day as it opens and marks a newer release on its main screen. Or install it again the same way as above: the
link always leads to the latest release. Your settings stay either way. While Decky swaps the versions, ORIGAMI
stops for a moment and the system gets its own settings back, so update outside a game.

## Undo everything

**Settings → System changes** lists what ORIGAMI has changed. **Restore everything** brings back the factory
values, removes ORIGAMI's files and switches its fixes, the sound processing, the sharpness and the monitoring
off; Steam sets the TDP again. Removing the plugin in Decky does the same first. What the cleanup removed does
not come back, and the video memory keeps the size you chose, because it is a setting of the BIOS: change it on
the Power screen before removing the plugin, or in the BIOS later.

A game with FSR 4.1.2 Lite runs on GE-Proton and has ORIGAMI's variables in its launch options. Switching
FSR 4 off in the game, or **Restore everything**, gives the game its own Proton build and launch options
back; the GE-Proton build and AMD's library stay on the disk. After an update of GE-Proton, ORIGAMI moves
the games with FSR 4 to the new build and offers to remove the older one it had downloaded, once no game
runs it. Only Steam's own interface can change a game's launch options, so switch FSR 4 off before you
remove the plugin in Decky: a game left with it keeps GE-Proton and those variables until you change them
in the game's properties in Steam.

While the gyro fix is on, ORIGAMI keeps one file outside its folders:
`/etc/inputplumber/devices.d/50-rog_xbox_ally.yaml`. While a game runs with the sharpness on, it keeps three
more in your home folder: two in `~/.local/share/vulkan/implicit_layer.d/` and `~/.config/vkBasalt/vkBasalt.conf`.
They are gone as the game ends, and a `vkBasalt.conf` of your own is put back. While the monitoring is on, its set
is in `~/.config/MangoHud/presets.conf`; once you switch it off, your own file comes back as it was, or the file
is removed if you had none.

If another plugin already controls the power, the fans, the lighting, the saturation, the vibration, the sound,
the sharpness or the overlay, ORIGAMI leaves that part alone and shows which plugin has it. The same goes for
any other app that processes the speakers' sound, and for a game whose launch options set the sharpening
themselves.

## Privacy

ORIGAMI goes online for two things. Updates: when you choose **Check** in its settings, or once a day if you
switch on the daily check, which is off at first; each time it asks GitHub once for the latest release.
FSR 4.1.2 Lite: while no GE-Proton build that can switch it on is installed, the FSR 4 screen asks GitHub for
the latest GE-Proton release as it opens; once a build is there, it asks only when you choose **Check for a
newer version**. The download buttons fetch that release from GitHub and AMD's library from AMD's server.
It collects nothing. It runs as root, because the power, fan and lighting settings need it.

## Feedback

Open an [issue](https://github.com/lexdrev/origami/issues) and add your console, the system and its version (ORIGAMI
shows them in **Settings → System changes**), what you did and the latest log from `~/homebrew/logs/Origami/`.

Questions and ideas are welcome on Reddit too: message me at
[u/Mr_Alex_Stark](https://www.reddit.com/user/Mr_Alex_Stark) or ask in the comments under the ORIGAMI posts
[on r/Bazzite](https://www.reddit.com/r/Bazzite/comments/1yy4ber/i_use_bazzite_on_my_rog_xbox_ally_x_every_day_so/)
and [on r/deckyloader](https://www.reddit.com/r/deckyloader/comments/1yeejyr/i_made_origami_a_free_decky_plugin_for_the_rog/).

## Thanks

- The [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) team, for the plugin platform
- [Bazzite](https://bazzite.gg), for the system
- [Open Gaming Collective](https://github.com/OpenGamingCollective), for the kernel fixes for the Ally X
- [Linux Studio Plugins](https://lsp-plug.in), for the compressor and the limiter of the speaker filter
- [vkBasalt](https://github.com/DadSchoorse/vkBasalt), for the layer that sharpens the games
- [MangoHud](https://github.com/flightlessmango/MangoHud), for the overlay that draws the monitoring

## License

ORIGAMI © 2026 Alexander Derevyanko (lexdrev), [GPL-3.0-or-later](LICENSE). The HID-BPF program in `bpf/`, which
runs in the kernel, is GPL-2.0-or-later. The fonts and the library built into the plugin, and the LSP plugins and
vkBasalt that come with it, are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
