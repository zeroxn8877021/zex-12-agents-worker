# Zex 12 Agents Worker

Always-on review worker for [Zex 12 Agents](https://zex-12-agents.pages.dev) —
free Godot project testing and website testing by 12 AI agents.

## What it does

- Polls the Zex 12 Agents job queue every few seconds.
- Downloads the submitted Godot project, runs 12 testing agents
  (structure, GDScript, scene, controls, physics, UI, graphics, animation,
  audio, performance, Android export, gameplay playtest) with a real
  headless Godot 4.7.2 run.
- Posts the scored report and fix prompt back to the website.
- Also runs the 12 website-testing agents for website jobs.

## How to use

Just use the website: https://zex-12-agents.pages.dev — upload a Godot
project zip (up to 500 MB) or enter a website URL, and read the report.
This repository only hosts the background worker; there is nothing to
install here.

Auth to the queue uses the GitHub Actions OIDC token, so no secret is
stored in this repository.
