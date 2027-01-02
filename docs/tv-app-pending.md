# Pending checks for the Google TV app

App 1.2.0 (version code 3) includes the 8 fixes and the 7 ideas that this document listed for 1.1.0. They were tested on an emulator with Android 16, also as a 4K screen, and not on a physical TV. The changes are in the [changelog](../app/CHANGELOG.md).

## On a physical TV

- Update from Google Play with the app open and **Open when the TV starts** on.
- Start the TV with the server off.
- 4K pictures and videos, also with rotation. Turned videos use a slower surface.
- The free space and the heat in **Monitoring**.
- 24 hours in a row.

## Known limits

- The app opens itself again after an error at most 3 times per hour, and only if it was on screen. Google Play does not receive those errors. They are in the log of Android.
- Android does not give the temperature in degrees to apps, only a level from 0 to 6.
- Without the server, a TV only repeats videos that it has played or saved almost completely.
