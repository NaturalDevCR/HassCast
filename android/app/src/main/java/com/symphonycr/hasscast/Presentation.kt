package com.symphonycr.hasscast

/** What the television should draw. */
sealed interface Stage {
    data object Blank : Stage

    data class Slide(
        val content: String,
        val image: Picture,
        val next: Picture?,
        val transition: Transition = Transition(),
    ) : Stage

    data class Live(val content: String, val path: String) : Stage
}

enum class Shown { Waiting, Visible, Failed }

/** The elements to show without the server, beginning after the one on screen. */
fun ServerMessage.Saved.after(current: Picture?): List<Element> {
    val at = items.indexOfFirst { it.image.id == current?.id }
    // A single element that is already on screen stays there.
    return if (at >= 0 && items.size == 1) emptyList() else items.drop(at + 1) + items.take(at + 1)
}

/** Pure playback state. The server owns the time, this only follows orders. */
data class Presentation(
    val stage: Stage = Stage.Blank,
    val shown: Shown = Shown.Waiting,
    /** Only the shared countdown pauses locally. The server cannot pause it. */
    val frozen: Boolean = false,
    /** The video cannot play. Its picture stays on screen. */
    val problem: Boolean = false,
    val status: ServerMessage.Status? = null,
) {
    val content
        get() = when (stage) {
            Stage.Blank -> ""
            is Stage.Slide -> stage.content
            is Stage.Live -> stage.content
        }

    val paused get() = if (stage is Stage.Live) frozen else status?.mode == "paused"

    /** Ambient mode is allowed unless a presentation is moving. */
    val active get() = stage != Stage.Blank && !paused

    fun receive(message: ServerMessage): Presentation = when (message) {
        is ServerMessage.Show -> copy(
            stage = Stage.Slide(message.content, message.image, message.next, message.transition),
            shown = Shown.Waiting,
            frozen = false,
            problem = false,
        )

        is ServerMessage.Countdown -> copy(
            stage = Stage.Live(message.content, message.path),
            shown = Shown.Waiting,
            frozen = false,
            problem = false,
        )

        ServerMessage.Stop, ServerMessage.Revoked ->
            copy(stage = Stage.Blank, shown = Shown.Waiting, frozen = false, problem = false)

        is ServerMessage.Status -> copy(status = message)
        else -> this
    }

    /** Late results from a replaced picture are ignored. */
    fun drawn(content: String, ok: Boolean) =
        if (content != this.content) this else copy(shown = if (ok) Shown.Visible else Shown.Failed)

    fun troubled(content: String, problem: Boolean) =
        if (content != this.content) this else copy(problem = problem)

    /** Null while a new picture loads, because the previous one is still on screen. */
    fun report() = when {
        stage == Stage.Blank -> ClientMessage.State("idle", "")
        shown == Shown.Waiting -> null
        shown == Shown.Failed -> ClientMessage.State("error", content)
        else -> ClientMessage.State(if (stage is Stage.Live && frozen) "paused" else "playing", content, problem)
    }
}
