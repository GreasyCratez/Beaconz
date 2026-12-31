// The Volume (parameter 0, in its own units) of every program, measured on the finished plugin so that this
// plugin matches the other GreasyCratez instruments. Applied last: it replaces the Volume the bank gives, so after a
// sound change measure again and write this file again; the bank's own level step no longer decides the Volume.
// Saved projects keep their own Volume. Programs that are not listed keep the bank's. MIT, (c) 2026 GreasyCratez.
#pragma once
#include <cstring>
#include <vector>

namespace gclev
{
struct Level { const char* name; float volume; };
static const Level kLevels[] = {
    {"Init", 52.0f},
    {"Lighthouse Watch", 62.0f},
    {"Night Crossing", 50.0f},
    {"Rain On The Gallery", 58.0f},
    {"Shipping Forecast", 59.0f},
    {"Lost Signal", 51.0f},
    {"Engine Room Below", 55.0f},
    {"Fog Choir", 58.0f},
    {"Bell Buoys", 51.0f},
    {"Frozen Harbour", 65.0f},
    {"Slow Tape", 52.0f},
    {"Backwards Tide", 58.0f},
    {"Rearranged", 51.0f},
    {"Loose Spool", 45.0f},
    {"Salt Damage", 48.0f},
    {"Falling Stations", 62.0f},
    {"Spliced Murmur", 47.0f},
    {"Splice Machine", 62.0f},
    {"Swept Lanes", 56.0f},
    {"Lamp Melody", 53.0f},
    {"Dial Turner", 64.0f},
    {"Comb Lighthouse", 65.0f},
    {"Formant Fog", 65.0f},
    {"Upper Sideband", 58.0f},
    {"Cold Station", 55.0f},
    {"Phaser Tide", 46.0f},
    {"Generator Hymn", 48.0f},
    {"Long Exposure", 57.0f},
    {"Dry Deck", 55.0f},
    {"Storm Glass", 58.0f},
    {"Music Tin Memory", 55.0f},
    {"Morning Harbour", 53.0f},
    {"All Channels", 52.0f},
};

inline std::vector<float> level(const char* name, std::vector<float> v)
{
    for (const Level& l : kLevels)
        if (!v.empty() && std::strcmp(l.name, name) == 0) { v[0] = l.volume; break; }
    return v;
}
}
