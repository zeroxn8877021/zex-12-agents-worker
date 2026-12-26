"""Agent 9 — Audio. Role idea: sound-designer agent role."""
from .common import finding, AUDIO_EXTS

ID, NAME, ROLE = "audio", "Audio Agent", "Streams, buses, volume, music loop, silent players"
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
    buses={"Master"}
    for rel in p.by_ext(".tres"):
        if "bus" in rel.lower():
            buses|=set(re.findall(r'bus/\d+/name\s*=\s*"([^"]+)"',p.text.get(rel,"")))
    buses|=set(re.findall(r'audio/buses/[^=]*=\s*"([^"]+)"',p.text.get("project.godot","")))
    for rel in p.scenes():
        for n in p.scene_nodes(rel):
            if n["type"].startswith("AudioStreamPlayer"):
                bus=n["props"].get("bus","").strip(' "')
                if bus and bus not in buses and len(buses)>1:
                    out.append(F("medium",f"'{n['name']}' uses audio bus '{bus}' which is not in the bus layout",rel,n["line"],
                                 evidence=f"Buses found: {', '.join(sorted(buses))}",fix="Create the bus in the Audio panel or use Master."))
                pitch=n["props"].get("pitch_scale","")
                try:
                    if pitch and (float(pitch)<=0.1 or float(pitch)>=4):
                        out.append(F("low",f"'{n['name']}' pitch_scale={pitch} sounds broken",rel,n["line"],
                                     fix="Keep pitch_scale near 1.0 (0.8-1.2 for variation)."))
                except ValueError: pass
                if n["props"].get("autoplay","").lower()=="true" and "music" in n["name"].lower():
                    stream=n["props"].get("stream","")
                    ref=re.search(r'res://([^"\s]+)',stream)
                    if ref:
                        imp=p.text.get(ref.group(1)+".import","")
                        if imp and "loop=false" in imp.replace(" ",""):
                            out.append(F("low",f"Music '{n['name']}' autoplays but its stream loop is off — music stops after one play",rel,n["line"],
                                         fix="Import dock: enable Loop for music streams."))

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
