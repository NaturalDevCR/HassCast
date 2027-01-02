# Pending changes for the Google TV app

Found while reviewing app 1.1.0 (version code 2) on January 1, 2027. **Nothing here is done.** The app was being published on Google Play, so its code, its listing and protocol 1 did not change. HassCast 0.8.0 works with 1.1.0 as it is.

Everything comes from reading the code. None of it was reproduced on a TV. The paths start at `android/app/src/main/`.

## Fixes

| Priority | Problem | Where | Proposal |
| --- | --- | --- | --- |
| High | When Google Play updates the app, Android closes it. The TV stays on its home screen until someone opens HassCast or restarts the TV | `AndroidManifest.xml`, `BootReceiver` in `java/…/App.kt` | Listen to `MY_PACKAGE_REPLACED` too, with the same conditions as the start with the TV |
| High | After an unexpected error, nothing opens the app again | `java/…/App.kt` | Restart the activity from an uncaught exception handler, at most a few times per hour |
| Medium | Any network error repeats the same source forever, also a 404. The compatible version is never tried in that case | `play` in `java/…/ui/Reel.kt` | For `ERROR_CODE_IO_BAD_HTTP_STATUS` and `ERROR_CODE_IO_FILE_NOT_FOUND`, go to the next source |
| Medium | If Android never answers when resolving a service, the search for Home Assistant stops. The rest of the services wait behind it | `resolve` in `java/…/Discovery.kt` | Limit each one to about 5 seconds |
| Low | Left and right do nothing during temporary content, without a message. Since 0.8.0, `next` on the server ends any temporary content | `skip` in `java/…/Model.kt` | Send `next` during temporary content |
| Low | A server that leaves the network stays in the list | `onServiceLost` in `java/…/Discovery.kt` | Remove it from the list |
| Low | The app reads the codecs and HDR once per start. Changing the HDMI input or the HDR setting has no effect until it restarts | `decoders` in `java/…/App.kt` | Read them again on each connection |
| Low | When the server rejects an order, the TV shows a general message. The server already sends the reason | `receive` in `java/…/Model.kt` | Show `message` of the error. The server would have to translate it to the language of the TV |

## Ideas

Those marked with **P** also need changes in the server and in the protocol. Unknown fields and messages are ignored since 1.0.0, so they can be added without changing the API number.

1. **Portrait screens · P.** Rotate the presentation 90° or 270°, set for each screen. Common in signage.
2. **Start without the server.** Save the last playlist and its files and repeat it until Home Assistant answers. Today, a TV that starts first waits with the logo.
3. **Volume for each screen · P.** A level in the panel and `volume_set` in Home Assistant. Today there is only sound or silence for each video.
4. **Identify · P.** Show the name of the screen in large letters for a few seconds, to tell several TVs apart in the panel.
5. **Text over the content · P.** A message, a clock or a moving line, sent from an automation without replacing the presentation.
6. **Images in real 4K.** The interface of many TVs draws at 1080p, so a 4K picture loses detail. Videos do not have this limit.
7. **State of the TV · P.** Version of the app, free space and temperature in **Monitoring**, and a notice when a version is old.

## Before the next version

- Raise `versionCode` and `versionName`.
- Test on a physical TV: update with the app open, restart with the server off, 4K, and 24 hours in a row.
- If permissions or stored data change, review `docs/privacidad.md` and the data safety form.
