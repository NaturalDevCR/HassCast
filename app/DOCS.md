# First steps

1. Start HassCast and turn on **Show in sidebar**. Choose **English** or **Español** at the top of the panel. The choice stays in that browser. Scheduling is off on a new installation.
2. In **Library**, drop images and videos or press **Upload files**. Images can be JPG, PNG, WebP, AVIF or HEIC, still, up to 20 MB and 32 megapixels. Larger JPG photos are reduced. Colors are converted to sRGB. HassCast keeps JPEG versions of up to 3840 × 2160 and 1920 × 1080 and a thumbnail. Transparent areas turn black. Keep your originals somewhere else. For videos see [Videos](#videos).
3. In **Playlists**, create a playlist and press the thumbnails to add. Sort them by dragging or with the arrows. An image lasts at least 5 seconds. Start with 15 seconds. An image without its own time uses the general one. Shuffle mixes the order at each start. With **Transition** and **Speed**, choose how the items change. Press the sample to repeat it. **At the end** sets whether the playlist repeats or plays once.
4. In **Screens → Add Google TV**, pair each TV as explained in [Google TV](#google-tv). Then use the pencil or **Configure several**. Choose a shared playlist or a different one for each screen, set the name and the resolution, and enter the same group name to keep several together. You can save them without a playlist. Saving does not start playback. Removing a screen only deletes its configuration in HassCast.
5. In **Overview**, press play on a card or use **Control selection**. Check the targets before you confirm. Choosing a shared playlist replaces the one assigned to the selected screens. With the option that uses the one assigned to each screen, they keep their own playlists.
6. Pause to keep the current item. The controls move forward and back, resume, restart, change the playlist or stop. Editing a playlist that you started by hand restarts it. Scheduled playlists are recalculated from the clock. Replacing an image updates it in the presentation.

## Videos

HassCast accepts MP4, M4V, MOV, MKV, WebM, AVI, MPEG, TS, 3GP, WMV and animated GIF files of up to 4 GB, with the H.264, HEVC, VP8, VP9, AV1, MPEG-2, MPEG-4 and ProRes codecs. The content of the file decides the type, not its name.

- **Upload files** sends the video in parts and shows the progress. **Add from Home Assistant** lists the media folders of Home Assistant, including network storage added to them, and keeps a copy. The original does not change.
- HassCast then prepares the video in the background, one at a time. You can use it in playlists when it is ready. When a TV can play the video, HassCast keeps it as it is, up to 4K. It also creates a compatible version of up to 1080p when needed, which may take several times the length of the video on a small server. HassCast does not create 4K versions, so a 4K video in a format such as ProRes is shown in Full HD. HDR becomes standard color in the compatible version.
- To play in 4K, set the **Resolution** of the screen to 4K. The TV must support the codec and the size. Otherwise it receives the compatible version.
- In a playlist, each video plays **Once** or in a **Loop for** the seconds you choose. Sound is off by default, and the speaker button turns it on. A single video in a playlist that repeats loops without end.
- A playlist that plays once returns to the current schedule or stops. If a schedule started it, the last item stays until the schedule ends.
- Each TV keeps the videos in a cache of up to 4 GB or a quarter of its free space. A video that loops continues without a connection.

Videos use the storage of Home Assistant. HassCast always leaves 2 GB free, and **Settings** shows the space in use. **Home Assistant backups do not include the videos.** After you restore a backup on another device, each video shows that its file is missing and its playlists show a still picture. **Replace** restores it without changing the playlists.

## Google TV

The HassCast app for Google TV needs Android TV 8 or later. Videos need version 1.1.0 of the app. Rotation, volume, names, texts and playback without the server need 1.2.0.

1. Open HassCast on the TV. It looks for Home Assistant on the local network and shows a 6-digit code that lasts 5 minutes. If it finds nothing, enter the IP address of Home Assistant and port 8786.
2. In the panel, open **Screens → Add Google TV**, enter the code and a name. Pairing does not start playback.
3. Assign a playlist or add the screen to a schedule.

The presentation is visible while the app is open. Without a connection, the TV keeps the last item and returns to the current point when it reconnects. After a minute, or when it starts before the server, it repeats the last playlist with the files that it has saved. This does not include playlists that play once, temporary content, streams or a presentation that was paused or stopped. It does not follow the schedule until the server answers.

On the remote, OK pauses or resumes, left and right change the item, and up or down opens the controls. They only affect that TV. The lock of each row in **Screens** opens **Remote permissions**, with two separate options:

- **Control playback** allows pausing, skipping, stopping, starting the assigned playlist and returning to the schedule.
- **Choose playlists** allows seeing the list and changing what plays.

**Settings → Language** in the app offers English, Spanish or the language of the TV.

To open the app when the TV turns on, use **Settings → Open when the TV starts** in the app and grant the permission it asks for. Some models do not offer it, or only apply it after a restart. Home Assistant can also open it with the [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/) integration:

```yaml
action: remote.turn_on
target:
  entity_id: remote.living_room
data:
  activity: hasscast://open
```

The local connection is not encrypted. Use a network you trust and do not expose port 8786 to the Internet. Read the [privacy policy](https://github.com/NaturalDevCR/HassCast/blob/main/docs/privacidad.md). Removing the screen in the panel cancels the credential of the TV.

### Rotation, volume and name

**Rotation and volume**, on the row of each screen, turns everything that the app shows, for TVs that hang upright. If the picture is upside down, choose the other direction. The directions of the remote follow the picture. The volume goes from 0 to 100 and applies to videos that have sound in their playlist, below the volume of the TV.

The eye button at the top of **Screens** shows the name of each connected TV in large letters for 10 seconds.

With the integration, Home Assistant can also put [text over the presentation](https://github.com/NaturalDevCR/HassCast/blob/main/docs/integration.md#text-over-the-presentation).

### Replace a TV

Use it when you change the TV, or after you install the app again and it asks for a code. In **Screens**, press **Replace the TV** on the row of the screen and enter the code of the new one. It keeps the name, playlist, group, resolution, permissions, schedules and history, and the entities of Home Assistant with the integration 0.6.0 or later. The previous TV is disconnected. A manual presentation does not start by itself on the new one. A schedule in progress does.

### Move from Google Cast

HassCast does not send content to Google Cast since version 0.7.0. Screens that used it appear as **Retired** and play nothing. Install the app on the TV, press **Move to Google TV** on the screen and enter the code. The new screen keeps the name, playlist, group and schedules. With integration 0.6.0, it also keeps the entities of Home Assistant.

## Content from Home Assistant

With the [integration](https://github.com/NaturalDevCR/HassCast/blob/main/docs/integration.md), any automation, script or app of Home Assistant can send images, videos and streams to a screen. When the content ends, the screen returns to its playlist or schedule.

- HassCast reads local media directly, and downloads other files before showing them. A file that the TV cannot play is converted first. These copies are temporary, use up to 5 GB and do not appear in the library.
- The TV opens HLS and DASH streams by itself, so it must reach their address. If a stream stops answering for 30 seconds, the screen returns to its presentation.
- HassCast does not open addresses of its own container or of the internal network of Supervisor, except Home Assistant.

## New Year

1. Open **New Year**. Choose the time zone of Home Assistant or an IANA zone such as `America/Costa_Rica`. It applies to every screen of the countdown and is separate from the weekly schedule. Check the target year under the animation.
2. Choose the night sky or upload an image to the library and select it. The background is cropped to 16∶9 and darkened so that the clock is readable. You can change the language of the countdown and the midnight greeting.
3. Press **Simulate midnight** to see the last seconds and the fireworks. Press **View real time** to leave the simulation. The preview, the simulation and **Save countdown** work without TVs.
4. Save the changes. To start later, use **Schedule start**. To start now, press **Choose screens** in **Start now**, select the targets and confirm with **Show on selection**. HassCast must be open on the TVs.
5. At midnight the greeting appears for two minutes. Then the previous presentation or the current schedule returns, or playback stops if there is none. **End countdown** returns earlier. **Stop** also ends the presentation and suspends the active schedule. Restarting the app ends a countdown that you started by hand.

The server creates the video. At the start, HassCast measures the encoder and selects 1280 × 720 at 24 fps, 960 × 540 at 15 fps or 640 × 360 at 10 fps for the whole show. It prepares up to five seconds ahead. Meanwhile, the preview in the panel drops to 4 fps to leave resources for the TVs, and video conversions wait. All targets share one encoder. The show uses CPU and bandwidth for each TV, so test it in advance. The app corrects the delay of the video by itself.

### Schedule the New Year start

1. If there are no saved screens in **New Year**, press **Configure screens**, select the TVs and save. They do not need a playlist.
2. Save the countdown and press **Schedule start**. Choose a future date and time before the midnight shown. The form suggests December 31 at 23:50. Check its time zone.
3. Select one or more TVs and press **Confirm schedule**. Nothing is selected in advance. Review the date, the time and the names in **Scheduled start**. You can close the browser.
4. To change the date, the time or the targets, press **Edit start**. To remove it, press **Cancel start** and confirm. To change the time zone, cancel the start, save the new zone and schedule it again.

There is a single start for the next New Year. It is saved on the server and works even with the weekly schedules suspended. The switch of the weekly schedule only affects playlists. The start also appears in **Schedule**. The animation uses the last saved greeting and background. The time zone is fixed when you confirm.

If the app restarts after the start time, it recovers the show before midnight. After midnight, it skips a pending start. Use **End countdown** to return earlier to the previous presentation or the current schedule. It does not start again on those screens. Check the result in **Monitoring**.

## Monitoring

Each card shows the version of the TV app, the free space and the heat that Android reports, updated every 5 minutes. Android does not share the temperature in degrees. Some models always report a normal one. The card warns you when the app is old or the TV is too hot.

During a countdown, each screen shows the resolution and frame rate of the video. The **server buffer** is how many seconds are ready to publish. If it runs out and the encoder stays behind, check the load of the server. If it is stable but several seconds pass between requests, check the network and the TV. A TV may download several segments together. These numbers do not measure the frames on the physical panel.

**View history** filters by screen. You can choose playback, errors, recoveries, sessions or controls. The local database keeps the latest 20,000 events, including the names of screens and content. Times use the time zone of Home Assistant. Each playback row records the delivery, the first download request and the confirmation of the TV. The last error may remain after the recovery.

The offset in milliseconds compares the expected position in the loop with the first screen, in alphabetical order, of those that share the playlist. A positive value means ahead. With differences over 250 ms, different pauses or different orders, check the group and use **Synchronize group**. The confirmation of the same content also needs the TVs to report it. The physical offset of live video is not measured.

## Weekly schedule

You can prepare schedules without sending anything while the general switch is off.

1. Prepare the playlists and save the screens in **Screens**.
2. In **Schedule → New schedule**, choose a frequency and the playlist. **Weekly** uses the selected start days. It can have a **first day** and a **last day**, both included, for example for a season. If the last one starts at night, it ends the next morning. **Specific date** applies once. **Default** fills every gap, nights included. Without a default playlist, HassCast stops its presentation when the last schedule ends.
3. Choose the times in the time zone that the panel shows. HassCast reads it from Home Assistant and waits if it cannot verify it at startup. The end time is excluded. A Friday schedule from 22:00 to 02:00 ends on Saturday. Start and end must differ.
4. Set the priority from 0 to 100. On each screen, the highest value among the active schedules wins. In a tie, the one that started latest wins, then the newest one. Default playlists are always below any schedule.
5. Select the screens. **Select group** selects the current members. The list of targets is saved, and you can edit it if the group changes.
6. Select **Enable this schedule** and save. Review the calendar and the targets before you press **Turn scheduling on**. A schedule in progress may start at once, also when you edit it or turn scheduling back on. While the general switch is on, schedules recover after the app restarts.

To edit a schedule, press its block in the calendar. You can also pause, enable or delete it in the list below. Remove a playlist or a screen from its schedules before you delete it.

## Synchronization and recovery

- A schedule calculates the item for the time elapsed since its start. After a higher priority or a lost connection, the presentation joins at the current point without repeating the skipped steps. Shuffled order is shared for the same playlist and start time. Default playlists use a common, continuous reference.
- To correct a difference by hand, open **Overview → Control selection** and select two or more screens with the same active playlist. **Synchronize with the first selected** copies the position, order and pause of the first one in the visible order. It does not change the targets of the schedules.
- **Pause**, next and previous affect the current session. If you start or stop by hand while scheduling is on, that screen leaves the schedule until you press **Return to schedule** on its card. This survives a restart. Without a matching schedule, returning stops the manual presentation. Turning scheduling off only stops scheduled sessions.
- If a connection or a delivery fails, HassCast tries again after 5, 10, 20, 40 and up to 60 seconds. A TV that reconnects resumes at once.
- The history records each reason once, not every attempt. The card of the screen shows the present one.
- If a video does not play, the TV tries the compatible version. If that fails too, it shows a still picture and the history records the error.

## Network and diagnosis

- In **Settings**, check the detected IPv4 address. If needed, enter the LAN address of Home Assistant OS. The published port is TCP 8786. If you change it in the Network section of the app, also change the external port in HassCast. Between VLANs, allow the TVs to reach that address and port. Keep the port off the Internet. The panel does not need a published port.
- The media port accepts paired TVs. Each one has its own credential, cancelled when you remove the screen, and can only download the content of its current presentation. The countdown serves an HLS index and temporary segments with a random address for each screen. The connection is plain HTTP.
- **Estimated** is what the local clock expects. **Download requested** means that the TV asked for the file. **Confirmed by the TV** means that the app reports that content as playing or paused. No signal checks the physical panel.
- To restart HassCast by itself if it stops answering, turn on **Watchdog** on the page of the app in Home Assistant.
- Manual presentations do not restart when the app starts. The recovery of scheduled sessions depends on the general switch, the enabled schedules and the manual exceptions.

## Updates

Back up the app before you update. In the app store, check for updates and open the HassCast page to update. The catalog is in `/data/hasscast.db` and the videos in `/data/media`. Uninstalling the app may delete this data.
