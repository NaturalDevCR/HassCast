## 0.9.0

Most of these functions need version 1.2.0 of the TV app. Earlier versions still work without them.

New

- **Rotation** of 90° or 270° for screens that hang upright, and **volume** for each screen, in **Screens → Rotation and volume**.
- **Show the name on each TV**, to tell several apart.
- **Text over the presentation** from an automation: a message, a moving line or a clock. Volume, names and texts need integration 0.8.0.
- **Monitoring** shows the version of the TV app, the free space and whether the TV is too hot, with a notice when the app is old.
- A TV that starts before the server, or loses it for more than a minute, repeats its last playlist.
- 4K pictures use every pixel of a 4K TV.

Changes

- New upright pictures keep more detail. Upload the earlier ones again if they will fill an upright screen.
- The TV shows the reason when the server rejects an order.
- Disconnecting a TV in the app also deletes its copies of pictures and videos.

## 0.8.0

New

- **Replace the TV** in **Screens**, for a new TV or after installing the app again. The screen keeps its playlist, group, permissions, schedules, history and Home Assistant entities.
- Weekly schedules accept a **first day** and a **last day**, for a season or a campaign.
- Search by name in the library and when adding items to a playlist.
- Home Assistant shows the picture of what is playing and the thumbnails of the library. Needs integration 0.7.0.
- The **Watchdog** option of the app restarts HassCast if it stops answering.

Fixes

- An uploaded video that was waiting for its conversion no longer fails when the app restarts.
- The app closes at once when it stops, restarts or updates. Before, Supervisor had to force it after a wait.
- A screen whose TV is lost or broken can be removed.
- Photos from phones that include a second picture, such as a depth map, are accepted. So are JPG photos of more than 32 megapixels, which are reduced. Photos with wide colors keep their look.
- The panel does not download the thumbnails again or redraw the page for changes that it does not show.
- A TV that is off no longer fills the history with the same error.
- Content from Home Assistant is not lost when several screens receive different content at once. Saving to the library something that a screen is showing does not interrupt it.
- **Next** ends temporary content, also when it is paused.
- Editing a screen that came from Google Cast no longer loses the link to its Home Assistant entities.
- A broken link in the media folder no longer hides the rest of the folder.
- A momentary lack of network information in Home Assistant does not stop the screens.

The TV app stays at 1.1.0 and needs no update.

## 0.7.1

- Fixes the **Move to Google TV** button on the cards of retired screens. Its label no longer spills out of a round button.

## 0.7.0

- **Videos in the library and in playlists**, up to 4 GB each and 4K on TVs that support it. MP4, MOV, MKV, WebM, AVI, MPEG, WMV and more. HassCast converts what a TV cannot play. Update the TV app to 1.1.0 to see them.
- Each video plays once or loops for a chosen time, with or without sound. A playlist repeats or plays once.
- AVIF and HEIC images. **Add from Home Assistant** imports from the media folders.
- **Home Assistant can send content to any screen** with `media_player.play_media`: local files, other media sources, web addresses, HLS and DASH streams, and cameras with HLS. The screen then returns to its playlist or schedule. `hasscast.import_media` saves content to the library. Needs integration 0.6.0.
- **English and Spanish**, with a selector in the panel. The New Year countdown has its own language.
- **Google Cast is removed.** Screens that used it show as retired. **Move to Google TV** keeps their playlist, group, schedules and Home Assistant entities.
- Home Assistant backups do not include the videos. Keep the originals.

## 0.6.0

- Google TV is now the main mode. Install the HassCast app on the TV and pair it with a 6-digit code from **Screens → Add Google TV**.
- **Google Cast is removed in two steps.** Existing Cast screens still work in this version, but no more can be added. The next version will not support them.
- Transitions for each playlist: cut, fade, slide, wipe or zoom, with four speeds and a sample in the editor. They apply to Google TV. Existing playlists use a fade.
- **Remote permissions** for each TV. Controlling playback and choosing playlists are allowed separately. Each TV only acts on its own presentation.
- On Google TV, the countdown follows the clock of the server without adjusting the delay.
- Uses the same media port, 8786. Integration 0.5.0 identifies Google TV screens. Earlier versions still work.

## 0.5.2

- Fixes the notice about other active content when the TV only shows the logo that Home Assistant sends when it turns on a Cast device. HassCast treats it as a free screen and can start or recover the presentation.
- Content from other apps is still protected. Compatible with HACS integration 0.4.0.

## 0.5.1

- Fixes clock jumps when the server is slow to prepare the countdown video.
- Prepares up to five seconds of video ahead and sets resolution and frame rate at the start according to the speed of the encoder.
- Monitoring shows the quality of the stream, the video buffer on the server and the time between requests of the receiver.
- The preview uses fewer resources during a show. Still compatible with HACS integration 0.4.0.

## 0.5.0

- Single scheduled start of the countdown from **New Year**, with date, time and one or more TVs, in the time zone of the countdown.
- Summary, editing and cancelling of the scheduled start. The weekly schedule is controlled separately.
- Recovery when the app restarts before midnight. Manual stops and other content are respected.
- The update leaves the start unscheduled. Compatible with HACS integration 0.4.0, without restarting Core.

## 0.4.0

- Screen monitoring with a local history and filters, download requests, confirmations, errors, recoveries and offset between presentations.
- New Year countdown with animation, library background, greeting, separate time zone and a simulation that sends nothing.
- Local video shared by the chosen screens, with a delay setting and return to the previous presentation.
- Two diagnostic sensors for each screen and actions to start and end the countdown. Update the integration in HACS as well.

## 0.3.0

- Custom integration, installable from the HACS repository and configurable in Home Assistant.
- Discovery through Supervisor and an authenticated internal connection.
- Five general entities and five for each screen.
- Eleven actions for automations, with group synchronization and temporary notices that return to the presentation.

## 0.2.0

- Weekly calendar with specific dates, overnight schedules, priorities, multiple selection and default playlists for each screen.
- Time zone of Home Assistant. Scheduling stays off when updating from 0.1.0.
- Shared clock, reproducible shuffle and resynchronization of running screens.
- Progressive retries, recovery of scheduled sessions and protection of other content.
- Scheduling pauses on a screen that you control by hand, with an option to return to it.

## 0.1.0

First version of HassCast, with a local library, playlists, multiple screen selection, groups, Cast controls and a panel in Spanish through Ingress.
