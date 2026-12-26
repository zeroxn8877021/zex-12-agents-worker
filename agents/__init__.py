"""Zex 12 Agents — Godot QA agent registry."""
from . import (agent01_structure, agent02_gdscript, agent03_scene, agent04_controls,
               agent05_physics, agent06_ui, agent07_graphics, agent08_animation,
               agent09_audio, agent10_performance, agent11_export, agent12_gameplay)

AGENTS = [agent01_structure, agent02_gdscript, agent03_scene, agent04_controls,
          agent05_physics, agent06_ui, agent07_graphics, agent08_animation,
          agent09_audio, agent10_performance, agent11_export, agent12_gameplay]

AGENT_LIST = [{"id": a.ID, "name": a.NAME, "role": a.ROLE} for a in AGENTS]
