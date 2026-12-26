"""Agent 9 — Audio. Role idea: sound-designer agent role."""
from .common import finding, AUDIO_EXTS

ID, NAME, ROLE = "audio", "Audio Agent", "Missing streams, silent volume, no music/SFX"
F = lambda *a, **k: finding(ID, *a, **k)


def run(p):
    out = []
    if not p.has_project:
        return out
    players = 0
    for rel in p.scenes():
        for n in p.scene_nodes(rel):
            if n["type"].startswith("AudioStreamPlayer"):
                players += 1
                if "stream" not in n["props"]:
                    out.append(F("high", f"{n['type']} '{n['name']}' has no audio stream assigned — silent",
                                 rel, n["line"], fix="Assign an .ogg/.wav stream in the inspector."))
                vol = n["props"].get("volume_db", "")
                try:
                    if vol and float(vol) <= -40:
                        out.append(F("medium", f"'{n['name']}' volume_db={vol} is effectively silent",
                                     rel, n["line"], fix="Use volume_db between -12 and 0."))
                except ValueError:
                    pass
    audio_files = p.by_ext(*AUDIO_EXTS)
    for rel in audio_files:
        if p.size(rel) > 8 * 1024 * 1024:
            out.append(F("medium", f"Audio file '{rel}' is {p.size(rel)//1024//1024} MB — big for mobile",
                         rel, fix="Use OGG Vorbis, mono for SFX, lower bitrate for music."))
    if p.scenes() and players == 0 and not audio_files:
        out.append(F("low", "No audio at all (no players, no sound files) — game will feel dead",
                     fix="Add background music + jump/click/hit SFX with AudioStreamPlayer."))
    elif players and not out:
        out.append(F("info", f"{players} audio player(s), {len(audio_files)} sound file(s) look wired"))
    return out
