package com.symphonycr.hasscast

import android.content.Context
import android.hardware.display.DisplayManager
import android.media.MediaCodecInfo.CodecProfileLevel
import android.media.MediaCodecList
import android.view.Display

private class Codec(val name: String, val mime: String, val deep: Int)

// The profile with 10 bits of each codec. The one of AV1 has no name before Android 10.
private val codecs = listOf(
    Codec("h264", "video/avc", -1),
    Codec("hevc", "video/hevc", CodecProfileLevel.HEVCProfileMain10),
    Codec("vp9", "video/x-vnd.on2.vp9", CodecProfileLevel.VP9Profile2),
    Codec("av1", "video/av01", 2),
)

private val sizes = listOf(3840 to 2160, 2560 to 1440, 1920 to 1080, 1280 to 720)

/** The tallest picture that this television decodes, by codec. "hevc10" is HEVC with 10 bits. */
fun decoders(context: Context): Map<String, Int> {
    val found = mutableMapOf<String, Int>()
    for (info in MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos) {
        if (info.isEncoder) continue
        // Software decoders exist for every size, but 4K would stutter.
        val slow = info.name.startsWith("OMX.google.") || info.name.startsWith("c2.android.")
        for (codec in codecs.filter { c -> info.supportedTypes.any { it.equals(c.mime, true) } }) {
            val abilities = info.getCapabilitiesForType(codec.mime)
            val height = sizes.firstOrNull { (width, height) ->
                (!slow || height <= 1080) && abilities.videoCapabilities?.isSizeSupported(width, height) == true
            }?.second ?: continue
            val names = listOfNotNull(
                codec.name,
                "${codec.name}10".takeIf { abilities.profileLevels.any { it.profile == codec.deep } },
            )
            for (name in names) found[name] = maxOf(found[name] ?: 0, height)
        }
    }
    val display = context.getSystemService(DisplayManager::class.java)?.getDisplay(Display.DEFAULT_DISPLAY)
    if (display?.isHdr == true) found["hdr"] = 1
    return found
}
