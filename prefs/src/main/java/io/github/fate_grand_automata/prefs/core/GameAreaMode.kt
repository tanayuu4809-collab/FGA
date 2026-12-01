package io.github.fate_grand_automata.prefs.core

enum class GameAreaMode {
    Default,
    Duo,
    Custom,

    /**
     * FGO shares the screen with another app (split screen, e.g. portrait on a SHARK 9). The
     * game area follows FGO's window, read through the accessibility service on every run.
     */
    Split
}